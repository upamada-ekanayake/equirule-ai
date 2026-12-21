# EquiRule AI - Progress Checklist (Phases 0-15)

**Deadline:** December 27, 2026, 10:30 PM IST.
**Last updated:** Phase 9 (frontend UI polish, `POST /api/align`, live Gemini EN/SI/TA extraction test).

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
