# EquiRule AI — Same Rules. Every Language. Equal Outcomes.

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.168.3-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16.5.3-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![Z3 Solver](https://img.shields.io/badge/Z3_Solver-5.5.0-8A2BE2)](https://github.com/Z3Prover/z3)
[![ForgeHacks Dec 2026](https://img.shields.io/badge/ForgeHacks-December_2026-FF6B00)](https://forgehacks.dev/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**EquiRule AI** is a multilingual policy consistency verification and outcome
simulation platform for Sri Lankan public policy published in **English (EN),
Sinhala (SI) and Tamil (TA)**. It extracts eligibility rules, proves whether
two language versions are logically equivalent with the **Z3 SMT solver**, and
shows a concrete applicant who gets a different outcome.

> Decision-support tool only. **Not legal advice.** Every finding needs human
> review. All demo variants and applicant profiles are **synthetic**.

---

## The Problem

Citizens in Sri Lanka read the same public policy in English, Sinhala, or
Tamil. In practice the versions often say slightly different things: a strict
`<` becomes an inclusive `<=`, a deadline shifts, a negation is dropped, or a
condition from the English version is missing in the Tamil version. These
differences are hard to spot by eye. A small wording change can silently
include or exclude thousands of applicants.

There is no lightweight tool that:

1. Extracts rules from policy documents in all three languages.
2. Checks whether the versions mean the same thing.
3. Shows a concrete applicant who gets a different outcome.
4. Keeps a human in control of the final decision.

## How EquiRule AI Works

```mermaid
flowchart LR
    A["1. Ingestion<br/>PyMuPDF / UTF-8 text<br/>EN, SI, TA"] --> B["2. Schema-Guided<br/>Gemini Extraction<br/>structured JSON + clause spans"]
    B --> C["3. Alignment<br/>BGE-M3 (optional) /<br/>lightweight fallback"]
    C --> D["4. Rule IR<br/>Pydantic v2 schema"]
    D --> E["5. Z3 SMT Solver<br/>equivalence UNSAT check"]
    E --> F["6. Counterexample<br/>Witness profile"]
    F --> G["7. Impact Simulator<br/>36 synthetic profiles"]
    G --> H["8. Human Review<br/>accept / reject / edit"]
    H -. "edit rule" .-> D
```

- **Extraction** is the only LLM step. Gemini returns structured JSON that is
  schema-validated into Rule IR and marked "pending human review". In the
  schema-guided pass, English field ids are offered to Sinhala and Tamil so
  all versions share one field universe.
- **Everything after Rule IR is deterministic.** The rule engine
  (`backend/app/rule_engine/`) uses no LLM, no network, and no randomness.
- **Equivalence** is proved with Z3: two versions are equivalent when
  `(A and not B)` and `(B and not A)` are both UNSAT. Any SAT result returns a
  witness profile that is re-checked with the deterministic evaluator.
- **Simulation** counts eligible profiles and flipped profiles over synthetic
  applicants only.

More detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md),
[`docs/RULE_ENGINE_SPEC.md`](docs/RULE_ENGINE_SPEC.md),
[`docs/EVALUATION_REPORT.md`](docs/EVALUATION_REPORT.md).

---

## Verified Results

All numbers below are copied verbatim from
[`data/mahapola_poc_results.json`](data/mahapola_poc_results.json) and
[`data/live_gemini_eval.json`](data/live_gemini_eval.json).
Test status: `152 passed` (backend pytest, including the QA edge-case suite and
multi-provider tests), Next.js `build`, `lint` and `tsc --noEmit` clean.

### Real Official Sri Lankan Public Documents (2026)

`data/real_policies/catalog.json` (served at `GET /api/policies/catalog` and
shown in Tab 3) lists four verified real public documents, each with
`source_type: "real_public_document"` and its official URL:

- **SLLC Mahapola Higher Education Scholarships 2024/2025** (General Entrance
  Batch, Academic Year 2026) — notice dated 12 May 2026, deadline 27 May 2026;
  Merit and Ordinary scholarships; Ordinary requires parental annual income
  `<= LKR 500,000`.
- **SLLC A.B. Colin De Soysa Scholarship 2026** — four scholarships of
  LKR 5,750; permanent residents of Kurunegala District; must not be Mahapola
  recipients; deadline 15 June 2026.
- **SLLC G.B. De Silva Memorial Scholarship 2026** — three scholarships of
  LKR 3,000; permanent residents of Kandy District; must not be Mahapola
  recipients; deadline 15 June 2026.
- **Sri Lanka Government Gazette No. 3563 (09.10.2026)** — Ministry of Health
  and Mass Media: B.Sc. (Nursing) graduates recruitment; age `>= 18` and
  `<= 35` as at 09.11.2026; deadline 09.11.2026.

The Mahapola A/B/Control variants remain synthetic. In the catalog and UI they
are labeled `source_type: "controlled_mutation_benchmark"`, not real-document
errors.

### Multi-provider AI extraction

`POST /api/extract` accepts `provider: "auto" | "gemini" | "openai_compat"`.
`auto` tries Gemini first when `GEMINI_API_KEY` is set, then falls back to any
OpenAI-compatible `/chat/completions` endpoint (NVIDIA API, Groq, OpenRouter,
Ollama / LM Studio, Adaption) on HTTP 429/503 or another Gemini failure. Each
response reports the honest `provider_used`, `model_used`, and `fallback_reason`.
Optional vars in `backend/.env`: `OPENAI_COMPAT_BASE_URL`,
`OPENAI_COMPAT_API_KEY` (optional for local servers), `OPENAI_COMPAT_MODEL`,
`DEFAULT_EXTRACTION_PROVIDER=auto`. `GET /api/health` exposes provider booleans
in `providers` and never returns keys.

### (a) Mahapola Scholarship 2026 PoC — 36 synthetic profiles

Experiment `sllc-mahapola-2026-poc`. Baseline conditions (transcribed from the
Sri Lanka Law College Mahapola Scholarship 2026 notice): `age < 24`,
`annual_parental_income <= 500000`, `previous_scholarship == false`,
`currently_employed == false`. **Variant A, Variant B and Control are
synthetic modifications created for demonstration.** They are not real errors,
clauses, or amendments found in the official document.

| Comparison | Z3 status | A and not B | B and not A | Witness |
| --- | --- | --- | --- | --- |
| Baseline vs Variant A (`age <= 24`) | `NOT_EQUIVALENT` | `unsat` | `sat` | `age=24, annual_parental_income=500000, previous_scholarship=false, currently_employed=false` (eligible only under Variant A) |
| Baseline vs Variant B (`annual_parental_income < 500000`) | `NOT_EQUIVALENT` | `sat` | `unsat` | `age=16, annual_parental_income=500000, previous_scholarship=false, currently_employed=false` (eligible only under Baseline) |
| Baseline vs Control (`age <= 23`) | `EQUIVALENT` | `unsat` | `unsat` | none (no separating profile) |

Simulation over the 36-profile synthetic grid (`age` 22/23/24 x
`annual_parental_income` 450000/500000/550000 x `previous_scholarship`
false/true x `currently_employed` false/true). **Simulated, not measured
real-world impact:**

| Version | Eligible (of 36) | Flipped vs baseline |
| --- | --- | --- |
| Baseline (source conditions) | 4 | 0 (reference) |
| Variant A (synthetic: `age <= 24`) | 6 | 2 |
| Variant B (synthetic: `income < 500000`) | 2 | 2 |
| Control (`age <= 23`) | 4 | 0 |

Flipped profiles: Variant A flips `age=24` with income 450000 or 500000
(rejected under Baseline, eligible under Variant A); Variant B flips
`income=500000` at ages 22 and 23 (eligible under Baseline, rejected under
Variant B). `any_flip_profile_count`: 4.

### (b) Live Gemini (gemini-3.5-flash-lite) — Before vs After Schema-Guided Extraction

Experiment `live-gemini-multilingual-eval`, generated
`2026-12-21T12:44:21.730196Z`, backend `z3_version: 5.5.0`,
`bge_m3_available: false`. The Sinhala text "අවුරුදු 24 හෝ ඊට අඩු" and the
Tamil text "24 வயது அல்லது அதற்குக் குறைவாக" are **synthetic boundary changes
(age <= 24)**; the English snippet says "below 24" (`age < 24`). Gemini output
was recorded exactly as returned.

| Pass | Shared field ids | EN / SI / TA extraction latency | Z3 verification |
| --- | --- | --- | --- |
| `unconstrained_baseline` (no shared schema) | EN↔SI 1/4, EN↔TA 1/4, SI↔TA 2/4 | 5156.4 ms / 3508.3 ms / 4724.6 ms | EN↔SI `INVALID` (1.7 ms), EN↔TA `INVALID` (1.3 ms), SI↔TA `INVALID` (1.2 ms) |
| `schema_guided` (English fields reused) | 4/4 for EN↔SI and EN↔TA (all four fields shared) | 4967.8 ms / 5557.0 ms / 5687.6 ms | EN↔SI `NOT_EQUIVALENT` (6.9 ms, witness `age=24`), EN↔TA `NOT_EQUIVALENT` (5.3 ms, witness `age=24`), SI↔TA `EQUIVALENT` (3.3 ms) |

**Unconstrained baseline — cross-lingual field-name drift:**

| Language | Extracted field ids |
| --- | --- |
| EN | `age`, `annual_parental_income`, `previously_received_mahapola_scholarship`, `employed` |
| SI | `age`, `parents_annual_income`, `previous_mahapola_scholarship`, `employed_during_scholarship` |
| TA | `age`, `parent_annual_income`, `previous_mahapola_scholarship`, `employment_status` |

The field universe differs, so the solver was not run on any pair in the
baseline pass. All three comparisons are `INVALID` with solver status
`not_run`.

**Schema-guided pass — same four field ids in all languages:** `age`,
`annual_parental_income`, `previously_received_mahapola_scholarship`,
`is_employed`.

| Comparison | Z3 status | A and not B | B and not A | Witness |
| --- | --- | --- | --- | --- |
| EN vs SI | `NOT_EQUIVALENT` | `unsat` | `sat` | `age=24, annual_parental_income=500000.0, previously_received_mahapola_scholarship=false, is_employed=false` (eligible only under SI) |
| EN vs TA | `NOT_EQUIVALENT` | `unsat` | `sat` | `age=24, annual_parental_income=500000.0, previously_received_mahapola_scholarship=false, is_employed=false` (eligible only under TA) |
| SI vs TA | `EQUIVALENT` | `unsat` | `unsat` | none |

---

## Screenshots

| Baseline vs Variant A — `NOT_EQUIVALENT`, witness `age = 24` | Baseline vs Control — `EQUIVALENT` (UNSAT) |
| --- | --- |
| ![Baseline vs Variant A](docs/screenshots/01-verify-demo-variant-a.png) | ![Baseline vs Control](docs/screenshots/02-verify-demo-control.png) |

| Impact Simulator — simulated eligible counts (4 / 6 / 2 / 4 of 36) | Flipped profiles and live outcome tester |
| --- | --- |
| ![Impact Simulator chart](docs/screenshots/03-impact-simulator-chart.png) | ![Flipped profiles and tester](docs/screenshots/04-impact-simulator-flips-tester.png) |

---

## Local Quickstart (Windows PowerShell)

Prerequisites: Python 3.12, Node.js, npm, and Git.

### 1. Backend (FastAPI)

```powershell
# From the project root
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt

# Create backend/.env from the template, then set GEMINI_API_KEY in backend/.env
Copy-Item backend/.env.example backend/.env
notepad backend/.env

# Run the API on localhost only
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Configure at least one AI provider in `backend/.env`: `GEMINI_API_KEY`, or the
OpenAI-compatible set `OPENAI_COMPAT_BASE_URL` + `OPENAI_COMPAT_MODEL` (plus
`OPENAI_COMPAT_API_KEY` when the endpoint needs one; for local Ollama use
`http://localhost:11434/v1` and a served model). `DEFAULT_EXTRACTION_PROVIDER`
defaults to `auto`. Without any provider, the deterministic demo,
`/api/verify`, `/api/simulate` and the Z3 results still work, and `/api/extract`
returns HTTP 503 with a clear message. `backend/.env` is gitignored; never
commit it.

### 2. Frontend (Next.js)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000` while the backend runs on
`http://127.0.0.1:8000` (`CORS_ORIGINS=http://localhost:3000`).

### 3. Test and check commands

```powershell
# Backend tests — verified: 152 passed
backend/.venv/Scripts/python.exe -m pytest backend/tests/ -v

# Deterministic Mahapola PoC (rewrites data/mahapola_poc_results.json)
backend/.venv/Scripts/python.exe scripts/run_mahapola_poc.py

# Build the Adaption Labs synthetic dataset (60 records)
backend/.venv/Scripts/python.exe scripts/generate_adaption_dataset.py

# Frontend checks — verified exit 0
cd frontend
npm run build
npm run lint
```

---

## Repository Map

| Path | Contents |
| --- | --- |
| `backend/app/rule_engine/` | Rule IR schema, Z3 verifier, deterministic simulator (no LLM, no network) |
| `backend/app/` | FastAPI app, ingestion, multi-provider extraction, alignment adapter, JSON report storage |
| `backend/tests/` | pytest suite (`test_rule_engine.py`, `test_api.py`, `test_qa_edge_cases.py`, `test_multi_provider.py`) |
| `frontend/` | Next.js UI (Verify & Demo, Impact Simulator, Multilingual Input, Audit Reports) |
| `scripts/` | Mahapola PoC, live Gemini EN/SI/TA eval, Adaption dataset generator |
| `data/` | Versioned PoC fixtures, generated results, synthetic Adaption dataset, `real_policies/catalog.json` |
| `docs/` | Source-of-truth PRD, architecture, rule engine spec, progress, evaluation report, Adaption experiment guide |
| `docs/screenshots/` | Demo UI screenshots (01–04) |

## Synthetic Data, Ethics, and Disclaimer

- **Synthetic variants are clearly labeled.** In the Mahapola PoC, Variant A
  (`age <= 24`), Variant B (`annual_parental_income < 500000`) and Control
  (`age <= 23`) are synthetic modifications created for demonstration only.
  They are not errors, clauses, or amendments found in the original Sri Lanka
  Law College document.
- **All 36 applicant profiles are synthetic.** Eligibility counts and flipped
  profiles are deterministic outputs of the rule engine over synthetic data.
  They are **simulated**, not measured real-world impact.
- **Synthetic test inputs are labeled.** In the live Gemini evaluation, the
  Sinhala and Tamil boundary wording is a deliberate synthetic change, not a
  real translation error in any official document.
- **Decision support only.** EquiRule AI does not approve or reject
  applicants. Results are formal checks over encoded Rule IR rules, not legal
  advice. Human review is required before any real decision.
- **LLM output is a draft.** Extracted rules must be validated and reviewed by
  a human before they are shown in an audit report.
- **The Adaption Labs dataset is synthetic.** Every record in
  `data/adaption_policy_pairs.jsonl` / `.csv` has `is_synthetic: true`. See
  [`docs/ADAPTION_EXPERIMENT.md`](docs/ADAPTION_EXPERIMENT.md).

## Acknowledgements

- **ForgeHacks December 2026 — AI for Social Good track** (deadline: December
  27, 2026, 10:30 PM IST).
- **Gemini API** (`google-genai`; model `gemini-3.5-flash-lite`) for
  schema-guided structured extraction.
- **Z3 Solver** (`z3-solver` 5.5.0.0) for formal equivalence proofs and
  counterexample witnesses.
- **PyMuPDF** for PDF ingestion, **FastAPI** and **Pydantic** for the backend,
  **Next.js**, **Tailwind CSS**, **Recharts** and **lucide-react** for the UI.
- **BGE-M3** cross-lingual embedding reference: arXiv:2608.12820, Recall@15
  96.2% SI-EN / 95.6% TA-EN. This is a **cited claim only** from the project
  brief; it is not a measurement made by this project. The real BGE-M3 model is
  not installed; alignment uses the lightweight fallback behind
  `EQUIRULE_USE_BGE_M3=1`.
- **AI coding tools actually used:** Freebuff, the primary coding agent for
  implementation, tests, and these docs (workflow documented in
  `docs/PROGRESS.md`). A Vixentio cloud task was attempted to draft the docs,
  but the run failed before producing output; nothing from it is used in this
  repository and no Vixentio cloud result is claimed.
- **MIT License** — see [`LICENSE`](LICENSE).

## Documentation

- [`docs/PRD.md`](docs/PRD.md) — problem, users, MVP scope, non-goals
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — pipeline, modules, data contracts
- [`docs/RULE_ENGINE_SPEC.md`](docs/RULE_ENGINE_SPEC.md) — Rule IR, Z3 translation, witness contract
- [`docs/EVALUATION_REPORT.md`](docs/EVALUATION_REPORT.md) — full evaluation methodology and findings
- [`docs/ADAPTION_EXPERIMENT.md`](docs/ADAPTION_EXPERIMENT.md) — Adaption Labs synthetic dataset guide
- [`docs/PROGRESS.md`](docs/PROGRESS.md) — phase checklist and evidence
