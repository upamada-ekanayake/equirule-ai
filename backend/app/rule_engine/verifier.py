"""Formal equivalence checker for policy versions, backed by Z3.

Two rule sets A and B are logically equivalent over the shared field universe
when their symmetric difference is unsatisfiable:

    (A and not B) or (B and not A) is UNSAT

The checker tests both directions separately, so every satisfiable direction
yields a concrete counterexample witness. Each witness is re-checked with the
deterministic evaluator before it is returned.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from enum import Enum
from typing import Any, Literal, Mapping

import z3
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .schema import (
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
    coerce_value,
    format_condition,
    iter_atomic,
    referenced_fields,
)
from .simulator import evaluate_profile


class EquivalenceStatus(str, Enum):
    """Outcome of an equivalence check."""

    EQUIVALENT = "EQUIVALENT"
    NOT_EQUIVALENT = "NOT_EQUIVALENT"
    INVALID = "INVALID"
    UNKNOWN = "UNKNOWN"


class Counterexample(BaseModel):
    """A concrete applicant profile that separates two policy versions."""

    model_config = ConfigDict(extra="forbid")

    direction: Literal["A_ONLY", "B_ONLY"]
    witness: dict[str, Any]
    explanation: str


class VerificationResult(BaseModel):
    """Complete result of comparing two policy versions."""

    model_config = ConfigDict(extra="forbid")

    version_a: str
    version_b: str
    status: EquivalenceStatus
    equivalent: bool
    a_not_b_solver: str = "not_run"  # "sat" | "unsat" | "unknown" | "not_run"
    b_not_a_solver: str = "not_run"
    counterexamples: list[Counterexample] = Field(default_factory=list)
    missing_in_b: list[str] = Field(default_factory=list)
    extra_in_b: list[str] = Field(default_factory=list)
    missing_rules_in_b: list[str] = Field(default_factory=list)
    extra_rules_in_b: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Z3 translation
# ---------------------------------------------------------------------------


def _z3_var(definition: FieldDefinition) -> z3.ExprRef:
    """Return the Z3 constant for a field.

    INTEGER and DATE fields become ``Int`` (dates use their ordinal), REAL
    fields become ``Real``, and BOOLEAN fields become ``Bool``.
    """
    if definition.type is FieldType.BOOLEAN:
        return z3.Bool(definition.name)
    if definition.type is FieldType.REAL:
        return z3.Real(definition.name)
    return z3.Int(definition.name)


def _z3_value(value: Any, field_type: FieldType) -> z3.ExprRef:
    """Translate a validated IR value into a Z3 constant."""
    coerced = coerce_value(value, field_type)
    if field_type is FieldType.BOOLEAN:
        return z3.BoolVal(coerced)
    if field_type is FieldType.DATE:
        return z3.IntVal(coerced.toordinal())
    if field_type is FieldType.REAL:
        return z3.RealVal(coerced)
    return z3.IntVal(int(coerced))


def _translate_atomic(
    atom: AtomicCondition, fields: Mapping[str, FieldDefinition]
) -> z3.BoolRef:
    definition = fields[atom.field]
    var = _z3_var(definition)
    rhs = _z3_value(atom.value, definition.type)
    op = atom.op
    if op is ComparisonOp.EQ:
        return var == rhs
    if op is ComparisonOp.NE:
        return var != rhs
    if op is ComparisonOp.LT:
        return var < rhs
    if op is ComparisonOp.LE:
        return var <= rhs
    if op is ComparisonOp.GT:
        return var > rhs
    if op is ComparisonOp.GE:
        return var >= rhs
    raise ValueError(f"Unsupported comparison operator: {op!r}")


def _translate_condition(
    condition: Condition, fields: Mapping[str, FieldDefinition]
) -> z3.BoolRef:
    if isinstance(condition, AtomicCondition):
        return _translate_atomic(condition, fields)
    operands = [_translate_condition(o, fields) for o in condition.operands]
    if condition.op is LogicalOp.AND:
        return z3.And(*operands)
    if condition.op is LogicalOp.OR:
        return z3.Or(*operands)
    if condition.op is LogicalOp.NOT:
        return z3.Not(operands[0])
    raise ValueError(f"Unsupported logical operator: {condition.op!r}")


def _translate_rule_set(rule_set: RuleSet) -> z3.BoolRef:
    """Translate a RuleSet into a Z3 eligibility formula."""
    fields = rule_set.fields
    conjuncts = [_translate_condition(rule, fields) for rule in rule_set.rules]
    formula: z3.BoolRef = z3.And(*conjuncts) if conjuncts else z3.BoolVal(True)
    if rule_set.exceptions:
        disjuncts = [
            _translate_condition(exception, fields)
            for exception in rule_set.exceptions
        ]
        formula = z3.And(formula, z3.Not(z3.Or(*disjuncts)))
    return formula


def _domain_constraints(
    definitions: Mapping[str, FieldDefinition], domains: Mapping[str, FieldDomain]
) -> list[z3.BoolRef]:
    constraints: list[z3.BoolRef] = []
    for name, domain in domains.items():
        definition = definitions[name]
        var = _z3_var(definition)
        if domain.min is not None:
            bound = _z3_value(domain.min, definition.type)
            constraints.append(var >= bound if domain.min_inclusive else var > bound)
        if domain.max is not None:
            bound = _z3_value(domain.max, definition.type)
            constraints.append(var <= bound if domain.max_inclusive else var < bound)
    return constraints


# ---------------------------------------------------------------------------
# Merging field definitions and structural comparison
# ---------------------------------------------------------------------------


def _intersect_domains(
    first: FieldDomain | None, second: FieldDomain | None
) -> FieldDomain | None:
    """Return the tighter of two domains (None means "no restriction")."""
    if first is None:
        return second
    if second is None:
        return first

    mins = [(d.min, d.min_inclusive) for d in (first, second) if d.min is not None]
    if mins:
        min_value = max(value for value, _ in mins)
        min_inclusive = all(
            inclusive for value, inclusive in mins if value == min_value
        )
    else:
        min_value = None
        min_inclusive = True

    maxs = [(d.max, d.max_inclusive) for d in (first, second) if d.max is not None]
    if maxs:
        max_value = min(value for value, _ in maxs)
        max_inclusive = all(
            inclusive for value, inclusive in maxs if value == max_value
        )
    else:
        max_value = None
        max_inclusive = True

    return FieldDomain(
        min=min_value,
        max=max_value,
        min_inclusive=min_inclusive,
        max_inclusive=max_inclusive,
    )


def _format_domain(domain: FieldDomain | None) -> str:
    """Render a domain compactly for notes (e.g. ``[16, 60]``)."""
    if domain is None:
        return "none"
    low = "-inf" if domain.min is None else str(domain.min)
    high = "+inf" if domain.max is None else str(domain.max)
    left = "[" if domain.min_inclusive else "("
    right = "]" if domain.max_inclusive else ")"
    return f"{left}{low}, {high}{right}"


def _is_empty_domain(domain: FieldDomain) -> bool:
    """True when a domain contains no value at all."""
    if domain.min is None or domain.max is None:
        return False
    if domain.min > domain.max:
        return True
    return domain.min == domain.max and not (
        domain.min_inclusive and domain.max_inclusive
    )


def _rule_counter(rule_set: RuleSet) -> Counter[str]:
    counter: Counter[str] = Counter(
        f"rule: {format_condition(rule)}" for rule in rule_set.rules
    )
    counter.update(
        f"exception: {format_condition(exception)}"
        for exception in rule_set.exceptions
    )
    return counter


def _diff_rule_text(rule_set_a: RuleSet, rule_set_b: RuleSet) -> tuple[list[str], list[str]]:
    """Return textual rules present only in A and only in B."""
    count_a = _rule_counter(rule_set_a)
    count_b = _rule_counter(rule_set_b)
    missing_in_b = sorted((count_a - count_b).elements())
    extra_in_b = sorted((count_b - count_a).elements())
    return missing_in_b, extra_in_b


# ---------------------------------------------------------------------------
# Counterexample extraction
# ---------------------------------------------------------------------------


def _z3_to_python(value: z3.ExprRef, field_type: FieldType) -> Any:
    """Convert a Z3 model value back into a plain Python value."""
    if field_type is FieldType.BOOLEAN:
        return bool(z3.is_true(value))
    if field_type is FieldType.REAL:
        if value.is_int():
            return float(value.as_long())
        fraction = value.as_fraction()
        if isinstance(fraction, tuple):
            numerator, denominator = fraction
        else:
            numerator, denominator = fraction.numerator, fraction.denominator
        return float(numerator) / float(denominator)
    number = value.as_long()
    if field_type is FieldType.DATE:
        if number < 1:
            return date.min.isoformat()
        try:
            return date.fromordinal(number).isoformat()
        except ValueError:
            return date.max.isoformat()
    return int(number)


def _extract_witness(
    model: z3.ModelRef,
    field_order: list[str],
    definitions: Mapping[str, FieldDefinition],
) -> dict[str, Any]:
    witness: dict[str, Any] = {}
    for name in field_order:
        definition = definitions[name]
        var = _z3_var(definition)
        evaluated = model.eval(var, model_completion=True)
        witness[name] = _z3_to_python(evaluated, definition.type)
    return witness


def _json_value(value: Any, field_type: FieldType) -> Any:
    """Normalise a value into its JSON representation for the field type."""
    coerced = coerce_value(value, field_type)
    if field_type is FieldType.DATE:
        return coerced.isoformat()
    if field_type is FieldType.REAL:
        return float(coerced)
    if field_type is FieldType.BOOLEAN:
        return bool(coerced)
    return int(coerced)


def _preferred_values(
    definition: FieldDefinition, rule_sets: tuple[RuleSet, ...]
) -> list[Any]:
    """Return readable candidate values for a field, in preference order.

    Constants that appear in the compared rules come first, because they are
    the boundaries a human reader cares about. Declared domain bounds follow.
    """
    if definition.type is FieldType.BOOLEAN:
        return [False, True]

    candidates: list[Any] = []
    for rule_set in rule_sets:
        for condition in [*rule_set.rules, *rule_set.exceptions]:
            for atom in iter_atomic(condition):
                if atom.field != definition.name:
                    continue
                try:
                    rendered = _json_value(atom.value, definition.type)
                except ValueError:
                    continue
                if rendered not in candidates:
                    candidates.append(rendered)

    numbers = sorted(
        c
        for c in candidates
        if isinstance(c, (int, float)) and not isinstance(c, bool)
    )
    others = [
        c
        for c in candidates
        if not (isinstance(c, (int, float)) and not isinstance(c, bool))
    ]
    ordered: list[Any] = [*numbers, *others]

    domain = definition.domain
    if domain is not None:
        for bound in (domain.min, domain.max):
            if bound is None:
                continue
            rendered = _json_value(bound, definition.type)
            if rendered not in ordered:
                ordered.append(rendered)
    return ordered


def _prefer_readable_witness(
    direction: Literal["A_ONLY", "B_ONLY"],
    witness: dict[str, Any],
    version_a: PolicyVersion,
    version_b: PolicyVersion,
    field_order: list[str],
    definitions: Mapping[str, FieldDefinition],
) -> dict[str, Any]:
    """Try to replace arbitrary free values with readable boundary values.

    Soundness is unchanged: every trial candidate is checked with the
    deterministic evaluator, and the caller re-validates the final witness.
    """
    expected = (True, False) if direction == "A_ONLY" else (False, True)

    def separates(candidate: dict[str, Any]) -> bool:
        return (
            evaluate_profile(version_a.rule_set, candidate),
            evaluate_profile(version_b.rule_set, candidate),
        ) == expected

    if not separates(witness):
        return witness

    improved = dict(witness)
    rule_sets = (version_a.rule_set, version_b.rule_set)
    for name in field_order:
        definition = definitions[name]
        for candidate in _preferred_values(definition, rule_sets):
            if candidate == improved.get(name):
                continue
            trial = {**improved, name: candidate}
            if separates(trial):
                improved = trial
                break
    return improved


def _build_counterexample(
    direction: Literal["A_ONLY", "B_ONLY"],
    witness: dict[str, Any],
    version_a: PolicyVersion,
    version_b: PolicyVersion,
) -> Counterexample:
    """Validate a witness with the deterministic evaluator and describe it."""
    eligible_a = evaluate_profile(version_a.rule_set, witness)
    eligible_b = evaluate_profile(version_b.rule_set, witness)
    expected = (True, False) if direction == "A_ONLY" else (False, True)
    if (eligible_a, eligible_b) != expected:
        raise RuntimeError(
            "Z3 counterexample failed deterministic re-validation: "
            f"witness={witness!r}, A={eligible_a}, B={eligible_b}, direction={direction}"
        )
    eligible_version = version_a if direction == "A_ONLY" else version_b
    rejected_version = version_b if direction == "A_ONLY" else version_a
    profile_text = ", ".join(f"{name}={value}" for name, value in witness.items())
    explanation = (
        f"Profile ({profile_text}) is eligible under '{eligible_version.label}' "
        f"but not under '{rejected_version.label}'."
    )
    return Counterexample(
        direction=direction, witness=witness, explanation=explanation
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def verify_equivalence(
    version_a: PolicyVersion, version_b: PolicyVersion
) -> VerificationResult:
    """Check exact logical equivalence of two policy versions with Z3.

    Steps:
    1. Compare the referenced field universe (detects missing/extra fields).
    2. Compare field types and report textual rule differences.
    3. Translate both rule sets into Z3 formulas over the same field constants.
    4. Check ``A and not B`` and ``B and not A`` for satisfiability.
    5. Extract and re-validate a counterexample for each satisfiable direction.
    """
    rule_set_a = version_a.rule_set
    rule_set_b = version_b.rule_set

    used_a = referenced_fields(rule_set_a)
    used_b = referenced_fields(rule_set_b)
    missing_in_b = sorted(used_a - used_b)
    extra_in_b = sorted(used_b - used_a)
    missing_rules_in_b, extra_rules_in_b = _diff_rule_text(rule_set_a, rule_set_b)

    type_conflicts = sorted(
        name
        for name in used_a & used_b
        if rule_set_a.fields[name].type is not rule_set_b.fields[name].type
    )

    invalid_reasons: list[str] = []
    if missing_in_b:
        invalid_reasons.append(
            f"Fields used in A but not in B: {', '.join(missing_in_b)}"
        )
    if extra_in_b:
        invalid_reasons.append(
            f"Fields used in B but not in A: {', '.join(extra_in_b)}"
        )
    if type_conflicts:
        invalid_reasons.append(
            f"Field type conflicts: {', '.join(type_conflicts)}"
        )

    if invalid_reasons:
        return VerificationResult(
            version_a=version_a.version_id,
            version_b=version_b.version_id,
            status=EquivalenceStatus.INVALID,
            equivalent=False,
            missing_in_b=missing_in_b,
            extra_in_b=extra_in_b,
            missing_rules_in_b=missing_rules_in_b,
            extra_rules_in_b=extra_rules_in_b,
            notes=invalid_reasons
            + ["The field universe differs, so the solver was not run."],
        )

    # Shared field order: A's declaration order first, then B-only declarations.
    field_order: list[str] = []
    for name in [*rule_set_a.fields.keys(), *rule_set_b.fields.keys()]:
        if name in (used_a | used_b) and name not in field_order:
            field_order.append(name)

    definitions: dict[str, FieldDefinition] = {}
    for name in field_order:
        definition_a = rule_set_a.fields.get(name)
        definition_b = rule_set_b.fields.get(name)
        definitions[name] = definition_a if definition_a is not None else definition_b  # type: ignore[assignment]

    notes: list[str] = []
    domains: dict[str, FieldDomain] = {}
    domain_errors: list[str] = []
    for name in field_order:
        definition_a = rule_set_a.fields.get(name)
        definition_b = rule_set_b.fields.get(name)
        domain_a = definition_a.domain if definition_a is not None else None
        domain_b = definition_b.domain if definition_b is not None else None
        if domain_a is not None and domain_b is not None and domain_a != domain_b:
            notes.append(
                f"Field '{name}' has different declared domains; "
                "their intersection is used for both sides."
            )
        disjoint_note = (
            f"Field '{name}' has disjoint declared domains "
            f"(A: {_format_domain(domain_a)}, B: {_format_domain(domain_b)})."
        )
        try:
            merged_domain = _intersect_domains(domain_a, domain_b)
        except ValidationError:
            domain_errors.append(disjoint_note)
            continue
        if merged_domain is not None and _is_empty_domain(merged_domain):
            domain_errors.append(disjoint_note)
            continue
        if merged_domain is not None:
            domains[name] = merged_domain

    if domain_errors:
        return VerificationResult(
            version_a=version_a.version_id,
            version_b=version_b.version_id,
            status=EquivalenceStatus.INVALID,
            equivalent=False,
            missing_in_b=missing_in_b,
            extra_in_b=extra_in_b,
            missing_rules_in_b=missing_rules_in_b,
            extra_rules_in_b=extra_rules_in_b,
            notes=domain_errors
            + ["The declared domains do not intersect, so the solver was not run."],
        )

    formula_a = _translate_rule_set(rule_set_a)
    formula_b = _translate_rule_set(rule_set_b)
    constraints = _domain_constraints(definitions, domains)

    solver_a_not_b = z3.Solver()
    solver_a_not_b.add(*constraints)
    solver_a_not_b.add(formula_a)
    solver_a_not_b.add(z3.Not(formula_b))

    solver_b_not_a = z3.Solver()
    solver_b_not_a.add(*constraints)
    solver_b_not_a.add(formula_b)
    solver_b_not_a.add(z3.Not(formula_a))

    result_a_not_b = solver_a_not_b.check()
    result_b_not_a = solver_b_not_a.check()

    def _solver_status(result: z3.CheckSatResult) -> str:
        return str(result)  # "sat" | "unsat" | "unknown"

    a_not_b_status = _solver_status(result_a_not_b)
    b_not_a_status = _solver_status(result_b_not_a)

    counterexamples: list[Counterexample] = []
    if result_a_not_b == z3.sat:
        witness = _extract_witness(
            solver_a_not_b.model(), field_order, definitions
        )
        witness = _prefer_readable_witness(
            "A_ONLY", witness, version_a, version_b, field_order, definitions
        )
        counterexamples.append(
            _build_counterexample("A_ONLY", witness, version_a, version_b)
        )
    if result_b_not_a == z3.sat:
        witness = _extract_witness(
            solver_b_not_a.model(), field_order, definitions
        )
        witness = _prefer_readable_witness(
            "B_ONLY", witness, version_a, version_b, field_order, definitions
        )
        counterexamples.append(
            _build_counterexample("B_ONLY", witness, version_a, version_b)
        )

    if result_a_not_b == z3.unsat and result_b_not_a == z3.unsat:
        status = EquivalenceStatus.EQUIVALENT
    elif result_a_not_b == z3.unknown or result_b_not_a == z3.unknown:
        status = EquivalenceStatus.UNKNOWN
        notes.append("Z3 returned unknown for at least one direction.")
    else:
        status = EquivalenceStatus.NOT_EQUIVALENT

    if counterexamples:
        notes.append(
            "Counterexamples were re-validated with the deterministic evaluator."
        )

    return VerificationResult(
        version_a=version_a.version_id,
        version_b=version_b.version_id,
        status=status,
        equivalent=status is EquivalenceStatus.EQUIVALENT,
        a_not_b_solver=a_not_b_status,
        b_not_a_solver=b_not_a_status,
        counterexamples=counterexamples,
        missing_in_b=missing_in_b,
        extra_in_b=extra_in_b,
        missing_rules_in_b=missing_rules_in_b,
        extra_rules_in_b=extra_rules_in_b,
        notes=notes,
    )
