# EquiRule AI - Progress Checklist (Phases 0-15)

**Deadline:** December 27, 2026, 10:30 PM IST.
**Last updated:** Phase 9 + documentation and Adaption dataset prep (commit `52e10a8`).

Legend: `[x]` done and checked, `[~]` in progress, `[ ]` not started.

## Phase 0 - Repository bootstrap
- [x] Git repository initialized at `equirule-ai`
- [x] Folders created: `backend/`, `frontend/`, `docs/`, `data/`, `scripts/`
- [x] `.gitignore` covers `.env`, `.env.local`, `.venv/`, `node_modules/`, `.next/`, `__pycache__/`
- [x] Initial commits pushed to `origin/main`

## Phase 1 - Problem discovery and policy selection
- [x] Problem framed: multilingual policy consistency for EN/SI/TA
- [x] First experiment selected: SLLC Mahapola Scholarship 2026 (4 conditions)
- [ ] Candidate source PDFs collected for EN/SI/TA (Phase 8 input)

## Phase 2 - Evidence and benchmark review
- [x] BGE-M3 cross-lingual claim recorded as a cited claim only:
      arXiv:2608.12820, Recall@15 96.2% SI-EN / 95.6% TA-EN
- [x] Rule: do not present cited claims as project measurements
- [ ] Optional: independent benchmark run (post-MVP)

## Phase 3 - Architecture planning
- [x] Pipeline stages defined (Ingestion -> Audit Report)
- [x] Locked stack: FastAPI, Pydantic, SQLite/JSON, Gemini, BGE-M3, Z3, PyMuPDF, Next.js, Tailwind, shadcn/ui, Recharts, React Flow, pytest

## Phase 4 - Design decisions
- [x] Rule IR chosen as the single policy representation
- [x] Human-in-the-loop review gate placed before any report
- [x] Synthetic vs source content labelled in data

## Phase 5 - Single-source-of-truth documentation
- [x] `AGENTS.md` - agent rules, folder ownership, coding standards
- [x] `docs/PRD.md` - problem, users, MVP scope, flow, non-goals
- [x] `docs/ARCHITECTURE.md` - pipeline, Mermaid diagram, contracts, failures
- [x] `docs/RULE_ENGINE_SPEC.md` - Rule IR, Z3 translation, counterexample contract
- [x] `docs/PROGRESS.md` - this checklist
- [x] `backend/.env.example` - `GEMINI_API_KEY`, `ADAPTION_API_KEY`, `CORS_ORIGINS` (empty keys)

## Phase 6 - Z3 Rule Engine PoC + Mahapola experiment
- [x] `backend/requirements.txt` pinned (pydantic, z3-solver, pytest)
- [x] Virtual environment at `backend/.venv` (Python 3.12.10)
- [x] `backend/app/rule_engine/schema.py` - Rule IR Pydantic v2 models
- [x] `backend/app/rule_engine/verifier.py` - Z3 equivalence + counterexamples
- [x] `backend/app/rule_engine/simulator.py` - deterministic simulation
- [x] `data/mahapola_poc.json` - baseline + synthetic Variant A/B + control + 36-profile grid
- [x] `scripts/run_mahapola_poc.py` - prints summary and saves `data/mahapola_poc_results.json`
- [x] `backend/tests/test_rule_engine.py` - pytest coverage
- [x] Verification evidence (run from project root):
  - `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_rule_engine.py -v`
  - `backend/.venv/Scripts/python.exe scripts/run_mahapola_poc.py`
  - Output recorded in the Phase 6 completion report
- [x] Confirmed: Variant A witness `age = 24`, Variant B witness `income = 500000`, Control `EQUIVALENT` (UNSAT)

## Phase 7 - Phase 5/6 review gate
- [x] Human review of Phase 6 completion report (approved with 2 small fixes)
- [x] Review fixes applied:
  - flipped-profile label fixed (`baseline rejected -> version eligible`)
  - realistic demo domains (age 16-60, income 0-10,000,000) + readable witness preference (re-validated, soundness unchanged)
- [ ] Commit Phase 5-8 changes (waiting for human approval)

## Phase 8 - FastAPI backend + Gemini extraction + alignment
- [x] Backend dependencies pinned in `backend/requirements.txt` (fastapi, uvicorn[standard], python-multipart, python-dotenv, pymupdf, google-genai, httpx)
- [x] `backend/app/config.py` - `.env` loading, CORS origins, secrets hidden from repr/logs
- [x] `backend/app/ingestion.py` - PyMuPDF PDF + UTF-8 text ingestion, pages, clause segments (Sinhala/Tamil preserved)
- [x] `backend/app/extraction.py` - Gemini structured JSON extraction -> Rule IR + clause evidence; clean 503 when key missing
- [x] `backend/app/alignment.py` - encoder-agnostic `align_clauses`; lazy BGE-M3 behind `EQUIRULE_USE_BGE_M3=1`; lightweight field-key/semantic-key/ordinal fallback with honest `method_used`
- [x] `backend/app/storage.py` - JSON audit report store under `backend/data_store/`
- [x] `backend/app/main.py` - `/api/health`, `/api/demo/mahapola`, `/api/ingest`, `/api/extract`, `/api/verify`, `/api/simulate`, `/api/verify-and-save`, `/api/reports`, `/api/reports/{id}`, `/api/reports/{id}/export`
- [x] `backend/tests/test_api.py` - API and service tests (TestClient)
- [x] Evidence: `backend/.venv/Scripts/python.exe -m pytest backend/tests/ -v` -> 50 passed
- [x] Evidence: `backend/.venv/Scripts/python.exe scripts/run_mahapola_poc.py` -> exit 0; witnesses age=24 / income=500000 and age=16 / income=500000; Control EQUIVALENT
- [x] Evidence: uvicorn smoke test on 127.0.0.1 -> `/api/health` 200, `/api/demo/mahapola` 200
- [x] Live Gemini extraction script `scripts/test_live_gemini_multilingual.py` (EN/SI/TA -> Z3, results in `data/live_gemini_eval.json`, synthetic boundary changes labeled)
- [ ] Live BGE-M3 embedding backend run (adapter + injectable encoder tested; real model not installed)
- [x] `POST /api/align` endpoint wired to `align_clauses` with honest `method_used` and pytest coverage; "Align Clauses" button in Tab 3

## Phase 9 - Persistence hardening, frontend dashboard
- [x] JSON audit report persistence (save, list, get, export)
- [x] API error handling and validation (415/422/503/502/404/400 paths)
- [x] Backend tests for API, ingestion, extraction validation, reports, alignment fallback
- [ ] SQLite repositories (post-MVP; JSON store is MVP)
- [x] Next.js frontend dashboard in `frontend/` (Phase 9 UI: Verify & Demo, Impact Simulator, Multilingual Input, Audit Reports)
- [x] Evidence: `npm run build` in `frontend/` -> exit 0; `npm run lint` -> exit 0
- [ ] Live browser walkthrough of all four tabs (build + API smoke checked; UI not yet viewed in a browser)
- [x] Schema-guided extraction (`canonical_fields`): English field ids offered to SI/TA extraction; `/api/extract` accepts `canonical_fields`; Multilingual tab shows schema-guided summary (commit `52e10a8`)
- [x] Z3 5.5 `as_fraction()` fix in `_z3_to_python` + regression test `test_real_field_counterexample_witness_is_json_safe_float` (commit `52e10a8`)
- [x] Dual live Gemini evaluation (`unconstrained_baseline` vs `schema_guided`) recorded in `data/live_gemini_eval.json`: unconstrained baseline all 3 comparisons `INVALID` (1/4-2/4 shared field ids), schema-guided 4/4 shared field ids -> EN vs SI and EN vs TA `NOT_EQUIVALENT` (witness `age=24`), SI vs TA `EQUIVALENT`
- [x] Evidence: `backend/.venv/Scripts/python.exe -m pytest backend/tests/ -q` -> `60 passed`

## Phase 9b - Documentation and Adaption Labs dataset prep
- [x] `README.md` written from verified repo data (badges, Mermaid pipeline, results tables, screenshots 01-04, quickstart, disclaimers, honest acknowledgements)
- [x] `docs/EVALUATION_REPORT.md` written from `data/mahapola_poc_results.json` and `data/live_gemini_eval.json` (methodology, both live Gemini passes, Z3 Fraction bug, honest limitations, next steps)
- [x] `scripts/generate_adaption_dataset.py` - deterministic generator for 60 synthetic EN/SI/TA policy clause pairs (EN-SI 20, EN-TA 20, SI-TA 20; EQUIVALENT 15, BOUNDARY_MISMATCH 15, THRESHOLD_MISMATCH 10, NEGATION_CONFLICT 10, MISSING_OR_EXTRA_CONDITION 10)
- [x] `data/adaption_policy_pairs.jsonl` and `data/adaption_policy_pairs.csv` generated (60 records, `is_synthetic: true`, UTF-8)
- [x] `docs/ADAPTION_EXPERIMENT.md` - upload guide, rubric/metrics, placeholder results section (no invented metrics)
- [ ] Adaption Labs upload and run (not started; results placeholder in `docs/ADAPTION_EXPERIMENT.md`)
- [~] Vixentio cloud task to draft these docs: task submitted on the free cloud run, failed after 1m 16s before producing output ("The agent ran into a problem and stopped before it finished"); a retry required a paid plan, so it was not attempted. Nothing from Vixentio is used in this repository.

## Phase 9c - Pre-deployment QA audit and edge-case hardening
- [x] Fixed (High): disjoint declared domains (for example A 16-20, B 25-30) raised a Pydantic ValidationError and HTTP 500; the verifier now returns `INVALID` with a clear note and does not run the solver
- [x] Fixed (High): non-finite real values (NaN / Infinity) were accepted for `real` fields and crashed Z3; now rejected at schema validation (HTTP 422). Validation-error payloads are sanitized so a NaN input never crashes the 422 response itself
- [x] Fixed (Medium): CORS origin parsing now strips trailing slashes and removes duplicates, so `https://app.example.com/` matches the browser `Origin` header
- [x] Fixed (Medium): Gemini 429 / 503 responses now map to structured errors (`gemini_rate_limited` HTTP 429, `gemini_unavailable` HTTP 503) instead of a generic 502
- [x] Fixed (Medium): `/api/extract` rejects empty and duplicate `canonical_fields` names with HTTP 422
- [x] Fixed (Medium): multipart upload checks size before reading and reads at most limit + 1 bytes; PDF ingestion reports password-protected PDFs and unreadable pages as clean 422 errors
- [x] Fixed (Low): report id validation now uses a full match, so a trailing newline or control character is rejected; path-traversal lookups return 404 and never touch the filesystem
- [x] Added `backend/tests/test_qa_edge_cases.py` (66 tests: path traversal, CORS, health secret safety, Rule IR / Z3 edge cases, ingestion edge cases, extraction resilience, Adaption dataset + repo JSON consistency, frontend URL scan)
- [x] Evidence: `backend/.venv/Scripts/python.exe -m pytest backend/tests/ -q` -> `126 passed`
- [x] Evidence: `npx tsc --noEmit` exit 0; `npm run lint` exit 0; `npm run build` exit 0 (in `frontend/`)
- [x] Live smoke test on 127.0.0.1:8000: health / demo / verify / simulate / align 200, traversal paths 404, disjoint domains 200 `INVALID`, NaN 422, missing simulation field 422; 16 checks, zero 5xx

## Phase 10b - Multi-provider AI extraction and real public policy catalog
- [x] `backend/app/config.py`: optional `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY` (hidden from repr), `OPENAI_COMPAT_MODEL`, `DEFAULT_EXTRACTION_PROVIDER=auto`; `POLICY_CATALOG_PATH`; blank keys added to `backend/.env.example`
- [x] `backend/app/extraction.py`: provider interface (`gemini`, `openai_compat` via `httpx` `/chat/completions` with JSON mode, `auto`); `auto` tries Gemini first and falls back to `openai_compat` on 429/503 or another Gemini failure; honest `provider_used`, `model_used`, `fallback_reason`; OpenAI-compatible errors mapped to clean 429/503/502 with API key redaction; no heavy SDK added
- [x] `backend/app/main.py`: `POST /api/extract` accepts optional `provider`; `GET /api/health` exposes `providers` booleans only; `GET /api/policies/catalog` serves the real-document catalog
- [x] `data/real_policies/catalog.json`: four verified real 2026 Sri Lankan public documents (SLLC Mahapola, A.B. Colin De Soysa, G.B. De Silva Memorial, Gazette No. 3563 of 09.10.2026) with exact official URLs, verbatim clauses, `source_type: "real_public_document"`; Mahapola Variant A/B/Control labeled `source_type: "controlled_mutation_benchmark"`; scanned SLLC notices labeled as manual transcription
- [x] Frontend: header provider status pill (`Gemini + OpenAI-Compat`, `Gemini Live`, `OpenAI-Compat Live`, `No LLM Configured`); Tab 3 AI provider selector (`Auto`, `Gemini`, `OpenAI-Compatible / Local`); real public document quick-picker chips with clickable official source links; draft badges for `provider_used`, `model_used`, `fallback_reason`; controlled-mutation labels in Verify & Demo
- [x] `backend/tests/test_multi_provider.py` (26 tests, mocked `httpx.post` / `_generate_json`; no live provider calls); updated the health key-set test for the new `providers` field
- [x] Evidence: `backend/.venv/Scripts/python.exe -m pytest backend/tests/ -q` -> `152 passed`
- [x] Evidence: `npx tsc --noEmit` exit 0; `npm run lint` exit 0; `npm run build` exit 0 (in `frontend/`)
- [ ] Commit and push Phase 10b changes (waiting for human approval; no live provider call was run in tests)

## Phase 10 - Frontend shell
- [ ] Next.js + TypeScript + Tailwind + shadcn/ui setup
- [ ] Landing page and pipeline stepper
- [ ] Typed API client

## Phase 11 - Verification and simulation UI
- [ ] Rule comparison and Z3 verdict cards
- [ ] Counterexample profile view
- [ ] Simulation charts (Recharts) and clause flow (React Flow)

## Phase 12 - Human-in-the-loop review and audit report
- [ ] Review queue: accept / reject / edit rules
- [ ] Audit report with verified/simulated labels and disclaimer
- [ ] Audit log

## Phase 13 - Multilingual UI (English, Sinhala, Tamil)
- [ ] i18n dictionaries and language switcher
- [ ] Sinhala and Tamil labels for the demo flow

## Phase 14 - End-to-end test, demo data, and polish
- [ ] Full demo path with Mahapola data
- [ ] Cached alignment and extraction results for offline demo
- [ ] Bug fixes and UI polish

## Phase 15 - Submission package
- [ ] README with setup, demo script, screenshots
- [ ] Demo video
- [ ] Final checks: no secrets, all tests pass, results labelled simulated/not legal advice
- [ ] Submission before December 27, 2026, 10:30 PM IST
