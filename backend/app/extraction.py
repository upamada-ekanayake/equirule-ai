"""Gemini-based structured extraction of policy rule sets.

Uses the ``google-genai`` SDK in JSON output mode and validates every response
against Pydantic models before it becomes a ``PolicyVersion``.

If ``GEMINI_API_KEY`` is not configured, ``extract_policy_version`` raises
``GeminiNotConfiguredError`` so the API returns HTTP 503. This module never
fabricates extraction output when the model cannot be called.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import Settings
from .rule_engine.schema import (
    AtomicCondition,
    ComparisonOp,
    Condition,
    FieldDefinition,
    FieldDomain,
    FieldType,
    LogicalCondition,
    LogicalOp,
    PolicyVersion,
    RuleSet,
    ScalarValue,
)

SUPPORTED_LANGUAGES = ("en", "si", "ta")
LANGUAGE_NAMES = {"en": "English", "si": "Sinhala", "ta": "Tamil"}


class ExtractionError(RuntimeError):
    """Base error for extraction failures."""


class GeminiNotConfiguredError(ExtractionError):
    """Raised when GEMINI_API_KEY is missing."""


class ExtractionValidationError(ExtractionError):
    """Raised when the model response is not valid Rule IR JSON."""


# ---------------------------------------------------------------------------
# Draft schema (what the LLM returns)
# ---------------------------------------------------------------------------


class DraftField(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    type: str
    unit: str | None = None
    description: str | None = None
    domain_min: int | float | None = None
    domain_max: int | float | None = None


class DraftCondition(BaseModel):
    model_config = ConfigDict(extra="ignore")

    logic: Literal["atomic", "AND", "OR", "NOT"]
    field: str | None = None
    op: str | None = None
    value: ScalarValue | None = None
    operands: list["DraftCondition"] = Field(default_factory=list)
    source_quote: str = ""
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    extraction_notes: str | None = None


DraftCondition.model_rebuild()


class DraftExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fields: list[DraftField] = Field(default_factory=list)
    rules: list[DraftCondition] = Field(default_factory=list)
    exceptions: list[DraftCondition] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Public result models
# ---------------------------------------------------------------------------


class ClauseEvidence(BaseModel):
    """Source clause evidence supporting one atomic rule."""

    model_config = ConfigDict(extra="forbid")

    field: str
    op: str
    value: ScalarValue
    source_quote: str
    language: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    extraction_notes: str | None = None


class ExtractionResult(BaseModel):
    """Validated Rule IR plus source evidence for a policy version."""

    model_config = ConfigDict(extra="forbid")

    version: PolicyVersion
    evidence: list[ClauseEvidence]
    notes: list[str]
    language: str
    model: str
    extraction_method: str = "gemini-structured-json"


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------


def build_extraction_prompt(text: str, language: str, version_label: str) -> str:
    """Build the deterministic extraction prompt for Gemini."""
    language_name = LANGUAGE_NAMES.get(language, language)
    return f"""You are a formal policy rule extraction engine for EquiRule AI.
Extract eligibility conditions from the document below into a strict JSON rule set.

Return ONLY valid JSON with this shape:
{{
  "fields": [
    {{"name": "snake_case_field", "type": "integer|real|boolean|date",
      "unit": "optional unit or null", "description": "short meaning",
      "domain_min": 0, "domain_max": 120}}
  ],
  "rules": [<condition>],
  "exceptions": [<condition>],
  "notes": ["short extraction notes"]
}}

<condition> is one of:
- Atomic: {{"logic": "atomic", "field": "field name", "op": "<|<=|>|>=|==|!=",
  "value": <int|float|boolean|ISO date string>, "source_quote": "<verbatim quote>",
  "confidence": 0.0, "extraction_notes": "optional"}}
- Logical: {{"logic": "AND|OR|NOT", "operands": [<condition>, ...],
  "source_quote": "<verbatim quote>", "confidence": 0.0, "extraction_notes": "optional"}}
  (NOT takes exactly one operand.)

Rules:
- Extract only conditions explicitly stated in the document. Never invent fields,
  operators, values, or thresholds. If nothing can be extracted, return empty rules
  and explain why in notes.
- Top-level rules are combined with AND. Exceptions are alternatives that make an
  applicant ineligible.
- source_quote must be a verbatim substring of the document in its original language.
- Dates use ISO format YYYY-MM-DD. Booleans use true/false. Numbers are unquoted.
- Use snake_case English field names so rule sets can be compared across languages.
- domain_min / domain_max are optional realistic bounds for numeric fields.
- confidence is a number from 0 to 1.

Document language: {language_name} ({language})
Version label: {version_label}

DOCUMENT TEXT:
<document>
{text}
</document>
"""


# ---------------------------------------------------------------------------
# Conversion: DraftExtraction -> Rule IR
# ---------------------------------------------------------------------------


def _strip_code_fences(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        first_newline = cleaned.find("\n")
        cleaned = cleaned[first_newline + 1 :] if first_newline != -1 else ""
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[:-3]
    return cleaned.strip()


def _normalise_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "version"


def _quote_is_verbatim(quote: str, source_text: str) -> bool:
    if not quote:
        return False
    if quote in source_text:
        return True
    return _normalise_whitespace(quote) in _normalise_whitespace(source_text)


def _to_condition(
    draft: DraftCondition,
    *,
    language: str,
    source_text: str,
    evidence: list[ClauseEvidence],
    warnings: list[str],
) -> Condition:
    if draft.logic == "atomic":
        if not draft.field or not draft.op or draft.value is None:
            raise ExtractionValidationError(
                "Atomic condition is missing field, op, or value"
            )
        try:
            op = ComparisonOp(draft.op.strip())
        except ValueError:
            raise ExtractionValidationError(
                f"Unsupported operator {draft.op!r} on field {draft.field!r}"
            ) from None
        quote = draft.source_quote.strip()
        if not quote:
            warnings.append(
                f"No source_quote for rule '{draft.field} {op.value} {draft.value!r}'"
            )
        elif not _quote_is_verbatim(quote, source_text):
            warnings.append(
                f"source_quote for rule '{draft.field} {op.value} {draft.value!r}' "
                "was not found verbatim in the document text"
            )
        evidence.append(
            ClauseEvidence(
                field=draft.field,
                op=op.value,
                value=draft.value,
                source_quote=quote,
                language=language,
                confidence=draft.confidence,
                extraction_notes=draft.extraction_notes,
            )
        )
        return AtomicCondition(
            field=draft.field,
            op=op,
            value=draft.value,
            description=quote or draft.extraction_notes or None,
        )

    logical = LogicalOp(draft.logic)
    if not draft.operands:
        raise ExtractionValidationError(
            f"Logical condition {logical.value} has no operands"
        )
    if logical is LogicalOp.NOT and len(draft.operands) != 1:
        raise ExtractionValidationError("NOT takes exactly one operand")
    operands = [
        _to_condition(
            operand,
            language=language,
            source_text=source_text,
            evidence=evidence,
            warnings=warnings,
        )
        for operand in draft.operands
    ]
    return LogicalCondition(op=logical, operands=operands)


def _to_field_definitions(
    draft_fields: list[DraftField], warnings: list[str]
) -> dict[str, FieldDefinition]:
    definitions: dict[str, FieldDefinition] = {}
    for draft in draft_fields:
        name = draft.name.strip()
        if not name:
            raise ExtractionValidationError("Field name must not be empty")
        if name in definitions:
            raise ExtractionValidationError(f"Duplicate field '{name}'")
        try:
            field_type = FieldType(draft.type.strip().lower())
        except ValueError:
            raise ExtractionValidationError(
                f"Field '{name}' has unsupported type {draft.type!r}"
            ) from None
        domain: FieldDomain | None = None
        if draft.domain_min is not None or draft.domain_max is not None:
            if field_type in (FieldType.INTEGER, FieldType.REAL):
                try:
                    domain = FieldDomain(min=draft.domain_min, max=draft.domain_max)
                except ValidationError as exc:
                    raise ExtractionValidationError(
                        f"Field '{name}' has an invalid domain: {exc.errors()[0]['msg']}"
                    ) from None
            else:
                warnings.append(
                    f"Domain on field '{name}' ignored (type '{field_type.value}' "
                    "does not support domains)"
                )
        definitions[name] = FieldDefinition(
            name=name,
            type=field_type,
            unit=draft.unit,
            description=draft.description,
            domain=domain,
        )
    return definitions


def build_extraction_result(
    draft: DraftExtraction,
    *,
    source_text: str,
    language: str,
    version_label: str,
    model: str,
    version_id: str | None = None,
) -> ExtractionResult:
    """Validate a draft extraction and convert it into Rule IR."""
    evidence: list[ClauseEvidence] = []
    warnings: list[str] = []
    fields = _to_field_definitions(draft.fields, warnings)
    rules = [
        _to_condition(
            rule,
            language=language,
            source_text=source_text,
            evidence=evidence,
            warnings=warnings,
        )
        for rule in draft.rules
    ]
    exceptions = [
        _to_condition(
            exception,
            language=language,
            source_text=source_text,
            evidence=evidence,
            warnings=warnings,
        )
        for exception in draft.exceptions
    ]
    try:
        rule_set = RuleSet(fields=fields, rules=rules, exceptions=exceptions)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ExtractionValidationError(
            f"Extracted rules do not form a valid RuleSet: {first['msg']}"
        ) from None

    resolved_id = version_id or f"extracted-{_slugify(version_label)}"
    version = PolicyVersion(
        version_id=resolved_id,
        label=version_label,
        description=(
            f"Draft rules extracted from {LANGUAGE_NAMES.get(language, language)} "
            f"source text with {model}. Pending human review."
        ),
        source_document=None,
        is_synthetic=False,
        rule_set=rule_set,
        metadata={
            "extraction": {
                "method": "gemini-structured-json",
                "model": model,
                "language": language,
                "human_review_required": True,
            }
        },
    )
    notes = [*draft.notes, *warnings]
    return ExtractionResult(
        version=version,
        evidence=evidence,
        notes=notes,
        language=language,
        model=model,
    )


def parse_extraction_response(
    raw_text: str,
    *,
    source_text: str,
    language: str,
    version_label: str,
    model: str,
    version_id: str | None = None,
) -> ExtractionResult:
    """Parse raw Gemini JSON text into a validated ExtractionResult."""
    cleaned = _strip_code_fences(raw_text)
    try:
        payload: Any = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ExtractionValidationError(
            f"Gemini response is not valid JSON: {exc.msg}"
        ) from None
    try:
        draft = DraftExtraction.model_validate(payload)
    except ValidationError as exc:
        raise ExtractionValidationError(
            f"Gemini response does not match the extraction schema: "
            f"{exc.errors()[0]['msg']}"
        ) from None
    return build_extraction_result(
        draft,
        source_text=source_text,
        language=language,
        version_label=version_label,
        model=model,
        version_id=version_id,
    )


# ---------------------------------------------------------------------------
# Gemini call
# ---------------------------------------------------------------------------


def _generate_json(
    *, text: str, language: str, version_label: str, settings: Settings
) -> str:
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:  # pragma: no cover - dependency is pinned
        raise ExtractionError("google-genai is not installed") from exc

    api_key = settings.gemini_api_key
    if not api_key:
        raise GeminiNotConfiguredError("GEMINI_API_KEY is not configured.")

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=build_extraction_prompt(text, language, version_label),
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
    except Exception as exc:
        message = str(exc)
        if api_key:
            message = message.replace(api_key, "[redacted]")
        raise ExtractionError(
            f"Gemini extraction failed: {message[:300]}"
        ) from None

    output = getattr(response, "text", None)
    if not output or not output.strip():
        raise ExtractionError("Gemini returned an empty response")
    return output


def extract_policy_version(
    text: str,
    *,
    language: str,
    version_label: str,
    settings: Settings,
    version_id: str | None = None,
) -> ExtractionResult:
    """Extract a validated PolicyVersion from policy text using Gemini."""
    if language not in SUPPORTED_LANGUAGES:
        raise ExtractionError(
            f"Unsupported language {language!r}. Use one of: "
            f"{', '.join(SUPPORTED_LANGUAGES)}."
        )
    if not text or not text.strip():
        raise ExtractionError("Text must not be empty")
    if not settings.gemini_api_key:
        raise GeminiNotConfiguredError(
            "GEMINI_API_KEY is not configured. Add it to backend/.env to enable "
            "AI rule extraction."
        )
    raw = _generate_json(
        text=text, language=language, version_label=version_label, settings=settings
    )
    return parse_extraction_response(
        raw,
        source_text=text,
        language=language,
        version_label=version_label,
        model=settings.gemini_model,
        version_id=version_id,
    )
