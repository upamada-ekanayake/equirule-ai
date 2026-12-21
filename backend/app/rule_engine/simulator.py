"""Deterministic outcome simulation for policy rule sets.

The simulator evaluates a RuleSet over applicant profiles in pure Python and
reports eligible counts plus the profiles whose outcome flips between a
reference version and any other version.

This module is fully deterministic: the same rule sets and profiles always
produce the same result. It does not use an LLM, a database, or the network.
"""

from __future__ import annotations

import itertools
from typing import Any, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field

from .schema import (
    ComparisonOp,
    Condition,
    FieldDefinition,
    FieldType,
    LogicalCondition,
    LogicalOp,
    RuleSet,
    coerce_value,
)


class ProfileFieldError(ValueError):
    """Raised when an applicant profile is missing a field or has a bad value."""


def evaluate_condition(
    condition: Condition,
    profile: Mapping[str, Any],
    fields: Mapping[str, FieldDefinition],
) -> bool:
    """Evaluate one condition against an applicant profile."""
    if isinstance(condition, LogicalCondition):
        if condition.op is LogicalOp.AND:
            return all(
                evaluate_condition(operand, profile, fields)
                for operand in condition.operands
            )
        if condition.op is LogicalOp.OR:
            return any(
                evaluate_condition(operand, profile, fields)
                for operand in condition.operands
            )
        if condition.op is LogicalOp.NOT:
            return not evaluate_condition(condition.operands[0], profile, fields)
        raise ValueError(f"Unsupported logical operator: {condition.op!r}")

    definition = fields.get(condition.field)
    if definition is None:
        raise ProfileFieldError(
            f"Condition references field '{condition.field}' that is not declared"
        )
    if condition.field not in profile:
        raise ProfileFieldError(
            f"Profile is missing value for field '{condition.field}'"
        )
    try:
        left = coerce_value(profile[condition.field], definition.type)
    except ValueError as exc:
        raise ProfileFieldError(
            f"Profile field '{condition.field}' has an invalid value: "
            f"{profile[condition.field]!r}"
        ) from exc
    right = coerce_value(condition.value, definition.type)

    op = condition.op
    if op is ComparisonOp.EQ:
        return left == right
    if op is ComparisonOp.NE:
        return left != right
    if definition.type is FieldType.BOOLEAN:
        raise ProfileFieldError(
            f"Boolean field '{condition.field}' supports only '==' and '!='"
        )
    if op is ComparisonOp.LT:
        return left < right
    if op is ComparisonOp.LE:
        return left <= right
    if op is ComparisonOp.GT:
        return left > right
    if op is ComparisonOp.GE:
        return left >= right
    raise ValueError(f"Unsupported comparison operator: {op!r}")


def evaluate_profile(rule_set: RuleSet, profile: Mapping[str, Any]) -> bool:
    """Return True if the applicant is eligible under ``rule_set``.

    Eligibility means all top-level rules hold and no exception applies.
    """
    eligible = all(
        evaluate_condition(rule, profile, rule_set.fields) for rule in rule_set.rules
    )
    if eligible and rule_set.exceptions:
        eligible = not any(
            evaluate_condition(exception, profile, rule_set.fields)
            for exception in rule_set.exceptions
        )
    return eligible


def build_profiles(grid: Mapping[str, Sequence[Any]]) -> list[dict[str, Any]]:
    """Expand a simulation grid into profiles in deterministic order.

    Keys keep their insertion order; the cartesian product is taken in that
    order, so the first key varies slowest (``itertools.product``).
    """
    names = list(grid.keys())
    if not names:
        return []
    for name in names:
        values = grid[name]
        if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
            raise ValueError(f"Grid values for '{name}' must be a sequence")
        if len(values) == 0:
            raise ValueError(f"Grid values for '{name}' must not be empty")
    return [
        dict(zip(names, combination))
        for combination in itertools.product(*(grid[name] for name in names))
    ]


class FlipProfile(BaseModel):
    """A profile whose outcome differs between the reference and a version."""

    model_config = ConfigDict(extra="forbid")

    profile: dict[str, Any]
    reference_eligible: bool
    version_eligible: bool


class SimulationResult(BaseModel):
    """Deterministic simulation summary across several policy versions."""

    model_config = ConfigDict(extra="forbid")

    total_profiles: int
    reference_version: str
    version_order: list[str] = Field(default_factory=list)
    eligible_counts: dict[str, int] = Field(default_factory=dict)
    flipped_counts: dict[str, int] = Field(default_factory=dict)
    flipped_profiles: dict[str, list[FlipProfile]] = Field(default_factory=dict)
    any_flip_profile_count: int = 0


def simulate(
    versions: Mapping[str, RuleSet],
    profiles: Sequence[Mapping[str, Any]],
    reference: str,
) -> SimulationResult:
    """Evaluate every version over every profile and compare with ``reference``.

    Args:
        versions: Mapping of version id to RuleSet.
        profiles: Applicant profiles to evaluate.
        reference: Version id used as the baseline for flip detection.

    Returns:
        A deterministic SimulationResult.
    """
    if not versions:
        raise ValueError("At least one policy version is required")
    if reference not in versions:
        raise ValueError(f"Reference version '{reference}' is not in versions")

    profile_list = [dict(profile) for profile in profiles]
    outcomes: dict[str, list[bool]] = {name: [] for name in versions}
    for profile in profile_list:
        for name, rule_set in versions.items():
            outcomes[name].append(evaluate_profile(rule_set, profile))

    reference_outcomes = outcomes[reference]
    eligible_counts = {name: sum(values) for name, values in outcomes.items()}

    flipped_counts: dict[str, int] = {}
    flipped_profiles: dict[str, list[FlipProfile]] = {}
    any_flip = [False] * len(profile_list)
    for name in versions:
        if name == reference:
            flipped_counts[name] = 0
            flipped_profiles[name] = []
            continue
        flips: list[FlipProfile] = []
        for index, (profile, ref_value, value) in enumerate(
            zip(profile_list, reference_outcomes, outcomes[name])
        ):
            if value != ref_value:
                any_flip[index] = True
                flips.append(
                    FlipProfile(
                        profile=dict(profile),
                        reference_eligible=ref_value,
                        version_eligible=value,
                    )
                )
        flipped_counts[name] = len(flips)
        flipped_profiles[name] = flips

    return SimulationResult(
        total_profiles=len(profile_list),
        reference_version=reference,
        version_order=list(versions.keys()),
        eligible_counts=eligible_counts,
        flipped_counts=flipped_counts,
        flipped_profiles=flipped_profiles,
        any_flip_profile_count=sum(any_flip),
    )
