"""Rule IR schema for EquiRule AI.

The Rule IR is the single intermediate representation shared by:
- extraction (Gemini structured output),
- cross-lingual alignment (BGE-M3 clause matching),
- formal verification (Z3),
- outcome simulation,
- and the human review UI.

Design goals:
- JSON-serialisable and human-readable.
- Type-checked with Pydantic v2.
- Small enough that every construct has an exact Z3 translation.

Semantics of a RuleSet:
    eligible(profile)  <=>  AND(rules)  AND  NOT( OR(exceptions) )

An empty ``rules`` list means "no restriction" (always eligible) unless an
exception applies.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from enum import Enum
from typing import Annotated, Any, Iterator, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FieldType(str, Enum):
    """Domain type of an applicant field."""

    INTEGER = "integer"
    REAL = "real"
    BOOLEAN = "boolean"
    DATE = "date"


class ComparisonOp(str, Enum):
    """Comparison operators for atomic conditions."""

    LT = "<"
    LE = "<="
    GT = ">"
    GE = ">="
    EQ = "=="
    NE = "!="


class LogicalOp(str, Enum):
    """Logical connectives for composed conditions."""

    AND = "AND"
    OR = "OR"
    NOT = "NOT"


# JSON scalar accepted as the right-hand side of an atomic condition.
ScalarValue = Union[int, float, bool, str]


class FieldDomain(BaseModel):
    """Optional domain restriction for a field.

    Domains describe the shared applicant universe. The verifier applies the
    same domain constraints to both sides of a comparison.
    """

    model_config = ConfigDict(extra="forbid")

    min: int | float | None = None
    max: int | float | None = None
    min_inclusive: bool = True
    max_inclusive: bool = True

    @model_validator(mode="after")
    def _check_bounds(self) -> "FieldDomain":
        for label, bound in (("min", self.min), ("max", self.max)):
            if isinstance(bound, float) and not math.isfinite(bound):
                raise ValueError(f"FieldDomain {label} must be a finite number")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("FieldDomain min must be <= max")
        return self


class FieldDefinition(BaseModel):
    """Declaration of one applicant field used by a rule set."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    type: FieldType
    unit: str | None = None
    description: str | None = None
    domain: FieldDomain | None = None

    @model_validator(mode="after")
    def _check_domain_compatibility(self) -> "FieldDefinition":
        if self.domain is None:
            return self
        if self.type in (FieldType.BOOLEAN, FieldType.DATE):
            raise ValueError(
                f"Field '{self.name}' of type '{self.type.value}' cannot have a domain"
            )
        return self


class AtomicCondition(BaseModel):
    """A single comparison between an applicant field and a constant value."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["atomic"] = "atomic"
    field: str = Field(min_length=1)
    op: ComparisonOp
    value: ScalarValue
    description: str | None = None


class LogicalCondition(BaseModel):
    """A logical composition of one or more conditions."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["logical"] = "logical"
    op: LogicalOp
    operands: list["Condition"] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_arity(self) -> "LogicalCondition":
        if self.op is LogicalOp.NOT and len(self.operands) != 1:
            raise ValueError("NOT takes exactly one operand")
        return self


Condition = Annotated[
    Union[AtomicCondition, LogicalCondition], Field(discriminator="kind")
]
LogicalCondition.model_rebuild()


class RuleSet(BaseModel):
    """A complete, self-contained policy rule set.

    Attributes:
        fields: Field declarations keyed by field name.
        rules: Top-level conditions combined with AND.
        exceptions: Conditions that, when any of them holds, make the
            applicant ineligible (combined with OR, then negated).
    """

    model_config = ConfigDict(extra="forbid")

    fields: dict[str, FieldDefinition] = Field(default_factory=dict)
    rules: list[Condition] = Field(default_factory=list)
    exceptions: list[Condition] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_conditions(self) -> "RuleSet":
        for key, definition in self.fields.items():
            if key != definition.name:
                raise ValueError(
                    f"Field key '{key}' does not match definition name '{definition.name}'"
                )
        for condition in [*self.rules, *self.exceptions]:
            self._validate_condition(condition)
        return self

    def _validate_condition(self, condition: Condition) -> None:
        if isinstance(condition, LogicalCondition):
            for operand in condition.operands:
                self._validate_condition(operand)
            return
        definition = self.fields.get(condition.field)
        if definition is None:
            raise ValueError(
                f"Condition references undeclared field '{condition.field}'"
            )
        if definition.type is FieldType.BOOLEAN and condition.op not in (
            ComparisonOp.EQ,
            ComparisonOp.NE,
        ):
            raise ValueError(
                f"Boolean field '{condition.field}' supports only '==' and '!='"
            )
        try:
            coerce_value(condition.value, definition.type)
        except ValueError as exc:
            raise ValueError(
                f"Condition on '{condition.field}' has value {condition.value!r} "
                f"that does not match type '{definition.type.value}'"
            ) from exc


class PolicyVersion(BaseModel):
    """One version (or variant) of a policy, ready for verification."""

    model_config = ConfigDict(extra="forbid")

    version_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    description: str | None = None
    source_document: str | None = None
    is_synthetic: bool = False
    rule_set: RuleSet
    metadata: dict[str, Any] = Field(default_factory=dict)


def parse_iso_date(value: Any) -> date:
    """Parse an ISO 8601 date string (or a date object) into ``date``."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"Invalid ISO date: {value!r}") from exc
    raise ValueError(f"Expected an ISO date string, got {value!r}")


def coerce_value(value: Any, field_type: FieldType) -> Any:
    """Coerce a raw JSON value into the Python type for ``field_type``.

    Raises:
        ValueError: If the value does not fit the field type.
    """
    if field_type is FieldType.BOOLEAN:
        if isinstance(value, bool):
            return value
        raise ValueError(f"Expected a boolean, got {value!r}")
    if field_type is FieldType.INTEGER:
        if isinstance(value, bool):
            raise ValueError(f"Expected an integer, got {value!r}")
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        raise ValueError(f"Expected an integer, got {value!r}")
    if field_type is FieldType.REAL:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Expected a real number, got {value!r}")
        try:
            number = float(value)
        except OverflowError:
            raise ValueError(
                f"Expected a finite real number, got {value!r}"
            ) from None
        if not math.isfinite(number):
            raise ValueError(f"Expected a finite real number, got {value!r}")
        return number
    if field_type is FieldType.DATE:
        return parse_iso_date(value)
    raise ValueError(f"Unsupported field type: {field_type!r}")


def iter_atomic(condition: Condition) -> Iterator[AtomicCondition]:
    """Yield every atomic condition inside ``condition`` in stable order."""
    if isinstance(condition, AtomicCondition):
        yield condition
        return
    for operand in condition.operands:
        yield from iter_atomic(operand)


def referenced_fields(rule_set: RuleSet) -> set[str]:
    """Return the set of field names used by rules or exceptions."""
    names: set[str] = set()
    for condition in [*rule_set.rules, *rule_set.exceptions]:
        for atom in iter_atomic(condition):
            names.add(atom.field)
    return names


def format_condition(condition: Condition) -> str:
    """Render a condition as a compact, deterministic text form."""
    if isinstance(condition, AtomicCondition):
        value = condition.value
        if isinstance(value, bool):
            rendered = "True" if value else "False"
        elif isinstance(value, str):
            rendered = f'"{value}"'
        else:
            rendered = str(value)
        return f"{condition.field} {condition.op.value} {rendered}"
    if condition.op is LogicalOp.NOT:
        return f"NOT ({format_condition(condition.operands[0])})"
    joiner = f" {condition.op.value} "
    return "(" + joiner.join(format_condition(o) for o in condition.operands) + ")"
