# AGENTS.md - Instructions for AI Coding Agents

EquiRule AI ("Same Rules. Every Language. Equal Outcomes.") is a multilingual
policy consistency verification and outcome simulation platform for the
ForgeHacks December 2026 hackathon (AI for Social Good track). Initial
languages: English, Sinhala, Tamil.

This file is the single source of truth for how agents work in this repo.

## Read first

| File | What it answers |
| --- | --- |
| `docs/PRD.md` | Problem, users, MVP scope, non-goals |
| `docs/ARCHITECTURE.md` | Pipeline, modules, data contracts |
| `docs/RULE_ENGINE_SPEC.md` | Rule IR schema, Z3 translation, counterexample contract |
| `docs/PROGRESS.md` | Phase checklist and current status |

## Non-negotiable ground rules

1. **Never commit secrets.** No API keys, tokens, or `.env` files in git.
   Only `backend/.env.example` with empty values is committed. `.env` and
   `.venv` are already in `.gitignore`.
2. **Never fabricate results.** Do not write, guess, or copy test output,
   benchmark numbers, or solver results that you did not actually run.
   Report the exact stdout of each command you ran. If a check did not run,
   say so.
3. **Distinguish simulated from measured impact.** Rule engine counts and
   flipped profiles are deterministic outputs of synthetic profiles. Label
   them "simulated". Never describe them as measured real-world impact.
4. **No authoritative legal advice.** All output is a verification aid.
   The UI and reports must state that results are not legal advice and need
   human review. Never tell a user they are legally eligible or ineligible.
5. **Label synthetic data.** Any modification that is not taken from a real
   source document must be marked `is_synthetic: true` and described as
   synthetic in metadata, docs, and UI.
6. **Do not invent benchmark claims.** Cite the project's stated reference
   (BGE-M3 arXiv:2608.12820, Recall@15 96.2% SI-EN / 95.6% TA-EN) as a cited
   claim only. Do not present it as a result measured by this project.
7. **Run checks before saying done.** Run the smallest check that covers the
   change, then report exact output.
8. **Stay in scope.** Build only what the current phase requires. Do not add
   features, pages, dependencies, or refactors that were not asked for.
9. **Commit and push only when the human explicitly asks.** Do not commit
   `.env`, `.venv`, or generated caches.
10. **Determinism in the rule engine.** `backend/app/rule_engine/` must not
    call an LLM, the network, or use randomness. Same input, same output.

## Folder ownership

| Path | Owns | Do not put here |
| --- | --- | --- |
| `backend/app/rule_engine/` | Rule IR schema, Z3 verifier, simulator | FastAPI routes, LLM calls |
| `backend/app/` (other modules) | FastAPI app, extraction, alignment, persistence | Z3 logic (belongs in rule_engine) |
| `backend/tests/` | pytest tests | Test data dumps, secrets |
| `data/` | Versioned PoC datasets and generated results | API keys, real personal data |
| `scripts/` | One-off runnable scripts (PoC, seed, export) | Importable library code |
| `frontend/` | Next.js UI (TypeScript, Tailwind, shadcn/ui, Recharts, React Flow) | Backend logic |
| `docs/` | Source-of-truth documentation | Scratch notes |
| `AGENTS.md`, `README.md` | Repo-level instructions | Phase logs (use `docs/PROGRESS.md`) |

## Coding standards

### Python (backend, scripts, tests)

- Python 3.12, full type hints, `from __future__ import annotations`.
- Pydantic v2 for all data contracts (`ConfigDict(extra="forbid")` on IR models).
- Keep modules small and single-purpose. Pure functions where possible.
- Raise clear `ValueError` subclasses for bad data. Never silently coerce a
  missing profile field to `False`.
- ASCII-only printer output in scripts. Use plain hyphens and `->` in stdout.
- Docstrings on modules, public functions, and models.
- Use the existing virtual environment at `backend/.venv` (Python 3.12.10).
  Recreate it with `python -m venv backend/.venv`.
- Pin packages in `backend/requirements.txt`. Do not add torch, transformers,
  or other heavy dependencies to this file. Keep the MVP light.

### Frontend (when Phase 10 starts)

- Next.js App Router, TypeScript strict, Tailwind CSS, shadcn/ui.
- Charts with Recharts. Pipeline/lineage views with React Flow.
- User-facing strings must be ready for English, Sinhala, Tamil i18n keys.
- No business logic in components. Call the FastAPI backend.

## Commands (run from the project root, Git Bash on Windows)

```bash
# Run all backend tests (rule engine + API)
backend/.venv/Scripts/python.exe -m pytest backend/tests/ -v

# Run the Mahapola Z3 proof of concept
backend/.venv/Scripts/python.exe scripts/run_mahapola_poc.py

# Run the FastAPI backend on localhost only
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

## Definition of done for a phase

- All items in the phase scope are complete.
- Tests pass, and the phase script runs with verified output.
- `docs/PROGRESS.md` is updated with status and evidence.
- No secrets, no `.env` files, no generated caches staged.
- The completion report includes: file list, exact test output, exact script
  output, and any assumptions or open issues.
