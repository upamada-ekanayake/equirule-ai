#!/usr/bin/env python3
"""Run the EquiRule AI Mahapola Scholarship Z3 proof of concept.

Steps:
1. Load data/mahapola_poc.json (baseline + synthetic Variant A, Variant B, Control).
2. Verify exact equivalence with Z3 for Baseline vs each variant.
3. Simulate all versions over the 36 synthetic applicant profiles.
4. Print a clean summary and save data/mahapola_poc_results.json.

Usage (from the project root):
    python scripts/run_mahapola_poc.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rule_engine.schema import PolicyVersion  # noqa: E402
from app.rule_engine.simulator import (  # noqa: E402
    SimulationResult,
    build_profiles,
    simulate,
)
from app.rule_engine.verifier import (  # noqa: E402
    VerificationResult,
    verify_equivalence,
)

DATA_PATH = PROJECT_ROOT / "data" / "mahapola_poc.json"
RESULTS_PATH = PROJECT_ROOT / "data" / "mahapola_poc_results.json"

# (key, result key, display label) in report order.
COMPARISONS = [
    ("variant_a", "baseline_vs_variant_a", "Baseline vs Variant A (age <= 24)"),
    ("variant_b", "baseline_vs_variant_b", "Baseline vs Variant B (income < 500000)"),
    ("control", "baseline_vs_control", "Baseline vs Control (age <= 23)"),
]


def _format_witness(witness: dict[str, Any]) -> str:
    return ", ".join(f"{name}={value}" for name, value in witness.items())


def _print_verification(
    comparisons: list[tuple[str, VerificationResult]],
) -> None:
    print("[1] Formal equivalence verification (Z3 SMT solver)")
    print("-" * 92)
    print(f"{'Comparison':<42}{'Status':<17}{'A & !B':<9}{'B & !A':<9}{'Fields match'}")
    for label, result in comparisons:
        fields_match = "yes" if not (result.missing_in_b or result.extra_in_b) else "no"
        print(
            f"{label:<42}{result.status.value:<17}"
            f"{result.a_not_b_solver:<9}{result.b_not_a_solver:<9}{fields_match}"
        )
    print()

    for label, result in comparisons:
        print(f">> {label}")
        if result.missing_in_b:
            print(f"   Missing fields in B: {', '.join(result.missing_in_b)}")
        if result.extra_in_b:
            print(f"   Extra fields in B: {', '.join(result.extra_in_b)}")
        if result.equivalent:
            print("   EQUIVALENT: (A and not B) is UNSAT and (B and not A) is UNSAT.")
        for counterexample in result.counterexamples:
            winner = "A" if counterexample.direction == "A_ONLY" else "B"
            print(f"   Counterexample ({counterexample.direction}, only {winner} holds):")
            print(f"     {counterexample.explanation}")
        print()


def _print_simulation(simulation: SimulationResult) -> None:
    print(f"[2] Deterministic simulation over {simulation.total_profiles} synthetic profiles")
    print("-" * 92)
    print(f"{'Version':<42}{'Eligible':<12}{'Flipped vs baseline':<22}{'Change'}")
    for version_id in simulation.version_order:
        eligible = simulation.eligible_counts[version_id]
        flipped = simulation.flipped_counts[version_id]
        if version_id == simulation.reference_version:
            change = "reference"
        elif flipped == 0:
            change = "none"
        else:
            change = "MORE eligible" if eligible > simulation.eligible_counts[simulation.reference_version] else "FEWER eligible"
        print(f"{version_id:<42}{eligible}/36{'':<7}{flipped:<22}{change}")
    print()
    print(f"Profiles whose outcome differs from baseline in any version: "
          f"{simulation.any_flip_profile_count}")
    print()

    for version_id in simulation.version_order:
        flips = simulation.flipped_profiles[version_id]
        if version_id == simulation.reference_version:
            continue
        print(f">> Flipped profiles: baseline vs {version_id} ({len(flips)})")
        if not flips:
            print("   None.")
        for flip in flips:
            outcome = (
                "baseline rejected -> version eligible"
                if flip.version_eligible
                else "baseline eligible -> version rejected"
            )
            print(f"   [{outcome}] {_format_witness(flip.profile)}")
        print()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    versions: dict[str, PolicyVersion] = {
        key: PolicyVersion.model_validate(payload)
        for key, payload in data["versions"].items()
    }
    baseline = versions["baseline"]

    print("EquiRule AI - Sri Lanka Law College Mahapola Scholarship 2026 - Z3 PoC")
    print("=" * 92)
    print("NOTE: Variant A (age <= 24) and Variant B (income < 500000) are SYNTHETIC")
    print("      modifications for demonstration. They are NOT errors found in the")
    print("      original SLLC document. All 36 profiles are synthetic.")
    print("      Output is not legal advice.")
    print()

    comparisons: list[tuple[str, VerificationResult]] = []
    verification_payload: dict[str, Any] = {}
    for version_key, result_key, label in COMPARISONS:
        result = verify_equivalence(baseline, versions[version_key])
        comparisons.append((label, result))
        verification_payload[result_key] = result.model_dump(mode="json")

    _print_verification(comparisons)

    grid = data["simulation_grid"]
    profiles = build_profiles(grid)
    rule_sets = {key: version.rule_set for key, version in versions.items()}
    simulation = simulate(rule_sets, profiles, reference="baseline")
    _print_simulation(simulation)

    payload = {
        "experiment_id": data.get("experiment_id"),
        "title": data.get("title"),
        "policy": data.get("policy", {}),
        "synthetic_notice": data.get("metadata", {}).get("synthetic_notice"),
        "simulation_notice": data.get("metadata", {}).get("simulation_notice"),
        "legal_disclaimer": data.get("metadata", {}).get("legal_disclaimer"),
        "verification": verification_payload,
        "simulation": simulation.model_dump(mode="json"),
    }
    RESULTS_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Results saved to: {RESULTS_PATH.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
