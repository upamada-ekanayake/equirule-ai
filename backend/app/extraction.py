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
from typing import Any, Literal, Sequence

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


class GeminiUnavailableError(ExtractionError):
    """Raised when Gemini is rate-limited (429) or temporarily unavailable (503)."""

    def __init__(
        self,
        message: str,
        *,
        http_status: int = 503,
        code: str = "gemini_unavailable",
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.code = code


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


class CanonicalField(BaseModel):
    """A field id from a source version that a target extraction should reuse."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    type: Literal["integer", "real", "boolean", "date"]
    unit: str | None = Field(default=None, max_length=50)
    description: str | None = Field(default=None, max_length=300)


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


def build_canonical_field_section(
    canonical_fields: Sequence[CanonicalField] | None,
) -> str:
    """Render the shared-schema instruction block for the extraction prompt."""
    if not canonical_fields:
        return ""
    lines = []
    for field in canonical_fields:
        details = field.name + ": " + field.type
        if field.unit:
            details += " (unit: " + field.unit + ")"
        if field.description:
            details += " - " + field.description
        lines.append("- " + details)
    rendered = "\n".join(lines)
    return (
        "\nSHARED SCHEMA (from the source version):\n"
        "Reuse these exact field ids and types whenever the document below "
        "describes the same concept. Do not rename or restyle them. Only invent "
        "a new snake_case field id when the document states a genuinely new or "
        "additional condition. Keep each reused field's type and unit, and write "
        "reused ids exactly as listed. If you reuse a field, mention it in notes.\n"
        + rendered
        + "\n"
    )


def build_extraction_prompt(
    text: str,
    language: str,
    version_label: str,
    canonical_fields: Sequence[CanonicalField] | None = None,
) -> str:
    """Build the deterministic extraction prompt for Gemini."""
    language_name = LANGUAGE_NAMES.get(language, language)
    canonical_section = build_canonical_field_section(canonical_fields)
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
{canonical_section}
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
    field_types: dict[str, FieldType],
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
        value = draft.value
        if (
            field_types.get(draft.field) is FieldType.INTEGER
            and isinstance(value, float)
            and not isinstance(value, bool)
            and value.is_integer()
        ):
            warnings.append(
                f"Normalized whole-number float {value!r} to integer "
                f"{int(value)} for field '{draft.field}'"
            )
            value = int(value)
        quote = draft.source_quote.strip()
        if not quote:
            warnings.append(
                f"No source_quote for rule '{draft.field} {op.value} {draft.value!r}'"
            )
        elif not _quote_is_verbatim(quote, source_text):
            warnings.append(
                f"source_quote for rule '{draft.field} {op.value} {value!r}' "
                "was not found verbatim in the document text"
            )
        evidence.append(
            ClauseEvidence(
                field=draft.field,
                op=op.value,
                value=value,
                source_quote=quote,
                language=language,
                confidence=draft.confidence,
                extraction_notes=draft.extraction_notes,
            )
        )
        return AtomicCondition(
            field=draft.field,
            op=op,
            value=value,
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
            field_types=field_types,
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
    canonical_fields: Sequence[CanonicalField] | None = None,
) -> ExtractionResult:
    """Validate a draft extraction and convert it into Rule IR."""
    evidence: list[ClauseEvidence] = []
    warnings: list[str] = []
    fields = _to_field_definitions(draft.fields, warnings)
    field_types = {
        name: definition.type for name, definition in fields.items()
    }
    rules = [
        _to_condition(
            rule,
            language=language,
            source_text=source_text,
            evidence=evidence,
            warnings=warnings,
            field_types=field_types,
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
            field_types=field_types,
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
                "schema_guided": bool(canonical_fields),
                "canonical_fields": [field.name for field in canonical_fields or ()],
            }
        },
    )
    notes = [*draft.notes, *warnings]
    if canonical_fields:
        notes.append(
            f"Schema-guided extraction: {len(canonical_fields)} canonical field "
            "id(s) were offered for reuse."
        )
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
    canonical_fields: Sequence[CanonicalField] | None = None,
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
        canonical_fields=canonical_fields,
    )


# ---------------------------------------------------------------------------
# Gemini call
# ---------------------------------------------------------------------------


def _gemini_error_to_extraction_error(
    exc: BaseException, api_key: str | None
) -> ExtractionError:
    """Map a Gemini SDK failure to a clean, secret-free error.

    Transient rate-limit (429) and unavailability (503) failures become a
    ``GeminiUnavailableError`` with a retry hint. Every other failure becomes
    a generic ``ExtractionError``. The API key is always redacted.
    """
    message = str(exc)
    if api_key:
        message = message.replace(api_key, "[redacted]")
    codes: set[int] = set()
    for attr in ("code", "status_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            codes.add(value)
    lowered = message.lower()
    status_value = getattr(exc, "status", None)
    if isinstance(status_value, str):
        lowered = f"{lowered} {status_value.lower()}"

    if (
        429 in codes
        or "429" in lowered
        or "resource_exhausted" in lowered
        or "rate limit" in lowered
        or "quota" in lowered
    ):
        return GeminiUnavailableError(
            "Gemini rate limit reached (HTTP 429). Wait a moment and retry.",
            http_status=429,
            code="gemini_rate_limited",
        )
    if (
        503 in codes
        or "503" in lowered
        or "unavailable" in lowered
        or "overloaded" in lowered
        or "high demand" in lowered
    ):
        return GeminiUnavailableError(
            "Gemini is temporarily unavailable (HTTP 503). Retry in a moment.",
            http_status=503,
            code="gemini_unavailable",
        )
    return ExtractionError(f"Gemini extraction failed: {message[:300]}")


def _generate_json(
    *,
    text: str,
    language: str,
    version_label: str,
    settings: Settings,
    canonical_fields: Sequence[CanonicalField] | None = None,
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
            contents=build_extraction_prompt(
                text, language, version_label, canonical_fields
            ),
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
    except Exception as exc:
        raise _gemini_error_to_extraction_error(exc, api_key) from None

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
    canonical_fields: Sequence[CanonicalField] | None = None,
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
        text=text,
        language=language,
        version_label=version_label,
        settings=settings,
        canonical_fields=canonical_fields,
    )
    return parse_extraction_response(
        raw,
        source_text=text,
        language=language,
        version_label=version_label,
        model=settings.gemini_model,
        version_id=version_id,
        canonical_fields=canonical_fields,
    )
