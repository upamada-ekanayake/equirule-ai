# EquiRule AI — Adaption Labs Experiment Guide

**Goal:** use the Adaption Labs free credits (1,000) to run an Adaptive Data /
AutoScientist experiment on a clean, balanced, **synthetic** multilingual
policy-consistency dataset, for the **$200 Adaption Cash Prizes**.

**Status:** dataset generated and checked locally. **Nothing has been uploaded
to Adaption Labs yet, and no Adaption run has been measured.**

---

## 1. What the dataset is

| Property | Value |
| --- | --- |
| Generator script | `scripts/generate_adaption_dataset.py` (deterministic, reproducible) |
| Output files | `data/adaption_policy_pairs.jsonl` and `data/adaption_policy_pairs.csv` |
| Records | 60 curated synthetic clause pairs |
| Languages | English (`en`), Sinhala (`si`), Tamil (`ta`) |
| Language pairs | EN–SI 20, EN–TA 20, SI–TA 20 |
| Label balance | `EQUIVALENT` 15, `BOUNDARY_MISMATCH` 15, `THRESHOLD_MISMATCH` 10, `NEGATION_CONFLICT` 10, `MISSING_OR_EXTRA_CONDITION` 10 |
| Domains | scholarships, university admissions, recruitment, financial aid, deadlines, fees |
| Provenance | **All 60 pairs are synthetic** (`is_synthetic: true`). None is copied from a real policy document and none is a real translation error found in Sri Lanka. |

### Labels

| Label | Meaning | Example pattern |
| --- | --- | --- |
| `EQUIVALENT` | Both clauses mean the same in Rule IR terms | `age < 24` vs Sinhala "23 or younger" (`age <= 23` over integer age); paraphrases; word-order changes |
| `BOUNDARY_MISMATCH` | Same threshold, but inclusive/exclusive boundary differs | `<` vs `<=`, `>=` vs `>`, "on or before" vs "before" |
| `THRESHOLD_MISMATCH` | Different number, amount, date or percentage | LKR 500,000 vs LKR 600,000; 30 November vs 15 December |
| `NEGATION_CONFLICT` | One version requires what the other forbids | "must not have received" vs "must have received"; refundable vs non-refundable |
| `MISSING_OR_EXTRA_CONDITION` | One version adds or drops an eligibility condition | Tamil adds a Mathematics pass; Sinhala drops the previous-scholarship rule |

### Record format

Every JSONL line and CSV row has these fields:

| Field | Description |
| --- | --- |
| `id` | Stable deterministic id, e.g. `boundary-mismatch-01` |
| `domain` | Policy domain (`scholarship`, `university_admission`, `recruitment`, `financial_aid`, `deadline`, `fees`) |
| `lang_a`, `lang_b` | Language codes of `clause_a` and `clause_b` (`en`, `si`, `ta`) |
| `clause_a`, `clause_b` | The two Unicode policy clauses (English, Sinhala or Tamil) |
| `label` | One of the five labels above |
| `severity` | `none` (equivalent), `medium` (missing/extra), `high` (boundary/threshold), `critical` (negation) |
| `expected_rule_diff` | Short ASCII description of the expected Rule IR difference, e.g. `A: age < 24; B: age <= 24` |
| `explanation` | Plain-English reason for the label |
| `is_synthetic` | Always `true` (JSON boolean; `true` in CSV) |

Wording conventions used in the non-English clauses:

- Sinhala: "X ට අඩු" = strictly less than X; "X හෝ ඊට අඩු" = X or less;
  "X ට වැඩි" = strictly greater than X; "X හෝ ඊට වැඩි" = X or more.
- Tamil: "X-க்குக் குறைவாக" = strictly less than X; "X அல்லது அதற்குக்
  குறைவாக" = X or less; "X-க்கு மேலாக" = strictly greater than X;
  "X வயதுக்கு மேற்பட்டவராக" = strictly older than X.

### Regenerate and validate

```powershell
backend/.venv/Scripts/python.exe scripts/generate_adaption_dataset.py
```

The script validates record count, label balance, language-pair balance,
non-empty fields and `is_synthetic: true` before it writes the files. It
rewrites both files identically on every run.

---

## 2. Upload to Adaption Labs (Adaptive Data / AutoScientist)

The dataset is ready to upload as either file:

- `data/adaption_policy_pairs.jsonl` (preferred; one JSON object per line), or
- `data/adaption_policy_pairs.csv` (UTF-8, header row, same fields).

Suggested steps:

1. Sign in at `https://adaptionlabs.ai` and open the Adaptive Data /
   AutoScientist workspace.
2. Create a new dataset or experiment and upload
   `data/adaption_policy_pairs.jsonl` (or `.csv`). If the uploader needs a
   schema, map the 11 fields above: `clause_a`/`clause_b` as text inputs and
   `label` (optionally `severity` and `expected_rule_diff`) as targets.
3. Keep `id` in the record so results can be joined back to this file.
4. Keep all 60 records together. If a split is needed, use a deterministic
   split by `id` and state the split in the results section below.
5. Use the free credits only. Do not enter payment details for this
   hackathon experiment.

---

## 3. Rubric and metrics to track

These metrics are **planned**. None has been measured yet.

**Primary metric**

- **Label accuracy:** fraction of records where the predicted label equals
  `label` (5-way classification over clause pairs).

**Secondary metrics**

- **Boundary-error recall:** recall on `BOUNDARY_MISMATCH` records — the
  fraction of `<`/`<=` or `>=`/`>` boundary flips that the model detects.
  This is the error type EquiRule AI targets in real policy documents.
- **Per-label recall:** separate recall for `THRESHOLD_MISMATCH`,
  `NEGATION_CONFLICT` and `MISSING_OR_EXTRA_CONDITION`.
- **Macro-F1:** average F1 across the five labels (balanced treatment of all
  error types).
- **Confusion pairs:** especially `EQUIVALENT` vs `BOUNDARY_MISMATCH`, because
  an inclusive/exclusive flip is the hardest and most impactful distinction.
- **False-equivalent rate:** fraction of non-equivalent pairs predicted as
  `EQUIVALENT` (the costliest mistake for a consistency checker).

Suggested reading of a good result: high `EQUIVALENT` precision, strong
`BOUNDARY_MISMATCH` recall, and a low false-equivalent rate. Record the exact
rubric text used in the Adaption run.

---

## 4. Experiment results (to be filled after the Adaption run completes)

> **Placeholder — zero results are claimed here.** Fill every field from the
> Adaption Labs run output after the run completes. Do not add estimated or
> projected numbers.

| Field | Value |
| --- | --- |
| Run date (UTC) | _To be filled after Adaption run completes_ |
| Adaption run / dataset id | _To be filled after Adaption run completes_ |
| Model / AutoScientist configuration | _To be filled after Adaption run completes_ |
| Dataset file and record count used | _To be filled after Adaption run completes_ |
| Train / eval split (by `id`) | _To be filled after Adaption run completes_ |
| Label accuracy | _To be filled after Adaption run completes_ |
| Boundary-error recall | _To be filled after Adaption run completes_ |
| Per-label recall / macro-F1 | _To be filled after Adaption run completes_ |
| False-equivalent rate | _To be filled after Adaption run completes_ |
| Notes and limitations | _To be filled after Adaption run completes_ |
