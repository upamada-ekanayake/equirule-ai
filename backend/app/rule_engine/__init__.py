"""Deterministic Rule IR, Z3 verification, and outcome simulation.

Public surface:
- schema: Rule IR Pydantic models and helpers.
- verifier: formal equivalence checking with Z3 and counterexample extraction.
- simulator: deterministic evaluation of rule sets over applicant profiles.
"""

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
    format_condition,
)
from .simulator import (
    FlipProfile,
    ProfileFieldError,
    SimulationResult,
    build_profiles,
    evaluate_profile,
    simulate,
)
from .verifier import (
    Counterexample,
    EquivalenceStatus,
    VerificationResult,
    verify_equivalence,
)

__all__ = [
    "AtomicCondition",
    "ComparisonOp",
    "Condition",
    "Counterexample",
    "EquivalenceStatus",
    "FieldDefinition",
    "FieldDomain",
    "FieldType",
    "FlipProfile",
    "LogicalCondition",
    "LogicalOp",
    "PolicyVersion",
    "ProfileFieldError",
    "RuleSet",
    "SimulationResult",
    "VerificationResult",
    "build_profiles",
    "evaluate_profile",
    "format_condition",
    "simulate",
    "verify_equivalence",
]
