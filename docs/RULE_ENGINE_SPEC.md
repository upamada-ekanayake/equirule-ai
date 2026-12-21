# EquiRule AI - Rule Engine Specification

**Version:** 1.0 (Phase 6)
**Implementation:** `backend/app/rule_engine/schema.py`, `verifier.py`, `simulator.py`

## 1. Purpose

The Rule Engine defines a small intermediate representation (Rule IR) for
policy eligibility rules. It gives:

1. A deterministic, type-checked JSON schema.
2. Exact translation into Z3 SMT constraints.
3. Formal equivalence checking between two policy versions.
4. Concrete counterexample witnesses.
5. Deterministic outcome simulation over applicant profiles.

The Rule Engine does not use an LLM, the network, or randomness.

## 2. Enumerations

### FieldType
`integer`, `real`, `boolean`, `date` (ISO 8601 `YYYY-MM-DD`).

### ComparisonOp
`<`, `<=`, `>`, `>=`, `==`, `!=`.

### LogicalOp
`AND`, `OR`, `NOT`.

## 3. JSON Rule IR

### 3.1 AtomicCondition

```json
{
  "kind": "atomic",
  "field": "age",
  "op": "<",
  "value": 24,
  "description": "Applicant must be under 24 years of age"
}
```

- `field`: must exist in the owning `RuleSet.fields`.
- `value`: JSON int, float, bool, or ISO date string, matching the field type.
- Boolean fields support only `==` and `!=`.
- `description` is optional documentation and does not affect logic.

### 3.2 LogicalCondition

```json
{
  "kind": "logical",
  "op": "AND",
  "operands": [
    {"kind": "atomic", "field": "age", "op": "<", "value": 24},
    {"kind": "atomic", "field": "annual_parental_income", "op": "<=", "value": 500000}
  ]
}
```

- `AND`: all operands must hold. `OR`: at least one operand must hold.
- `NOT`: exactly one operand; holds when the operand does not hold.
- Logical conditions nest freely. `kind` is the discriminator.

### 3.3 FieldDefinition and FieldDomain

```json
{
  "age": {
    "name": "age",
    "type": "integer",
    "unit": "years",
    "description": "Applicant age in completed years at the application deadline",
    "domain": {"min": 0, "max": 120}
  }
}
```

- `fields` is a map from field name to definition. The key must equal `name`.
- `domain` is optional and allowed only for `integer` and `real` fields.
- The domain describes the shared applicant universe. It is applied to both
  sides of an equivalence check. If both sides declare a domain, the verifier
  uses their intersection.

### 3.4 RuleSet

```json
{
  "fields": { "...": "FieldDefinition objects" },
  "rules": ["Condition objects, combined with AND"],
  "exceptions": ["Condition objects, combined with OR, then negated"]
}
```

Semantics:

```text
eligible(profile)  <=>  AND(rules)  AND  NOT( OR(exceptions) )
```

- Empty `rules` with no exceptions means always eligible (`True`).
- An applicable exception always rejects the applicant.

### 3.5 PolicyVersion

```json
{
  "version_id": "variant_a",
  "label": "Variant A (synthetic: age <= 24)",
  "description": "...",
  "source_document": "...",
  "is_synthetic": true,
  "rule_set": {"...": "RuleSet"},
  "metadata": {"expected_verdict": "NOT_EQUIVALENT"}
}
```

- `is_synthetic: true` is required for any version not taken from a source
  document.
- `metadata` holds free-form labels (role, modification, expected verdict).

## 4. Dates and deadlines

- Rule values and profile values use ISO 8601 date strings (`YYYY-MM-DD`).
- Dates compare chronologically: `date <= 2026-12-31` is a deadline check.
- In Z3, each date field is an `Int` holding the date's proleptic Gregorian
  ordinal (`date.toordinal()`), and rule values are translated the same way.
- Dates do not support domains. A deadline window is expressed with `>=` and
  `<=` conditions.

## 5. Supported constructs summary

| Construct | IR form |
| --- | --- |
| Numeric comparison | `AtomicCondition` with `integer`/`real` field |
| Inclusive bound | `<=` or `>=` |
| Exclusive bound | `<` or `>` |
| Date / deadline | `AtomicCondition` on a `date` field with ISO string |
| Boolean test | `AtomicCondition` with `bool` field, `==` / `!=` |
| Negation | `LogicalCondition` with `op: "NOT"`, one operand |
| AND composition | Top-level `rules` list, or `LogicalCondition` `AND` |
| OR composition | `LogicalCondition` `OR` |
| Exceptions | `RuleSet.exceptions` (OR, then negated) |
| Missing rule | Field referenced by one side only, or rule text present in one side only |
| Extra rule | Opposite of missing rule |

## 6. Z3 translation rules

All fields in the shared field universe use one Z3 constant per field name.

| IR type | Z3 sort | Notes |
| --- | --- | --- |
| `integer` | `Int` | `IntVal(value)` |
| `real` | `Real` | `RealVal(value)` |
| `boolean` | `Bool` | `BoolVal(value)` |
| `date` | `Int` | `IntVal(date.toordinal())` |

| IR construct | Z3 translation |
| --- | --- |
| `field op value`, `op` in `< <= > >=` | `var op const` |
| `field == value` | `var == const` |
| `field != value` | `var != const` |
| `AND(ops)` | `And(translate(ops))` |
| `OR(ops)` | `Or(translate(ops))` |
| `NOT(op)` | `Not(translate(op))` |
| `RuleSet` (rules R, exceptions E) | `And(translate(R)) and Not(Or(translate(E)))` |
| empty rules | `BoolVal(True)` |
| domain min/max | `var >= min` / `var <= max` (or `>` / `<` if exclusive) |

Domain constraints are added to both solvers identically.

### 6.1 Integer vs real semantics

- `age < 24` over `Int` is equivalent to `age <= 23`.
- Over `Real`, they are not equivalent (for example `age = 23.5`).
- The Control test in the Mahapola PoC relies on the integer domain.

## 7. Equivalence definition and algorithm

Two versions A and B are equivalent iff:

```text
(A and not B) is UNSAT   AND   (B and not A) is UNSAT
```

Equivalently, the symmetric difference `(A != B)` is UNSAT.

Algorithm in `verify_equivalence(version_a, version_b)`:

1. Compute referenced fields of A and B.
   - `missing_in_b = fields(A) - fields(B)`
   - `extra_in_b = fields(B) - fields(A)`
   - Type conflicts: same field, different `FieldType`.
   - If any of the above -> status `INVALID`, solver not run.
2. Compare textual rules and exceptions (with multiplicity) into
   `missing_rules_in_b` and `extra_rules_in_b`. This is informational; a
   textual difference can still be logically equivalent.
3. Merge field definitions and intersect declared domains.
4. Translate A, B, and domain constraints to Z3.
5. Solve `A and not B` and `B and not A` separately.
6. Both `unsat` -> `EQUIVALENT`. Any `sat` -> `NOT_EQUIVALENT`. Any `unknown`
   -> `UNKNOWN`.
7. For each `sat` direction, extract a witness and re-validate it with the
   deterministic evaluator. A failed re-check raises `RuntimeError`.

## 8. Counterexample contract

A counterexample is a `Counterexample` object:

```json
{
  "direction": "B_ONLY",
  "witness": {
    "age": 24,
    "annual_parental_income": 500000,
    "previous_scholarship": false,
    "currently_employed": false
  },
  "explanation": "Profile (age=24, ...) is eligible under 'Variant A ...' but not under 'Baseline ...'."
}
```

Guarantees:

- `direction == "A_ONLY"`: witness is eligible under A and not under B.
- `direction == "B_ONLY"`: witness is eligible under B and not under A.
- `witness` contains every field in the shared universe, with concrete JSON
  values: int for integer fields, float for real fields, bool for boolean
  fields, ISO date string for date fields.
- The witness satisfies the shared domain constraints.
- The witness is re-validated with `evaluate_profile` before return.
- Free fields (not constrained by either formula) start with an arbitrary Z3
  model completion value inside the domain.
- Readable witness preference: after Z3 returns a model, the verifier tries
  readable candidates for each field in order: constants that appear in the
  compared rules (sorted), then the declared domain bounds, and `false` then
  `true` for booleans. A candidate replaces the current value only when the
  full witness still separates A and B under the deterministic evaluator.
  Soundness is unchanged. Example: Baseline vs Variant A returns
  `age=24, annual_parental_income=500000, previous_scholarship=false,
  currently_employed=false` because `500000` is the income boundary in the
  rules.

Witness values are a sample, not the only witness. For example, Baseline vs
Variant A is separated by every profile with `age = 24` whose other conditions
hold.

## 9. Simulation contract

`simulate(versions, profiles, reference)` returns `SimulationResult`:

- `total_profiles`: number of profiles evaluated.
- `reference_version`: baseline used for flip detection.
- `eligible_counts[version]`: number of eligible profiles per version.
- `flipped_counts[version]`: profiles where the version outcome differs from
  the reference (0 for the reference itself).
- `flipped_profiles[version]`: list of `{profile, reference_eligible,
  version_eligible}` in deterministic profile order.
- `any_flip_profile_count`: profiles that flip in at least one version.

`build_profiles(grid)` expands a grid in insertion-key order with
`itertools.product` (first key varies slowest).

Missing profile fields and bad value types raise `ProfileFieldError`.

## 10. Mahapola Scholarship 2026 PoC (Phase 6)

Baseline (transcribed conditions):

- `age < 24` (integer years, demo domain 16-60)
- `annual_parental_income <= 500000` (LKR, demo domain 0-10,000,000)
- `previous_scholarship == false`
- `currently_employed == false`

Variants in `data/mahapola_poc.json`:

| Version | Change | Synthetic? | Expected Z3 result |
| --- | --- | --- | --- |
| Variant A | `age <= 24` | Yes | `NOT_EQUIVALENT`, witness `age = 24` |
| Variant B | `annual_parental_income < 500000` | Yes | `NOT_EQUIVALENT`, witness `income = 500000` (`age = 16`, the domain minimum) |
| Control | `age <= 23` | Yes | `EQUIVALENT` (UNSAT) on integer age |

Variant A and Variant B are **synthetic modifications for demonstration**.
They are **not** errors found in the original SLLC document.

Simulation grid: `age {22, 23, 24}` x `annual_parental_income {450000, 500000,
550000}` x `previous_scholarship {false, true}` x `currently_employed {false,
true}` = 36 synthetic profiles.

| Version | Eligible (simulated) | Flipped vs baseline |
| --- | --- | --- |
| Baseline | 4 | 0 (reference) |
| Variant A | 6 | 2 (`age = 24`, income 450000 or 500000, both booleans false) |
| Variant B | 2 | 2 (income = 500000, age 22 or 23, both booleans false) |
| Control | 4 | 0 |

These counts are deterministic outputs over synthetic profiles. They are not
measured real-world impact and are not legal advice.

## 11. Limits and assumptions

- Only the IR subset above is verified. Free-text ambiguity, legal
  interpretation, and unstated conditions are out of scope.
- Field names must match exactly across compared versions.
- Dates are calendar dates without time zones. Deadlines with times are out of
  scope for MVP.
- Arithmetic between fields (for example income per household member) is not
  supported in MVP.
- Domains define the applicant universe. If a rule only differs outside the
  declared domain, the check reports `EQUIVALENT` within that domain.
- The human reviewer remains the final authority on every finding.
