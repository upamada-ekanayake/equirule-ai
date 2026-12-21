# EquiRule AI - Product Requirements Document (PRD)

**Tagline:** Same Rules. Every Language. Equal Outcomes.

**Event:** ForgeHacks December 2026, AI for Social Good track.

**Status:** MVP for demo. Deadline: December 27, 2026, 10:30 PM IST.

## 1. Problem

Citizens in Sri Lanka read the same public policy in English, Sinhala, or
Tamil. In practice, the versions often say slightly different things:
a strict `<` becomes an inclusive `<=`, a deadline shifts, a negation is
dropped, or a condition from the English version is missing in the Tamil
version. These differences are hard to spot by eye. A small wording change
can silently include or exclude thousands of applicants.

There is no lightweight tool that:

1. Extracts rules from policy documents in all three languages.
2. Checks whether the versions mean the same thing.
3. Shows a concrete applicant who gets a different outcome.
4. Keeps a human in control of the final decision.

## 2. Target users

| User | Need | What EquiRule AI gives |
| --- | --- | --- |
| Policy officers and ministries | Know if published language versions are consistent | Cross-lingual consistency report with counterexamples |
| University and scholarship administrators | Check eligibility notices before release | Rule diff and applicant outcome simulation |
| Legal aid and civil society groups | Find clauses that exclude people unfairly | Concrete affected profiles and audit trail |
| Applicants and students (viewer role) | Understand published conditions | Readable rule view (not legal advice) |

## 3. Core value proposition

1. **Multilingual rule extraction** from PDFs/notices using Gemini structured
   JSON.
2. **Cross-lingual clause alignment** using BGE-M3 multilignual embeddings
   (citation: arXiv:2608.12820, Recall@15 96.2% SI-EN / 95.6% TA-16). The
   claim is cited from the project brief; the project does not claim it as its
   own measurement.
3. **Formal verification** with Z3 SMT solver: prove two rule sets equivalent
   or produce a concrete counterexample profile.
4. **Applicant outcome simulation** over synthetic profiles: counts and
   flipped profiles.
5. **Human-in-the-loop verification**: every extracted rule and verified
   result is reviewed and accepted or rejected by a human before it appears
   in an audit report.

## 4. MVP scope (demo-critical)

| Area | In MVP | Notes |
| --- | --- | --- |
| Languages | English, Sinhala, Tamil | Document and UI |
| Ingestion | PDF via PyMuPDF, plus plain text/JSON | No scanned OCR beyond PyMuPDF text |
| Extraction | Gemini API structured JSON -> Rule IR | Human review of extracted clauses |
| Alignment | BGE-M3 clause-to-clause pairing across languages | Recall claim cited, not measured |
| Rule IR | Numeric comparisons, inclusive/exclusive bounds, dates, booleans, negation, AND/OR, exceptions | See `docs/RULE_ENGINE_SPEC.md` |
| Verification | Z3 exact equivalence, missing/extra rule detection, counterexample witnesses | Proven in Phase 6 PoC |
| Simulation | Deterministic rule evaluation over profiles, counts, flipped profiles | Proven in Phase 6 PoC |
| Human review | Accept, reject, edit rule; status per clause and per check | Lightweight queue |
| Audit report | Exportable report of checks, counterexamples, simulation summary, disclaimer | Not legal advice |
| Backend | FastAPI, Pydantic, SQLite/JSON persistence | MVP only |
| Frontend | Next.js, Tailwind, shadcn/ui, Recharts, React Flow | Demo flow focused |

## 5. Core user flow

1. User uploads two policy versions (for example English and Tamil), or loads
   the demo SLLC Mahapola Scholarship 2026 policy set.
2. Backend extracts clauses and Rule IR from each version with Gemini.
3. BGE-M3 aligns clauses across languages.
4. User reviews and confirms extracted rules (human-in-the-loop).
5. Z3 verifies equivalence between versions and lists counterexamples.
6. User runs the outcome simulator over a synthetic applicant grid.
7. UI shows: rule comparison, counterexample profiles, outcome charts, and
   flipped profile details.
8. User approves the report. EquiRule AI produces an audit report that marks
   each finding as verified by Z3, simulated, or pending review, and states
   that it is not legal advice.

## 6. Success criteria for the demo

MVP-level, testable:

- Mahapola PoC: Baseline vs `age <= 24` -> NOT_EQUIVALENT, witness `age = 24`.
- Mahapola PoC: Baseline vs `income < 500000` -> NOT_EQUIVALENT, witness
  `income = 500000`.
- Mahapola PoC: Baseline vs `age <= 23` -> EQUIVALENT (UNSAT) over integer age.
- Simulation over 36 synthetic profiles: baseline 4, Variant A 6, Variant B 2,
  control 4 eligible; 2 + 2 flipped profiles.
- End-to-end: upload -> extract -> align -> verify -> simulate -> review ->
  report, in one live demo run.
- All counts and marker outputs shown as simulated, not measured real-world
  impact.

## 7. Non-goals (MVP)

- Not a legal advice service. No authoritative eligibility decision.
- Not a production e-governance system. No user accounts, roles, or SSO.
- Not a full OCR pipeline for scanned Sinhala/Tamil documents.
- Not a general natural-language theorem prover. Only the Rule IR subset in
  `docs/RULE_ENGINE_SPEC.md` is formally verified.
- Not real applicant data. All profiles are synthetic.
- No mobile app, no public deployment, no analytics in MVP.
- No automatic correction of policy text.
- No training or fine-tuning of BGE-M3 in MVP. Optional Adaption Labs model is
  a comparison only if time permits.

## 8. Key risks and mitigations

| Risk | Mitigation |
| --- | --- |
| LLM extracts wrong rules | Schema validation, human review, low temperature, structured JSON |
| Z3 result misread as legal verdict | Disclaimer, language "eligible under Rule IR", "not legal advice" |
| Mixed synthetic and real content | `is_synthetic` flags and labels in all data and UI |
| Demo time pressure | Deterministic rule engine works offline; LLM only in extraction |
| BGE-M3 / torch heavy for demo | Optional local embedding step; cached alignment results |

## 9. Data and privacy

- No real applicant data. Synthetic profiles only.
- Uploaded documents are demo/public policy documents. Do not upload private
  or personal documents during development.
- API keys live in `backend/.env` only. Never commit them.
