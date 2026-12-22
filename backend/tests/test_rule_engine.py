"""Tests for the EquiRule AI Rule Engine (Rule IR, Z3 verifier, simulator).

Covers:
- Baseline vs synthetic Variant A (age <= 24): NOT_EQUIVALENT, witness age == 24.
- Baseline vs synthetic Variant B (income < 500000): NOT_EQUIVALENT, witness income == 500000.
- Baseline vs Control (age <= 23): EQUIVALENT (UNSAT) over integer age.
- 36-profile deterministic simulation counts and flipped profiles (exact math).
- Missing rule / extra rule detection.
- Negation, AND/OR composition, and exception semantics.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.rule_engine.schema import (
    FieldType,
    PolicyVersion,
    RuleSet,
    format_condition,
)
from app.rule_engine.simulator import (
    ProfileFieldError,
    build_profiles,
    evaluate_profile,
    simulate,
)
from app.rule_engine.verifier import EquivalenceStatus, verify_equivalence

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "data" / "mahapola_poc.json"
GRID_KEYS = (
    "age",
    "annual_parental_income",
    "previous_scholarship",
    "currently_employed",
)


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def poc_data() -> dict[str, Any]:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def versions(poc_data: dict[str, Any]) -> dict[str, PolicyVersion]:
    return {
        key: PolicyVersion.model_validate(payload)
        for key, payload in poc_data["versions"].items()
    }


@pytest.fixture(scope="module")
def base_rules(versions: dict[str, PolicyVersion]) -> list[dict[str, Any]]:
    return versions["baseline"].model_dump(mode="json")["rule_set"]["rules"]


def _atom(field: str, op: str, value: Any) -> dict[str, Any]:
    return {"kind": "atomic", "field": field, "op": op, "value": value}


def _not(operand: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "logical", "op": "NOT", "operands": [operand]}


def _and(*operands: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "logical", "op": "AND", "operands": list(operands)}


def _or(*operands: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "logical", "op": "OR", "operands": list(operands)}


def _remix(
    version: PolicyVersion,
    *,
    rules: list[dict[str, Any]] | None = None,
    exceptions: list[dict[str, Any]] | None = None,
    extra_fields: dict[str, dict[str, Any]] | None = None,
    version_id: str | None = None,
) -> PolicyVersion:
    """Return a copy of ``version`` with selected parts replaced."""
    payload = version.model_dump(mode="json")
    if rules is not None:
        payload["rule_set"]["rules"] = rules
    if exceptions is not None:
        payload["rule_set"]["exceptions"] = exceptions
    if extra_fields:
        payload["rule_set"]["fields"].update(extra_fields)
    if version_id is not None:
        payload["version_id"] = version_id
        payload["label"] = version_id
    return PolicyVersion.model_validate(payload)


def _counterexample(result, direction: str):
    matches = [c for c in result.counterexamples if c.direction == direction]
    assert len(matches) == 1, f"expected exactly one {direction} counterexample"
    return matches[0]


def _profile_key(profile: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(profile[key] for key in GRID_KEYS)


# ---------------------------------------------------------------------------
# Source data labelling
# ---------------------------------------------------------------------------


def test_poc_data_labels_synthetic_variants(poc_data, versions):
    assert versions["baseline"].is_synthetic is False
    assert versions["variant_a"].is_synthetic is True
    assert versions["variant_b"].is_synthetic is True
    assert versions["control"].is_synthetic is True

    notice = poc_data["metadata"]["synthetic_notice"].lower()
    assert "synthetic" in notice
    assert "not real errors" in notice
    assert "simulation_grid" in poc_data and len(poc_data["simulation_grid"]) == 4


# ---------------------------------------------------------------------------
# Z3 equivalence: Baseline vs Variant A
# ---------------------------------------------------------------------------


def test_baseline_vs_variant_a_is_not_equivalent(versions):
    baseline = versions["baseline"]
    variant_a = versions["variant_a"]

    result = verify_equivalence(baseline, variant_a)

    assert result.status is EquivalenceStatus.NOT_EQUIVALENT
    assert result.equivalent is False
    # Baseline implies Variant A, so Baseline & !Variant A is UNSAT.
    assert result.a_not_b_solver == "unsat"
    # Variant A & !Baseline is SAT at age == 24.
    assert result.b_not_a_solver == "sat"
    assert result.missing_in_b == []
    assert result.extra_in_b == []

    counterexample = _counterexample(result, "B_ONLY")
    witness = counterexample.witness
    assert set(witness) == set(GRID_KEYS)
    assert witness["age"] == 24
    assert witness["age"] <= 24
    assert isinstance(witness["annual_parental_income"], int)
    assert 0 <= witness["annual_parental_income"] <= 500000
    # Readable witness preference picks the rule boundary value when it works.
    assert witness == {
        "age": 24,
        "annual_parental_income": 500000,
        "previous_scholarship": False,
        "currently_employed": False,
    }
    assert witness["previous_scholarship"] is False
    assert witness["currently_employed"] is False

    # The witness is genuinely accepted by Variant A and rejected by Baseline.
    assert evaluate_profile(variant_a.rule_set, witness) is True
    assert evaluate_profile(baseline.rule_set, witness) is False
    assert "Variant A" in counterexample.explanation
    assert "Baseline" in counterexample.explanation


# ---------------------------------------------------------------------------
# Z3 equivalence: Baseline vs Variant B
# ---------------------------------------------------------------------------


def test_baseline_vs_variant_b_is_not_equivalent(versions):
    baseline = versions["baseline"]
    variant_b = versions["variant_b"]

    result = verify_equivalence(baseline, variant_b)

    assert result.status is EquivalenceStatus.NOT_EQUIVALENT
    assert result.equivalent is False
    # Baseline & !Variant B is SAT at income == 500000.
    assert result.a_not_b_solver == "sat"
    # Variant B implies Baseline, so Variant B & !Baseline is UNSAT.
    assert result.b_not_a_solver == "unsat"
    assert result.missing_in_b == []
    assert result.extra_in_b == []

    counterexample = _counterexample(result, "A_ONLY")
    witness = counterexample.witness
    assert witness["annual_parental_income"] == 500000
    assert witness["age"] < 24
    assert 16 <= witness["age"] <= 60
    assert witness["previous_scholarship"] is False
    assert witness["currently_employed"] is False

    assert evaluate_profile(baseline.rule_set, witness) is True
    assert evaluate_profile(variant_b.rule_set, witness) is False
    assert "Baseline" in counterexample.explanation
    assert "Variant B" in counterexample.explanation


# ---------------------------------------------------------------------------
# Z3 equivalence: Baseline vs Control
# ---------------------------------------------------------------------------


def test_baseline_vs_control_is_equivalent(versions):
    baseline = versions["baseline"]
    control = versions["control"]

    result = verify_equivalence(baseline, control)

    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True
    assert result.a_not_b_solver == "unsat"
    assert result.b_not_a_solver == "unsat"
    assert result.counterexamples == []
    assert result.missing_in_b == []
    assert result.extra_in_b == []
    # The rule text differs (age < 24 vs age <= 23) even though the logic is equal.
    assert result.missing_rules_in_b == ["rule: age < 24"]
    assert result.extra_rules_in_b == ["rule: age <= 23"]


def test_control_equivalence_depends_on_integer_age_domain(versions):
    """The control rewrite is only valid over integers, not over reals."""

    baseline = versions["baseline"]
    payload = versions["control"].model_dump(mode="json")
    payload["version_id"] = "control_real_age"
    payload["label"] = "Control with real age"
    payload["rule_set"]["fields"]["age"] = {
        "name": "age",
        "type": "real",
        "unit": "years",
        "description": "Age as a real number (to show domain sensitivity)",
        "domain": {"min": 16, "max": 60},
    }
    real_control = PolicyVersion.model_validate(payload)

    result = verify_equivalence(baseline, real_control)

    # Field type conflict (integer vs real) is reported as INVALID.
    assert result.status is EquivalenceStatus.INVALID
    assert result.equivalent is False


# ---------------------------------------------------------------------------
# 36-profile deterministic simulation
# ---------------------------------------------------------------------------


def test_simulation_over_36_profiles_exact_counts(poc_data, versions):
    profiles = build_profiles(poc_data["simulation_grid"])
    assert len(profiles) == 36
    assert len({_profile_key(p) for p in profiles}) == 36

    # Independent reference predicates for the exact math.
    def baseline_ok(p):
        return (
            p["age"] < 24
            and p["annual_parental_income"] <= 500000
            and p["previous_scholarship"] is False
            and p["currently_employed"] is False
        )

    def variant_a_ok(p):
        return (
            p["age"] <= 24
            and p["annual_parental_income"] <= 500000
            and p["previous_scholarship"] is False
            and p["currently_employed"] is False
        )

    def variant_b_ok(p):
        return (
            p["age"] < 24
            and p["annual_parental_income"] < 500000
            and p["previous_scholarship"] is False
            and p["currently_employed"] is False
        )

    def control_ok(p):
        return (
            p["age"] <= 23
            and p["annual_parental_income"] <= 500000
            and p["previous_scholarship"] is False
            and p["currently_employed"] is False
        )

    expected_counts = {
        "baseline": sum(baseline_ok(p) for p in profiles),
        "variant_a": sum(variant_a_ok(p) for p in profiles),
        "variant_b": sum(variant_b_ok(p) for p in profiles),
        "control": sum(control_ok(p) for p in profiles),
    }
    # 2*2*1*1 = 4, 3*2*1*1 = 6, 2*1*1*1 = 2, 2*2*1*1 = 4.
    assert expected_counts == {
        "baseline": 4,
        "variant_a": 6,
        "variant_b": 2,
        "control": 4,
    }

    rule_sets = {key: version.rule_set for key, version in versions.items()}
    result = simulate(rule_sets, profiles, reference="baseline")

    assert result.total_profiles == 36
    assert result.reference_version == "baseline"
    assert result.eligible_counts == expected_counts
    assert result.flipped_counts == {
        "baseline": 0,
        "variant_a": 2,
        "variant_b": 2,
        "control": 0,
    }
    assert result.any_flip_profile_count == 4


def test_simulation_flipped_profiles_are_exact(poc_data, versions):
    profiles = build_profiles(poc_data["simulation_grid"])
    rule_sets = {key: version.rule_set for key, version in versions.items()}
    result = simulate(rule_sets, profiles, reference="baseline")

    # Variant A flips only age == 24 profiles that satisfy the income and boolean rules.
    flips_a = result.flipped_profiles["variant_a"]
    assert {_profile_key(f.profile) for f in flips_a} == {
        (24, 450000, False, False),
        (24, 500000, False, False),
    }
    for flip in flips_a:
        assert flip.reference_eligible is False
        assert flip.version_eligible is True

    # Variant B flips only income == 500000 profiles that satisfy the age and boolean rules.
    flips_b = result.flipped_profiles["variant_b"]
    assert {_profile_key(f.profile) for f in flips_b} == {
        (22, 500000, False, False),
        (23, 500000, False, False),
    }
    for flip in flips_b:
        assert flip.reference_eligible is True
        assert flip.version_eligible is False

    # The control variant never flips a profile.
    assert result.flipped_profiles["control"] == []
    assert result.flipped_profiles["baseline"] == []


def test_simulate_rejects_unknown_reference(versions):
    rule_sets = {key: version.rule_set for key, version in versions.items()}
    profiles = build_profiles({"age": [22, 23, 24]})
    with pytest.raises(ValueError):
        simulate(rule_sets, profiles, reference="does_not_exist")


# ---------------------------------------------------------------------------
# Missing rule / extra rule detection
# ---------------------------------------------------------------------------


def test_missing_rule_is_detected(versions, base_rules):
    baseline = versions["baseline"]
    rules_without_employment = base_rules[:-1]
    assert rules_without_employment[-1]["field"] == "previous_scholarship"

    variant = _remix(
        versions["variant_a"],
        rules=rules_without_employment,
        version_id="variant_a_missing_employment_rule",
    )
    result = verify_equivalence(baseline, variant)

    assert result.status is EquivalenceStatus.INVALID
    assert result.equivalent is False
    assert result.missing_in_b == ["currently_employed"]
    assert result.extra_in_b == []
    assert any("currently_employed" in text for text in result.missing_rules_in_b)
    assert result.a_not_b_solver == "not_run"
    assert result.b_not_a_solver == "not_run"
    assert result.counterexamples == []


def test_extra_rule_with_new_field_is_detected(versions, base_rules):
    baseline = versions["baseline"]
    extra_field = {
        "district_resident": {
            "name": "district_resident",
            "type": "boolean",
            "description": "True if the applicant resides in the required district",
        }
    }
    extra_rule = _atom("district_resident", "==", True)

    variant = _remix(
        baseline,
        rules=[*base_rules, extra_rule],
        extra_fields=extra_field,
        version_id="baseline_plus_extra_rule",
    )
    result = verify_equivalence(baseline, variant)

    assert result.status is EquivalenceStatus.INVALID
    assert result.equivalent is False
    assert result.extra_in_b == ["district_resident"]
    assert result.missing_in_b == []
    assert result.extra_rules_in_b == ["rule: district_resident == True"]
    assert result.missing_rules_in_b == []


def test_extra_constraint_on_existing_field_is_not_equivalent(versions, base_rules):
    baseline = versions["baseline"]
    variant = _remix(
        baseline,
        rules=[*base_rules, _atom("age", ">=", 21)],
        version_id="baseline_plus_min_age",
    )
    result = verify_equivalence(baseline, variant)

    assert result.status is EquivalenceStatus.NOT_EQUIVALENT
    assert result.missing_in_b == []
    assert result.extra_in_b == []
    assert result.missing_rules_in_b == []
    assert result.extra_rules_in_b == ["rule: age >= 21"]

    counterexample = _counterexample(result, "A_ONLY")
    witness = counterexample.witness
    assert 16 <= witness["age"] < 21
    assert evaluate_profile(baseline.rule_set, witness) is True
    assert evaluate_profile(variant.rule_set, witness) is False


def test_same_rule_set_is_equivalent(versions):
    baseline = versions["baseline"]
    result = verify_equivalence(baseline, baseline)
    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True
    assert result.counterexamples == []
    assert result.missing_rules_in_b == []
    assert result.extra_rules_in_b == []


# ---------------------------------------------------------------------------
# Negation, AND / OR composition, exceptions
# ---------------------------------------------------------------------------


def test_negation_equivalence(versions, base_rules):
    baseline = versions["baseline"]
    # NOT (age >= 24) is equivalent to age < 24 over integers.
    rules = [
        _not(_atom("age", ">=", 24)),
        *base_rules[1:],
    ]
    variant = _remix(baseline, rules=rules, version_id="negated_age_bound")
    result = verify_equivalence(baseline, variant)

    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True
    assert result.counterexamples == []


def test_boolean_negation_equivalence(versions, base_rules):
    baseline = versions["baseline"]
    # NOT (previous_scholarship == True) is equivalent to previous_scholarship == False.
    rules = [
        base_rules[0],
        base_rules[1],
        _not(_atom("previous_scholarship", "==", True)),
        base_rules[3],
    ]
    variant = _remix(baseline, rules=rules, version_id="negated_boolean")
    result = verify_equivalence(baseline, variant)

    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True


def test_and_composition_equivalent_to_top_level_rules(versions, base_rules):
    baseline = versions["baseline"]
    combined = _and(*base_rules)
    variant = _remix(baseline, rules=[combined], version_id="and_composed")
    result = verify_equivalence(baseline, variant)

    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True
    assert result.counterexamples == []
    # The text form differs (four AND-ed rules vs one AND condition).
    assert len(result.missing_rules_in_b) == 4
    assert len(result.extra_rules_in_b) == 1
    assert result.extra_rules_in_b[0].startswith("rule: (age < 24 AND ")


def test_de_morgan_or_and_not_composition_equivalence(versions, base_rules):
    baseline = versions["baseline"]
    prev_rule, emp_rule = base_rules[2], base_rules[3]

    or_version = _remix(
        baseline,
        rules=[
            _or(_atom("age", "<", 24), _atom("annual_parental_income", "<=", 500000)),
            prev_rule,
            emp_rule,
        ],
        version_id="or_of_bounds",
    )
    demorgan_version = _remix(
        baseline,
        rules=[
            _not(
                _and(
                    _atom("age", ">=", 24),
                    _atom("annual_parental_income", ">", 500000),
                )
            ),
            prev_rule,
            emp_rule,
        ],
        version_id="demorgan_rewrite",
    )

    result = verify_equivalence(or_version, demorgan_version)
    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True

    # Semantic check of OR: one true branch is enough.
    ok_by_income = {
        "age": 24,
        "annual_parental_income": 400000,
        "previous_scholarship": False,
        "currently_employed": False,
    }
    fails_both = {
        "age": 24,
        "annual_parental_income": 600000,
        "previous_scholarship": False,
        "currently_employed": False,
    }
    assert evaluate_profile(or_version.rule_set, ok_by_income) is True
    assert evaluate_profile(or_version.rule_set, fails_both) is False
    assert evaluate_profile(baseline.rule_set, ok_by_income) is False
    assert evaluate_profile(baseline.rule_set, fails_both) is False


def test_exception_matches_negated_rule(versions, base_rules):
    baseline = versions["baseline"]
    # Rules: age, income, employment; exception: previous_scholarship == True.
    rules_without_prev = [base_rules[0], base_rules[1], base_rules[3]]
    variant = _remix(
        baseline,
        rules=rules_without_prev,
        exceptions=[_atom("previous_scholarship", "==", True)],
        version_id="exception_form",
    )
    result = verify_equivalence(baseline, variant)

    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True
    assert result.missing_in_b == []
    assert result.extra_in_b == []

    # An exception that applies rejects an otherwise eligible applicant.
    profile = {
        "age": 22,
        "annual_parental_income": 400000,
        "previous_scholarship": True,
        "currently_employed": False,
    }
    assert evaluate_profile(variant.rule_set, profile) is False
    assert evaluate_profile(baseline.rule_set, profile) is False


# ---------------------------------------------------------------------------
# Schema and evaluator guard rails
# ---------------------------------------------------------------------------


def test_ruleset_rejects_undeclared_field(versions):
    payload = versions["baseline"].rule_set.model_dump(mode="json")
    payload["rules"].append(_atom("unknown_field", "==", True))
    with pytest.raises(ValidationError):
        RuleSet.model_validate(payload)


def test_ruleset_rejects_bad_value_type_for_field(versions):
    payload = versions["baseline"].rule_set.model_dump(mode="json")
    payload["rules"][0]["value"] = "twenty-four"
    with pytest.raises(ValidationError):
        RuleSet.model_validate(payload)


def test_ruleset_rejects_ordering_comparison_on_boolean(versions):
    payload = versions["baseline"].rule_set.model_dump(mode="json")
    payload["rules"][2]["op"] = "<"
    with pytest.raises(ValidationError):
        RuleSet.model_validate(payload)


def test_evaluate_profile_raises_on_missing_field(versions):
    baseline = versions["baseline"]
    profile = {
        "age": 22,
        "annual_parental_income": 400000,
        "previous_scholarship": False,
    }
    with pytest.raises(ProfileFieldError):
        evaluate_profile(baseline.rule_set, profile)


def test_format_condition_is_deterministic(versions):
    condition = RuleSet.model_validate(
        versions["baseline"].rule_set.model_dump(mode="json")
    ).rules[0]
    assert format_condition(condition) == "age < 24"
    composed = _or(_atom("age", "<", 24), _atom("annual_parental_income", "<=", 500000))
    parsed = RuleSet.model_validate(
        {
            **versions["baseline"].rule_set.model_dump(mode="json"),
            "rules": [composed],
        }
    ).rules[0]
    assert (
        format_condition(parsed)
        == "(age < 24 OR annual_parental_income <= 500000)"
    )


def test_field_type_enum_values():
    assert FieldType.INTEGER.value == "integer"
    assert FieldType.REAL.value == "real"
    assert FieldType.BOOLEAN.value == "boolean"
    assert FieldType.DATE.value == "date"


def test_real_field_counterexample_witness_is_json_safe_float():
    def real_version(version_id: str, op: str) -> PolicyVersion:
        return PolicyVersion(
            version_id=version_id,
            label=version_id,
            rule_set=RuleSet.model_validate(
                {
                    "fields": {
                        "annual_parental_income": {
                            "name": "annual_parental_income",
                            "type": "real",
                            "unit": "LKR",
                        }
                    },
                    "rules": [_atom("annual_parental_income", op, 500000.0)],
                }
            ),
        )

    result = verify_equivalence(
        real_version("income_le", "<="), real_version("income_lt", "<")
    )
    assert result.status is EquivalenceStatus.NOT_EQUIVALENT
    assert result.counterexamples
    witness = result.counterexamples[0].witness
    assert witness["annual_parental_income"] == 500000.0
    assert isinstance(witness["annual_parental_income"], float)
    json.dumps(witness)
