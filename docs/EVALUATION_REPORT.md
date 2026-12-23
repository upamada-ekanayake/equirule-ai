# EquiRule AI — Evaluation Report

**Project:** EquiRule AI — Same Rules. Every Language. Equal Outcomes.
**Event:** ForgeHacks December 2026 — AI for Social Good track.
**Repo HEAD at time of writing:** `52e10a8`.
**Evidence files:** `data/mahapola_poc_results.json`,
`data/live_gemini_eval.json`.

> Decision-support tool only. **Not legal advice.** Every finding requires
> human review. All variants and applicant profiles described here are
> **synthetic** unless explicitly stated.

---

## 1. Summary

| Evaluation | What it tests | Verified outcome |
| --- | --- | --- |
| Mahapola Scholarship 2026 PoC | Z3 equivalence with hand-built synthetic variants over a 36-profile grid | Variant A `NOT_EQUIVALENT` (witness `age=24`), Variant B `NOT_EQUIVALENT` (witness `age=16, income=500000`), Control `EQUIVALENT` (UNSAT); simulated eligible counts 4 / 6 / 2 / 4 |
| Live Gemini, unconstrained baseline | Extract EN/SI/TA with no shared schema, then compare in Z3 | All three comparisons `INVALID`; only 1/4 to 2/4 field ids shared across languages; solver not run |
| Live Gemini, schema-guided | Extract EN first, pass English field ids to SI/TA as `canonical_fields`, then compare in Z3 | All four field ids shared; EN↔SI `NOT_EQUIVALENT` (witness `age=24`), EN↔TA `NOT_EQUIVALENT` (witness `age=24`), SI↔TA `EQUIVALENT` |
| Backend tests | pytest (`backend/tests/`) | `126 passed` (60 original + 66 QA edge-case tests) |
| Frontend checks | Next.js production build and lint | `npm run build` exit 0; `npm run lint` exit 0 |

Model and tool versions recorded in `data/live_gemini_eval.json`:
`gemini-3.5-flash-lite`, `z3_version: 5.5.0`, `bge_m3_available: false`,
backend `http://127.0.0.1:8000`.

---

## 2. Methodology

### 2.1 Rule IR and Z3 verification

Policy clauses are encoded in a small typed Rule IR (`docs/RULE_ENGINE_SPEC.md`):
fields (`integer`, `real`, `boolean`, `date`), atomic comparisons
(`<`, `<=`, `>`, `>=`, `==`, `!=`), logical `AND`/`OR`/`NOT`, and a list of
exceptions that are OR-ed and then negated. Semantics:

```text
eligible(profile)  <=>  AND(rules)  AND  NOT( OR(exceptions) )
```

Two versions A and B are equivalent iff:

```text
(A and not B) is UNSAT   AND   (B and not A) is UNSAT
```

`verify_equivalence` works in this order:

1. **Field universe check.** Referenced fields of A and B must match. Missing
   or extra fields, or a type conflict on the same field, produce `INVALID`
   and the solver is **not** run.
2. **Textual rule diff.** Rules and exceptions present only in A or only in B
   are listed for review. This is informational; a textual difference can
   still be logically equivalent.
3. **Shared domains.** Declared field domains (for example integer age 16–60)
   are intersected and applied to both sides identically.
4. **Translation to Z3.** One Z3 constant per field name; dates become
   proleptic Gregorian ordinals (`Int`).
5. **Two solver calls.** `A and not B` and `B and not A` are solved separately.
   Both `unsat` → `EQUIVALENT`; any `sat` → `NOT_EQUIVALENT`; any `unknown` →
   `UNKNOWN`.
6. **Witness re-validation.** Each SAT model is converted to a JSON profile
   and re-checked with the deterministic evaluator before it is returned. A
   failed re-check raises an error and the witness is never shown.

The rule engine (`backend/app/rule_engine/`) uses no LLM, no network and no
randomness.

### 2.2 Mahapola Scholarship 2026 PoC

- **Policy:** Sri Lanka Law College Mahapola Scholarship 2026 application
  notice, with the four listed conditions transcribed into Rule IR as the
  baseline: `age < 24`, `annual_parental_income <= 500000`,
  `previous_scholarship == false`, `currently_employed == false`.
- **Synthetic variants:** Variant A replaces `age < 24` with `age <= 24`;
  Variant B replaces `annual_parental_income <= 500000` with `< 500000`;
  Control rewrites `age < 24` as `age <= 23`, which is equivalent over integer
  age but not over real age. All three are synthetic and labeled as such in
  `data/mahapola_poc.json` and in the result JSON.
- **Simulation grid:** 36 synthetic profiles:
  `age` {22, 23, 24} x `annual_parental_income` {450000, 500000, 550000} x
  `previous_scholarship` {false, true} x `currently_employed` {false, true}.
  Counts and flipped profiles are deterministic outputs of the simulator over
  synthetic profiles. They are **simulated**, not measured real-world impact.
- **Script:** `scripts/run_mahapola_poc.py` writes
  `data/mahapola_poc_results.json`.

### 2.3 Live Gemini EN/SI/TA dual-pass evaluation

- **Script:** `scripts/test_live_gemini_multilingual.py`, against the running
  backend at `http://127.0.0.1:8000`. Output: `data/live_gemini_eval.json`
  (`generated_at: 2026-12-21T12:44:21.730196Z`).
- **Inputs:** three short policy snippets in English, Sinhala and Tamil that
  describe the same four Mahapola conditions. The English snippet says "below
  24 years of age" (`age < 24`). The Sinhala wording "අවුරුදු 24 හෝ ඊට අඩු"
  and the Tamil wording "24 வயது அல்லது அதற்குக் குறைவாக" mean "24 or younger"
  (`age <= 24`). These two wordings are **deliberate synthetic boundary
  changes**, not errors in any official document; the JSON metadata labels
  them as synthetic test inputs.
- **Pass 1 — `unconstrained_baseline`:** each language is extracted with no
  shared schema. This records the honest cross-lingual field-name drift.
- **Pass 2 — `schema_guided`:** English is extracted first with no canonical
  fields. Its declared field ids and types are then sent as `canonical_fields`
  to the Sinhala and Tamil `/api/extract` requests. Gemini still decides which
  clause maps to which field; the prompt only asks it to reuse existing ids
  when the concept is the same. Each `PolicyVersion` metadata records
  `schema_guided`, the model, the language, and `human_review_required: true`.
- **Grounding:** extracted rules, evidence, latencies and Z3 results are saved
  directly from live backend responses. Gemini output was not edited or
  patched.
- **Latency measurement:** `latency_ms` is measured on the client around one
  HTTP request and rounded to 0.1 ms. Each language was extracted once per
  pass and each comparison was verified once per pass. These are single-run
  observations on one local machine, not a benchmark.

---

## 3. Results — Mahapola Scholarship 2026 PoC

Source: `data/mahapola_poc_results.json`
(`experiment_id: sllc-mahapola-2026-poc`).

### 3.1 Z3 equivalence

| Comparison | Status | `A and not B` | `B and not A` | Counterexample witness |
| --- | --- | --- | --- | --- |
| Baseline vs Variant A (synthetic `age <= 24`) | `NOT_EQUIVALENT` | `unsat` | `sat` | `age=24, annual_parental_income=500000, previous_scholarship=false, currently_employed=false` — `B_ONLY` (eligible under Variant A only) |
| Baseline vs Variant B (synthetic `annual_parental_income < 500000`) | `NOT_EQUIVALENT` | `sat` | `unsat` | `age=16, annual_parental_income=500000, previous_scholarship=false, currently_employed=false` — `A_ONLY` (eligible under Baseline only) |
| Baseline vs Control (synthetic `age <= 23`) | `EQUIVALENT` | `unsat` | `unsat` | none |

Rule-diff annotations saved with the result:

- Baseline vs Variant A: missing in B `rule: age < 24`; extra in B
  `rule: age <= 24`.
- Baseline vs Variant B: missing in B
  `rule: annual_parental_income <= 500000`; extra in B
  `rule: annual_parental_income < 500000`.
- Baseline vs Control: missing in B `rule: age < 24`; extra in B
  `rule: age <= 23`. The textual diff exists, but Z3 proves both directions
  UNSAT over the declared integer age domain.

The witness values are one readable sample per SAT direction; every profile
that satisfies the same separating conditions is also a witness. Witnesses
were re-validated with the deterministic evaluator
(`Counterexamples were re-validated with the deterministic evaluator.`).

### 3.2 36-profile simulation (simulated)

| Version | Eligible (of 36) | Flipped vs baseline |
| --- | --- | --- |
| Baseline | 4 | 0 (reference) |
| Variant A | 6 | 2 |
| Variant B | 2 | 2 |
| Control | 4 | 0 |

`any_flip_profile_count`: 4.

Flipped profiles recorded in the result JSON:

| Version | Profile | Reference (Baseline) eligible | Version eligible |
| --- | --- | --- | --- |
| Variant A | `age=24, annual_parental_income=450000, previous_scholarship=false, currently_employed=false` | false | true |
| Variant A | `age=24, annual_parental_income=500000, previous_scholarship=false, currently_employed=false` | false | true |
| Variant B | `age=22, annual_parental_income=500000, previous_scholarship=false, currently_employed=false` | true | false |
| Variant B | `age=23, annual_parental_income=500000, previous_scholarship=false, currently_employed=false` | true | false |

The Control version has zero flipped profiles, matching its `EQUIVALENT`
verdict.

---

## 4. Results — Live Gemini Before vs After Schema-Guided Extraction

Source: `data/live_gemini_eval.json`
(`experiment_id: live-gemini-multilingual-eval`).

### 4.1 Unconstrained baseline

Gemini extracted every condition correctly in each language, but it named the
non-age fields differently in each language. This is the **schema-drift
finding**: the rule sets cannot be compared until the field universe matches.

| Language | Extracted field ids | Extraction latency (ms) |
| --- | --- | --- |
| EN | `age`, `annual_parental_income`, `previously_received_mahapola_scholarship`, `employed` | 5156.4 |
| SI | `age`, `parents_annual_income`, `previous_mahapola_scholarship`, `employed_during_scholarship` | 3508.3 |
| TA | `age`, `parent_annual_income`, `previous_mahapola_scholarship`, `employment_status` | 4724.6 |

Shared field ids per comparison: EN↔SI 1/4 (`age`), EN↔TA 1/4 (`age`),
SI↔TA 2/4 (`age`, previous-scholarship field with the same name).

| Comparison | Z3 status | `A and not B` | `B and not A` | Verification latency (ms) | Missing in B | Extra in B |
| --- | --- | --- | --- | --- | --- | --- |
| EN vs SI | `INVALID` | `not_run` | `not_run` | 1.7 | `annual_parental_income`, `employed`, `previously_received_mahapola_scholarship` | `employed_during_scholarship`, `parents_annual_income`, `previous_mahapola_scholarship` |
| EN vs TA | `INVALID` | `not_run` | `not_run` | 1.3 | `annual_parental_income`, `employed`, `previously_received_mahapola_scholarship` | `employment_status`, `parent_annual_income`, `previous_mahapola_scholarship` |
| SI vs TA | `INVALID` | `not_run` | `not_run` | 1.2 | `employed_during_scholarship`, `parents_annual_income` | `employment_status`, `parent_annual_income` |

The backend note for the failed field-universe check is recorded verbatim:
`The field universe differs, so the solver was not run.`

### 4.2 Schema-guided pass

The English extraction (no canonical fields) declared four field ids:
`age` (integer), `annual_parental_income` (real), and
`previously_received_mahapola_scholarship` / `is_employed` (boolean). Those
ids and types were offered to Sinhala and Tamil as `canonical_fields`. Both
non-English extractions reused all four ids, so all three rule sets share the
same 4/4 field universe.

| Language | Extracted field ids | Extraction latency (ms) |
| --- | --- | --- |
| EN | `age`, `annual_parental_income`, `previously_received_mahapola_scholarship`, `is_employed` | 4967.8 |
| SI | `age`, `annual_parental_income`, `previously_received_mahapola_scholarship`, `is_employed` | 5557.0 |
| TA | `age`, `annual_parental_income`, `previously_received_mahapola_scholarship`, `is_employed` | 5687.6 |

| Comparison | Z3 status | `A and not B` | `B and not A` | Verification latency (ms) | Counterexample witness |
| --- | --- | --- | --- | --- | --- |
| EN vs SI | `NOT_EQUIVALENT` | `unsat` | `sat` | 6.9 | `age=24, annual_parental_income=500000.0, previously_received_mahapola_scholarship=false, is_employed=false` (`B_ONLY`, eligible under SI only) |
| EN vs TA | `NOT_EQUIVALENT` | `unsat` | `sat` | 5.3 | `age=24, annual_parental_income=500000.0, previously_received_mahapola_scholarship=false, is_employed=false` (`B_ONLY`, eligible under TA only) |
| SI vs TA | `EQUIVALENT` | `unsat` | `unsat` | 3.3 | none |

**Reading the result:** all three versions carry the same four conditions. The
only logical difference is the age bound: EN extracted `age < 24`; SI and TA
extracted `age <= 24`. Z3 therefore finds the witness `age=24` separating EN
from SI and EN from TA (eligible under SI/TA, not under EN), and proves SI and
TA equivalent because both use `age <= 24`. The witness also shows
`annual_parental_income=500000.0`, the income boundary present in all three
rule sets.

### 4.3 Before vs after summary

| Measure | Unconstrained baseline | Schema-guided |
| --- | --- | --- |
| Shared field ids | 1/4 (EN↔SI), 1/4 (EN↔TA), 2/4 (SI↔TA) | 4/4 for all pairs |
| Comparisons reaching Z3 | 0 of 3 | 3 of 3 |
| Z3 verdicts | `INVALID`, `INVALID`, `INVALID` | EN↔SI `NOT_EQUIVALENT`, EN↔TA `NOT_EQUIVALENT`, SI↔TA `EQUIVALENT` |
| EN / SI / TA extraction latency (ms) | 5156.4 / 3508.3 / 4724.6 | 4967.8 / 5557.0 / 5687.6 |

Schema guidance changed no rule logic; it only gave the three extractions one
shared field vocabulary. The synthetic boundary change (`age <= 24` in SI and
TA) was then detected by Z3 as two `NOT_EQUIVALENT` verdicts with a concrete
witness, while the two matching versions (SI and TA) were proved equivalent.

---

## 5. Z3 5.5 `Fraction` Bug — Discovery and Fix

- **Symptom:** converting a non-integer Z3 `Real` model value into Python
  crashed. `_z3_to_python` in `backend/app/rule_engine/verifier.py` unpacked
  `value.as_fraction()` as a 2-tuple:
  `numerator, denominator = value.as_fraction()`.
- **Cause:** in `z3-solver` 5.5.0.0, `as_fraction()` can return a Fraction
  object with `.numerator` / `.denominator` attributes, not a plain 2-tuple.
  Tuple unpacking raised `TypeError`.
- **Context:** the bug matters for the live schema-guided comparison because
  Gemini extracted `annual_parental_income` as a `real` field, so Z3 can
  return fractional values for real-field witnesses.
- **Fix (commit `52e10a8`):** accept both return shapes:

  ```python
  fraction = value.as_fraction()
  if isinstance(fraction, tuple):
      numerator, denominator = fraction
  else:
      numerator, denominator = fraction.numerator, fraction.denominator
  return float(numerator) / float(denominator)
  ```

- **Regression test:** `test_real_field_counterexample_witness_is_json_safe_float`
  in `backend/tests/test_rule_engine.py` verifies that a real-field
  counterexample witness is a JSON-safe `float` (`500000.0`) and serializes
  with `json.dumps`.
- **Verified after fix:** the schema-guided live comparisons returned
  `annual_parental_income=500000.0` in the witnesses, and the full suite passed
  (`126 passed`).

---

## 6. Honest Limitations

- **Synthetic inputs.** All Mahapola variants, the 36 profiles, and the
  Sinhala/Tamil boundary wording in the live Gemini test are synthetic. No
  real translation error in an official document was measured. The 36-profile
  counts are simulated, not real-world impact.
- **Narrow verified logic.** Z3 verifies only the Rule IR subset in
  `docs/RULE_ENGINE_SPEC.md` (numeric comparisons, dates as ordinals,
  booleans, AND/OR/NOT, exceptions). Free-text ambiguity, unstated conditions
  and legal interpretation are out of scope and need human review.
- **Schema guidance is required for cross-lingual comparison.** The
  unconstrained pass shows that free-form LLM field naming blocks comparison.
  The current mitigation reuses the English field ids for SI/TA. A wrong
  canonical mapping chosen by the model would need human review; the
  extraction draft is always marked `human_review_required: true`.
- **`is_synthetic` on extraction drafts.** `/api/extract` currently sets
  `is_synthetic: false` on the draft `PolicyVersion`. In the live evaluation
  the synthetic provenance is recorded in the evaluation metadata
  (`synthetic_notice`, per-sample `input_note`), not on the extracted version.
  Propagating a synthetic flag from the request into extraction metadata is a
  known follow-up.
- **BGE-M3 is optional and not installed.** `bge_m3_available: false` in both
  evaluation health blocks. The alignment adapter runs a deterministic
  lightweight fallback unless `EQUIRULE_USE_BGE_M3=1` is set, and labels its
  method honestly (`lightweight-fallback`). The BGE-M3 citation
  (arXiv:2608.12820, Recall@15 96.2% SI-EN / 95.6% TA-EN) is a cited claim
  from the project brief, not a measurement of this project.
- **Latency is single-run.** Each language was extracted once per pass and
  each comparison verified once per pass, client-side around one HTTP request
  on one local machine. The numbers are real recorded values but not a
  benchmark; no averages, variance or confidence intervals are claimed.
- **Human verification is mandatory.** Extracted rules and Z3 findings are
  decision support. The UI and reports require human review before any audit
  report is saved, and nothing here is legal advice.
- **UI verification state.** The frontend builds and lints cleanly, and
  screenshots `docs/screenshots/01`–`04` show the Verify & Demo and Impact
  Simulator tabs. The full four-tab browser walkthrough item remains open in
  `docs/PROGRESS.md` (Phase 9).

---

## 7. Reproducing

```powershell
# 1. Backend tests (verified: 126 passed)
backend/.venv/Scripts/python.exe -m pytest backend/tests/ -v

# 2. Mahapola PoC (rewrites data/mahapola_poc_results.json)
backend/.venv/Scripts/python.exe scripts/run_mahapola_poc.py

# 3. Live Gemini dual-pass eval (needs backend running with GEMINI_API_KEY)
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
backend/.venv/Scripts/python.exe scripts/test_live_gemini_multilingual.py

# 4. Adaption Labs synthetic dataset (60 records)
backend/.venv/Scripts/python.exe scripts/generate_adaption_dataset.py
```

## 8. Next Steps

1. **Adaption Labs experiment ($200 Adaption Cash Prizes):** upload
   `data/adaption_policy_pairs.jsonl` / `.csv` (60 synthetic pairs) and record
   results in `docs/ADAPTION_EXPERIMENT.md`. The result section is a placeholder
   until a real run completes.
2. **Propagate synthetic provenance** from `/api/extract` into the draft
   version metadata.
3. **Live BGE-M3 alignment run** in an environment where the model is
   installed; compare against the lightweight fallback.
4. **Free cloud deploy** (frontend and backend) and a **≤ 3-minute demo
   video** for the ForgeHacks submission (deadline December 27, 2026, 10:30 PM
   IST).
5. **Human review queue and audit report** polish for the live demo flow
   (Phase 12).
