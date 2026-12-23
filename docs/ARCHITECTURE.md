# EquiRule AI - System Architecture

**Status:** MVP design. Rule engine core is implemented and tested (Phase 6).
FastAPI backend, ingestion, Gemini extraction adapter, alignment adapter, and
JSON report persistence are implemented and tested (Phase 8). Frontend and live
AI wiring continue in Phase 9+.

## 1. End-to-end pipeline

```mermaid
flowchart LR
    A["1. Ingestion<br/>PDF (PyMuPDF) / text<br/>EN, SI, TA"] --> B["2. Extraction<br/>Gemini API<br/>structured JSON + clause spans"]
    B --> C["3. Alignment<br/>BGE-M3<br/>cross-lingual clause pairs"]
    C --> D["4. Rule IR<br/>Pydantic schema<br/>atomic + logical conditions"]
    D --> E["5. Z3 Verification<br/>equivalence UNSAT check<br/>missing / extra rules"]
    E --> F["6. Counterexample & Simulation<br/>SAT witness profile<br/>36-profile outcome diff"]
    F --> G["7. Human Review<br/>accept / reject / edit<br/>status per finding"]
    G --> H["8. Audit Report<br/>verified vs simulated<br/>not legal advice"]
    G -. "edit rule" .-> D
    H --> I["Audit log (SQLite/JSON)"]
```

### Stage contracts

| # | Stage | Input | Output | Deterministic? |
| --- | --- | --- | --- | --- |
| 1 | Ingestion | Policy PDF / text | Document text, pages, clause spans | Yes |
| 2 | Extraction | Clause text + language | Extracted clauses -> draft Rule IR | No (LLM; temperature 0, validated) |
| 3 | Alignment | Clauses per version | Aligned clause pairs + scores | Mostly (embedding model) |
| 4 | Rule IR | Reviewed structures | `PolicyVersion` + `RuleSet` | Yes (schema validation) |
| 5 | Z3 Verification | Two `PolicyVersion` objects | `VerificationResult` + counterexamples | Yes |
| 6 | Simulation | Rule sets + profile grid | `SimulationResult` (counts, flips) | Yes |
| 7 | Human Review | Findings + evidence | Approved / rejected clauses | Human |
| 8 | Audit Report | Approved findings | Report JSON + PDF/HTML | Yes (from approved data) |

Rule: LLM output never goes straight to the user. It becomes a draft that is
schema-validated and reviewed by a human. Everything after step 4 is
deterministic.

## 2. Tech stack (locked)

| Layer | Choice |
| --- | --- |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLite/JSON (MVP persistence) |
| AI | Gemini API (`google-genai`), BGE-M3 for alignment, optional Adaption Labs comparison |
| Reasoning | `z3-solver` |
| Document processing | PyMuPDF (`fitz`) |
| Frontend | Next.js (TypeScript), Tailwind CSS, shadcn/ui, Recharts, React Flow |
| Testing | pytest |

## 3. Backend module map

```text
backend/
  app/
    main.py                 IMPLEMENTED - FastAPI app factory, CORS, REST endpoints
    config.py               IMPLEMENTED - Settings from env / backend/.env (secrets hidden)
    rule_engine/            IMPLEMENTED - no network, no LLM
      schema.py             Rule IR models + validation + format helpers
      verifier.py           Z3 translation, equivalence, counterexamples
      simulator.py          Deterministic evaluation, grid, simulation
    ingestion.py            IMPLEMENTED - PDF (PyMuPDF) / UTF-8 text -> pages + clauses
    extraction.py           IMPLEMENTED - Gemini structured JSON -> Rule IR + evidence
    alignment.py            IMPLEMENTED - pluggable encoder adapter, lightweight fallback
    storage.py              IMPLEMENTED - JSON report store under backend/data_store/
  tests/
    test_rule_engine.py     IMPLEMENTED - rule engine unit tests
    test_api.py             IMPLEMENTED - API + service tests
  requirements.txt
  .env.example
  data_store/               runtime reports (gitignored)
```

Optional heavy ML packages (FlagEmbedding or sentence-transformers for
BGE-M3) are NOT in `requirements.txt`. The alignment adapter loads them lazily
only when `EQUIRULE_USE_BGE_M3=1` is set. Without that flag it runs the
deterministic field-key fallback and labels every result
`lightweight-fallback`, never `bge-m3`.

### REST API (Phase 8)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Status, `z3_version`, `providers` booleans (`gemini`, `openai_compat`, `openai_compat_model`, `default_provider`), `bge_m3_available` (no keys) |
| GET | `/api/demo/mahapola` | Mahapola dataset + recomputed Z3 and simulation results |
| GET | `/api/policies/catalog` | Verified real public Sri Lankan policy documents (`source_type: real_public_document`) and separately labeled controlled mutation benchmarks |
| POST | `/api/ingest` | Multipart PDF/text file or JSON text -> Unicode pages + clauses |
| POST | `/api/extract` | Multi-provider structured extraction (`provider`: `auto`, `gemini`, `openai_compat`); `auto` falls back from Gemini 429/503 to the OpenAI-compatible endpoint; reports honest `provider_used`, `model_used`, `fallback_reason`; clean 503 when no provider is configured |
| POST | `/api/verify` | Z3 equivalence + counterexamples, optional profile simulation |
| POST | `/api/simulate` | Deterministic simulation over supplied profiles |
| POST | `/api/verify-and-save` | Verify (+ simulate) and persist an audit report |
| GET | `/api/reports` | List saved report summaries |
| GET | `/api/reports/{report_id}` | Fetch one saved audit report |
| GET | `/api/reports/{report_id}/export?format=json` | Download report JSON |

## 4. Data contracts (JSON, snake_case)

| Object | Producer | Consumer | Defined in |
| --- | --- | --- | --- |
| `PolicyVersion` | Extraction + review | Verifier, simulator, UI | `backend/app/rule_engine/schema.py` |
| `RuleSet` | Extraction + review | Verifier, simulator | `backend/app/rule_engine/schema.py` |
| `VerificationResult` | Z3 verifier | API, UI, report | `backend/app/rule_engine/verifier.py` |
| `SimulationResult` | Simulator | API, UI, report | `backend/app/rule_engine/simulator.py` |
| Alignment decisions | Alignment layer | UI, report | Phase 8 design |
| Review decisions | Human reviewer | Report generator | Phase 12 design |

`data/mahapola_poc.json` is the canonical PoC fixture. It contains the
baseline, two synthetic variants, the control, and the 36-profile grid.
`data/mahapola_poc_results.json` is generated by
`scripts/run_mahapola_poc.py`.

## 5. Verification pipeline detail (Phase 6, implemented)

```text
RuleSet A ----+
              +--> Z3 translation --> Int/Bool/Real constants + Bool formulas
RuleSet B ----+
    |                                       |
    |                                       v
    +--> field universe diff     Solver 1: A & !B   Solver 2: B & !A
    +--> type conflicts          sat -> witness      sat -> witness
    +--> textual rule diff       unsat                unsat
                                          \            /
                                      both unsat -> EQUIVALENT
```

- Missing/extra fields or type conflicts -> `INVALID` (solver not run).
- Declared domains are intersected and applied to both sides.
- Each SAT witness is re-checked with the deterministic evaluator before it
  is returned.

Details and Z3 translation rules: `docs/RULE_ENGINE_SPEC.md`.

## 6. Frontend architecture (planned, Phase 10-13)

- **App routes (Next.js App Router):** `/` (landing/demo), `/verify`
  (upload + pipeline), `/review` (human-in-the-loop), `/simulate`, `/report`.
- **Core components:** pipeline stepper, clause alignment view (React Flow),
  rule diff and verification cards, counterexample profile card, simulation
  charts (Recharts), review controls, audit report view.
- **API access:** one typed client module that calls the FastAPI backend
  (`CORS_ORIGINS=http://localhost:3000`).
- **State:** server state from the API; no policy logic in the frontend.
- **i18n:** English, Sinhala, Tamil dictionaries; every label comes from keys.

## 7. Security, privacy, and safety

- API keys only in `backend/.env`. Never sent to the frontend.
- CORS restricted to configured origins (`CORS_ORIGINS`).
- Uploads limited to demo/public documents; synthetic applicant data only.
- Every response and report includes a disclaimer: not legal advice, human
  review required.
- LLM prompts treat document text as data, not instructions.
- Audit trail: who approved each finding and when (human review layer).

## 8. Failure handling

| Failure | Behavior |
| --- | --- |
| Gemini returns invalid JSON | Reject, log, let user retry; never store as valid rule |
| Field missing in profile | `ProfileFieldError` with field name |
| Field universe differs | `INVALID` result with missing/extra field lists |
| Z3 returns unknown | `UNKNOWN` status, shown as not proven |
| BGE-M3 unavailable | Use cached alignment results; mark alignment as skipped |
| Solver witness fails re-check | `RuntimeError`; never show the witness |

## 9. Demo path (Golden path)

1. Load `data/mahapola_poc.json` (baseline + synthetic variants) and the
   Mahapola policy documents (English, Sinhala, Tamil).
2. Extract and align clauses.
3. Run Z3: show Variant A counterexample (`age = 24`) and Variant B
   counterexample (`income = 500000`), and Control `UNSAT` (equivalent).
4. Run the 36-profile simulation: 4 baseline eligible, 6 Variant A, 2 Variant
   B, 4 control; flipped profiles listed.
5. Reviewer approves findings.
6. Generate the audit report with simulated/verified labels and disclaimer.
