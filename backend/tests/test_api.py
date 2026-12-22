"""API and service tests for the EquiRule AI FastAPI backend (Phase 8).

All external AI calls are avoided: extraction is tested for the clean HTTP 503
path when GEMINI_API_KEY is unset, plus the pure JSON -> Rule IR parser with a
hand-written sample payload. No test claims a live Gemini or BGE-M3 run.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

import pytest
from fastapi.testclient import TestClient

from app.alignment import Clause, align_clauses, bge_m3_available
from app.config import Settings, parse_cors_origins
from app.extraction import (
    CanonicalField,
    ExtractionValidationError,
    GeminiNotConfiguredError,
    build_extraction_prompt,
    extract_policy_version,
    parse_extraction_response,
)
from app.ingestion import IngestionError, ingest_bytes, ingest_text
from app.main import create_app
from app.rule_engine.simulator import build_profiles, evaluate_profile

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "data" / "mahapola_poc.json"

SINHALA_TEXT = (
    "මහපොල ශිෂ්‍යාධාර 2026: අයදුම්කරුගේ වයස අවුරුදු 24 ට අඩු විය යුතුය. "
    "වාර්ෂික ආදායම රු. 500,000 ට වැඩි නොවිය යුතුය."
)
TAMIL_TEXT = (
    "2026 மகப்பொல உதவித்தொகை: விண்ணப்பிப்பவரின் வயது 24 ஆண்டுகளுக்கு குறைவாக "
    "இருக்க வேண்டும். ஆண்டு வருமானம் ரூ. 500,000 ஐ தாண்டக்கூடாது."
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def poc_payload() -> dict[str, Any]:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def versions_json(poc_payload: dict[str, Any]) -> dict[str, Any]:
    return poc_payload["versions"]


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        gemini_api_key=None,
        adaption_api_key=None,
        gemini_model="gemini-2.5-flash",
        cors_origins=("http://localhost:3000",),
        data_store_dir=tmp_path / "data_store",
    )


@pytest.fixture()
def client(settings: Settings):
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# Health and configuration
# ---------------------------------------------------------------------------


def test_health_returns_200_and_expected_fields(client: TestClient):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "equirule-ai-backend"
    assert isinstance(body["z3_version"], str) and body["z3_version"]
    assert body["gemini_configured"] is False
    assert isinstance(body["bge_m3_available"], bool)


def test_health_and_endpoints_never_leak_secret_keys(tmp_path: Path):
    gemini_secret = "test-gemini-secret-key-9f3a2c"
    adaption_secret = "test-adaption-secret-key-77b1"
    app = create_app(
        Settings(
            gemini_api_key=gemini_secret,
            adaption_api_key=adaption_secret,
            data_store_dir=tmp_path / "store",
        )
    )
    with TestClient(app) as test_client:
        health = test_client.get("/api/health")
        demo = test_client.get("/api/demo/mahapola")
        reports = test_client.get("/api/reports")
    assert health.status_code == 200
    assert health.json()["gemini_configured"] is True
    for response in (health, demo, reports):
        assert gemini_secret not in response.text
        assert adaption_secret not in response.text


def test_settings_repr_hides_secrets():
    settings = Settings(
        gemini_api_key="secret-gemini-xyz",
        adaption_api_key="secret-adaption-xyz",
    )
    rendered = repr(settings)
    assert "secret-gemini-xyz" not in rendered
    assert "secret-adaption-xyz" not in rendered


def test_parse_cors_origins():
    assert parse_cors_origins(None) == ("http://localhost:3000",)
    assert parse_cors_origins("") == ("http://localhost:3000",)
    assert parse_cors_origins(" , ") == ("http://localhost:3000",)
    assert parse_cors_origins(
        "http://localhost:3000, http://127.0.0.1:3000 "
    ) == ("http://localhost:3000", "http://127.0.0.1:3000")


# ---------------------------------------------------------------------------
# Demo data
# ---------------------------------------------------------------------------


def test_demo_mahapola_returns_verified_dataset(client: TestClient):
    response = client.get("/api/demo/mahapola")
    assert response.status_code == 200
    body = response.json()
    for key in ("baseline", "variant_a", "variant_b", "control"):
        assert key in body["versions"]
        assert body["versions"][key]["rule_set"]["rules"]
    assert body["versions"]["variant_a"]["is_synthetic"] is True
    assert body["versions"]["variant_b"]["is_synthetic"] is True
    assert body["versions"]["baseline"]["is_synthetic"] is False

    verification = body["verification"]
    assert verification["baseline_vs_variant_a"]["status"] == "NOT_EQUIVALENT"
    assert verification["baseline_vs_variant_b"]["status"] == "NOT_EQUIVALENT"
    assert verification["baseline_vs_control"]["status"] == "EQUIVALENT"
    assert verification["baseline_vs_control"]["equivalent"] is True

    simulation = body["simulation"]
    assert simulation["total_profiles"] == 36
    assert simulation["eligible_counts"] == {
        "baseline": 4,
        "variant_a": 6,
        "variant_b": 2,
        "control": 4,
    }
    assert "not legal advice" in body["disclaimer"].lower()


# ---------------------------------------------------------------------------
# Verify / simulate endpoints (exact Z3 PoC results)
# ---------------------------------------------------------------------------


def test_verify_variant_a_matches_z3_poc(client: TestClient, versions_json):
    response = client.post(
        "/api/verify",
        json={
            "version_a": versions_json["baseline"],
            "version_b": versions_json["variant_a"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    verification = body["verification"]
    assert verification["status"] == "NOT_EQUIVALENT"
    assert verification["equivalent"] is False
    assert verification["a_not_b_solver"] == "unsat"
    assert verification["b_not_a_solver"] == "sat"
    assert verification["missing_in_b"] == []
    assert verification["extra_in_b"] == []
    counterexamples = verification["counterexamples"]
    assert len(counterexamples) == 1
    witness = counterexamples[0]["witness"]
    assert counterexamples[0]["direction"] == "B_ONLY"
    assert witness["age"] == 24
    assert witness["annual_parental_income"] == 500000
    assert witness["previous_scholarship"] is False
    assert witness["currently_employed"] is False
    assert body["simulation"] is None
    assert "not legal advice" in body["disclaimer"].lower()


def test_verify_variant_b_matches_z3_poc(client: TestClient, versions_json):
    response = client.post(
        "/api/verify",
        json={
            "version_a": versions_json["baseline"],
            "version_b": versions_json["variant_b"],
        },
    )
    assert response.status_code == 200
    verification = response.json()["verification"]
    assert verification["status"] == "NOT_EQUIVALENT"
    assert verification["a_not_b_solver"] == "sat"
    assert verification["b_not_a_solver"] == "unsat"
    counterexamples = verification["counterexamples"]
    assert len(counterexamples) == 1
    witness = counterexamples[0]["witness"]
    assert counterexamples[0]["direction"] == "A_ONLY"
    assert witness["annual_parental_income"] == 500000
    assert witness["age"] < 24
    assert witness["age"] >= 16
    assert witness["previous_scholarship"] is False
    assert witness["currently_employed"] is False


def test_verify_control_is_equivalent(client: TestClient, versions_json):
    response = client.post(
        "/api/verify",
        json={
            "version_a": versions_json["baseline"],
            "version_b": versions_json["control"],
        },
    )
    assert response.status_code == 200
    verification = response.json()["verification"]
    assert verification["status"] == "EQUIVALENT"
    assert verification["equivalent"] is True
    assert verification["a_not_b_solver"] == "unsat"
    assert verification["b_not_a_solver"] == "unsat"
    assert verification["counterexamples"] == []


def test_verify_with_optional_simulation(
    client: TestClient, versions_json, poc_payload
):
    profiles = build_profiles(poc_payload["simulation_grid"])
    response = client.post(
        "/api/verify",
        json={
            "version_a": versions_json["baseline"],
            "version_b": versions_json["variant_a"],
            "simulation_profiles": profiles,
        },
    )
    assert response.status_code == 200
    simulation = response.json()["simulation"]
    assert simulation is not None
    assert simulation["total_profiles"] == 36
    assert simulation["eligible_counts"] == {"version_a": 4, "version_b": 6}
    assert simulation["flipped_counts"] == {"version_a": 0, "version_b": 2}


def test_simulate_returns_exact_counts(
    client: TestClient, versions_json, poc_payload
):
    profiles = build_profiles(poc_payload["simulation_grid"])
    response = client.post(
        "/api/simulate",
        json={
            "versions": versions_json,
            "profiles": profiles,
            "reference": "baseline",
        },
    )
    assert response.status_code == 200
    simulation = response.json()["simulation"]
    assert simulation["total_profiles"] == 36
    assert simulation["reference_version"] == "baseline"
    assert simulation["eligible_counts"] == {
        "baseline": 4,
        "variant_a": 6,
        "variant_b": 2,
        "control": 4,
    }
    assert simulation["flipped_counts"] == {
        "baseline": 0,
        "variant_a": 2,
        "variant_b": 2,
        "control": 0,
    }
    assert simulation["any_flip_profile_count"] == 4
    flips_a = {
        (
            item["profile"]["age"],
            item["profile"]["annual_parental_income"],
            item["profile"]["previous_scholarship"],
            item["profile"]["currently_employed"],
        )
        for item in simulation["flipped_profiles"]["variant_a"]
    }
    assert flips_a == {(24, 450000, False, False), (24, 500000, False, False)}


def test_simulate_unknown_reference_returns_422(client: TestClient, versions_json):
    response = client.post(
        "/api/simulate",
        json={
            "versions": versions_json,
            "profiles": [
                {
                    "age": 22,
                    "annual_parental_income": 450000,
                    "previous_scholarship": False,
                    "currently_employed": False,
                }
            ],
            "reference": "missing_version",
        },
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Ingest (Unicode UTF-8 handling)
# ---------------------------------------------------------------------------


def test_ingest_json_preserves_sinhala_and_tamil(client: TestClient):
    for language, text in (("si", SINHALA_TEXT), ("ta", TAMIL_TEXT)):
        response = client.post(
            "/api/ingest",
            json={
                "text": text,
                "source_name": f"notice_{language}.txt",
                "language": language,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["language"] == language
        assert body["content_type"] == "text"
        assert body["text"] == text
        assert body["total_chars"] == len(text)
        assert body["page_count"] == 1
        # Clause splitting is heuristic (splits after '.', ':', ';'); the
        # important guarantee is that no Unicode character is lost.
        assert len(body["clauses"]) >= 2
        assert any("24" in clause for clause in body["clauses"])
        assert all(clause in text for clause in body["clauses"])
        # Raw response bytes are valid UTF-8 and contain the original script.
        assert text in response.content.decode("utf-8")


def test_ingest_multipart_text_file_keeps_utf8(client: TestClient):
    for language, text in (("si", SINHALA_TEXT), ("ta", TAMIL_TEXT)):
        response = client.post(
            "/api/ingest",
            files={
                "file": (
                    f"notice_{language}.txt",
                    text.encode("utf-8"),
                    "text/plain; charset=utf-8",
                )
            },
            data={"language": language},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["source_name"] == f"notice_{language}.txt"
        assert body["language"] == language
        assert body["text"] == text
        assert body["encoding"] == "utf-8"


def test_ingest_pdf_extracts_pages(client: TestClient):
    fitz = pytest.importorskip("fitz")
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Mahapola Scholarship 2026. Age must be below 24.")
    pdf_bytes = document.tobytes()
    document.close()

    response = client.post(
        "/api/ingest",
        files={"file": ("notice_en.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["content_type"] == "pdf"
    assert body["page_count"] == 1
    assert "Mahapola Scholarship 2026" in body["text"]
    assert "Age must be below 24" in body["text"]
    assert len(body["clauses"]) == 2


def test_ingest_rejects_bad_inputs(client: TestClient):
    unsupported = client.post(
        "/api/ingest", content=b"hello", headers={"Content-Type": "text/plain"}
    )
    assert unsupported.status_code == 415

    invalid_utf8 = client.post(
        "/api/ingest",
        files={"file": ("bad.txt", b"\xff\xfe\x00bad", "text/plain")},
    )
    assert invalid_utf8.status_code == 422

    missing_file = client.post(
        "/api/ingest",
        files={"other": ("notice.txt", b"hello", "text/plain")},
    )
    assert missing_file.status_code == 422

    empty = client.post("/api/ingest", json={"text": "   "})
    assert empty.status_code == 422


def test_ingest_helpers_raise_on_bad_bytes():
    with pytest.raises(IngestionError):
        ingest_bytes(b"")
    with pytest.raises(IngestionError):
        ingest_bytes(b"\xff\xfe", filename="bad.txt")
    with pytest.raises(IngestionError):
        ingest_text("   ")


# ---------------------------------------------------------------------------
# Extract (clean 503 without GEMINI_API_KEY; no fake data)
# ---------------------------------------------------------------------------


def test_extract_returns_clean_503_without_gemini_key(client: TestClient):
    response = client.post(
        "/api/extract",
        json={
            "text": "Applicants must be under 24 years of age and not employed.",
            "language": "en",
            "version_label": "Mahapola EN",
        },
    )
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["error"] == "gemini_not_configured"
    assert "GEMINI_API_KEY" in detail["message"]
    # No fabricated rule set is returned.
    assert "version" not in response.json()


def test_extract_service_raises_not_configured(settings: Settings):
    with pytest.raises(GeminiNotConfiguredError):
        extract_policy_version(
            "Applicants must be under 24 years of age.",
            language="en",
            version_label="Mahapola EN",
            settings=settings,
        )


def test_extract_rejects_invalid_request_before_auth(client: TestClient):
    response = client.post(
        "/api/extract",
        json={
            "text": "Applicants must be under 24 years of age.",
            "language": "fr",
            "version_label": "Mahapola FR",
        },
    )
    assert response.status_code == 422


def test_parse_extraction_response_builds_valid_rule_ir():
    """Hand-written sample JSON exercises the parser; this is not a Gemini run."""
    source_text = "Applicants must be under 24 years of age. Annual parental income must not exceed LKR 500,000."
    sample = {
        "fields": [
            {
                "name": "age",
                "type": "integer",
                "unit": "years",
                "description": "Applicant age in completed years",
                "domain_min": 16,
                "domain_max": 60,
            },
            {
                "name": "annual_parental_income",
                "type": "integer",
                "unit": "LKR",
                "description": "Annual parental income",
                "domain_min": 0,
                "domain_max": 10000000,
            },
        ],
        "rules": [
            {
                "logic": "atomic",
                "field": "age",
                "op": "<",
                "value": 24,
                "source_quote": "Applicants must be under 24 years of age.",
                "confidence": 0.95,
                "extraction_notes": "strict age bound",
            },
            {
                "logic": "atomic",
                "field": "annual_parental_income",
                "op": "<=",
                "value": 500000,
                "source_quote": "Annual parental income must not exceed LKR 500,000.",
                "confidence": 0.9,
            },
        ],
        "exceptions": [],
        "notes": ["Sample payload for parser test"],
    }
    raw = "```json\n" + json.dumps(sample) + "\n```"
    result = parse_extraction_response(
        raw,
        source_text=source_text,
        language="en",
        version_label="Mahapola EN (sample)",
        model="test-model",
    )
    assert result.extraction_method == "gemini-structured-json"
    assert result.version.version_id == "extracted-mahapola-en-sample"
    assert result.version.metadata["extraction"]["human_review_required"] is True
    assert len(result.evidence) == 2
    assert result.evidence[0].field == "age"
    assert result.evidence[0].confidence == 0.95
    assert result.notes == ["Sample payload for parser test"]
    rule_set = result.version.rule_set
    assert evaluate_profile(
        rule_set,
        {"age": 23, "annual_parental_income": 500000},
    ) is True
    assert evaluate_profile(
        rule_set,
        {"age": 24, "annual_parental_income": 400000},
    ) is False
    assert evaluate_profile(
        rule_set,
        {"age": 22, "annual_parental_income": 500001},
    ) is False


def test_parse_extraction_flags_non_verbatim_quote_and_bad_json():
    source_text = "Applicants must be under 24 years of age."
    payload = json.dumps(
        {
            "fields": [{"name": "age", "type": "integer"}],
            "rules": [
                {
                    "logic": "atomic",
                    "field": "age",
                    "op": "<",
                    "value": 24,
                    "source_quote": "Age shall be at most twenty-four.",
                    "confidence": 0.8,
                }
            ],
        }
    )
    result = parse_extraction_response(
        payload,
        source_text=source_text,
        language="en",
        version_label="Quote check",
        model="test-model",
    )
    assert any("not found verbatim" in note for note in result.notes)

    with pytest.raises(ExtractionValidationError):
        parse_extraction_response(
            "not json at all",
            source_text=source_text,
            language="en",
            version_label="Bad JSON",
            model="test-model",
        )


def _int_field_sample(value: object) -> str:
    return json.dumps(
        {
            "fields": [
                {
                    "name": "annual_parental_income",
                    "type": "integer",
                    "unit": "LKR",
                    "domain_min": 0,
                    "domain_max": 10000000,
                }
            ],
            "rules": [
                {
                    "logic": "atomic",
                    "field": "annual_parental_income",
                    "op": "<=",
                    "value": value,
                    "source_quote": "Annual parental income must not exceed LKR 500,000.",
                }
            ],
        }
    )


def test_extraction_normalizes_whole_number_float_for_integer_field():
    source_text = "Annual parental income must not exceed LKR 500,000."
    result = parse_extraction_response(
        _int_field_sample(500000.0),
        source_text=source_text,
        language="si",
        version_label="SI float sample",
        model="test-model",
    )
    rule = result.version.rule_set.rules[0]
    assert rule.value == 500000
    assert isinstance(rule.value, int)
    assert result.evidence[0].value == 500000
    assert any("Normalized whole-number float" in note for note in result.notes)


def test_extraction_rejects_fractional_value_for_integer_field():
    with pytest.raises(ExtractionValidationError) as excinfo:
        parse_extraction_response(
            _int_field_sample(500000.5),
            source_text="Annual parental income must not exceed LKR 500,000.",
            language="si",
            version_label="SI fractional sample",
            model="test-model",
        )
    assert "does not match type 'integer'" in str(excinfo.value)


def test_extraction_prompt_includes_canonical_fields():
    canonical = [
        CanonicalField(name="annual_parental_income", type="integer", unit="LKR"),
        CanonicalField(name="previous_mahapola_scholarship", type="boolean"),
    ]
    prompt = build_extraction_prompt(
        "ප්‍රතිපත්ති පෙළ", "si", "Version B", canonical
    )
    assert "SHARED SCHEMA (from the source version)" in prompt
    assert "annual_parental_income: integer (unit: LKR)" in prompt
    assert "previous_mahapola_scholarship: boolean" in prompt
    assert "Do not rename or restyle them" in prompt
    assert "genuinely new" in prompt

    without = build_extraction_prompt("text", "si", "Version B")
    assert "SHARED SCHEMA" not in without


def test_extract_endpoint_validates_canonical_fields_payload(client: TestClient):
    bad = client.post(
        "/api/extract",
        json={
            "text": "Some policy text",
            "language": "si",
            "version_label": "Bad canonical field",
            "canonical_fields": [{"name": "age", "type": "number"}],
        },
    )
    assert bad.status_code == 422

    extra = client.post(
        "/api/extract",
        json={
            "text": "Some policy text",
            "language": "si",
            "version_label": "Extra canonical key",
            "canonical_fields": [{"name": "age", "type": "integer", "nope": 1}],
        },
    )
    assert extra.status_code == 422


def test_extract_endpoint_accepts_canonical_fields_shape(client: TestClient):
    response = client.post(
        "/api/extract",
        json={
            "text": "Some policy text",
            "language": "ta",
            "version_label": "Canonical shape",
            "canonical_fields": [
                {"name": "age", "type": "integer", "unit": "years"},
            ],
        },
    )
    # The test client has no GEMINI_API_KEY, so the request validates then stops
    # at the honest 503 path. No Gemini call is made here.
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "gemini_not_configured"


# ---------------------------------------------------------------------------
# Reports round-trip
# ---------------------------------------------------------------------------


def test_verify_and_save_then_reports_round_trip(
    client: TestClient, versions_json, poc_payload, tmp_path: Path
):
    profiles = build_profiles(poc_payload["simulation_grid"])
    saved = client.post(
        "/api/verify-and-save",
        json={
            "version_a": versions_json["baseline"],
            "version_b": versions_json["variant_a"],
            "simulation_profiles": profiles,
            "title": "Baseline vs Variant A (test)",
        },
    )
    assert saved.status_code == 200
    saved_body = saved.json()
    report_id = saved_body["report_id"]
    assert report_id.startswith("rpt_")
    report = saved_body["report"]
    assert report["verification"]["status"] == "NOT_EQUIVALENT"
    assert report["simulation"]["flipped_counts"]["version_b"] == 2
    assert "not legal advice" in report["disclaimer"].lower()
    assert report["title"] == "Baseline vs Variant A (test)"

    listing = client.get("/api/reports")
    assert listing.status_code == 200
    listing_body = listing.json()
    assert listing_body["count"] >= 1
    ids = [item["report_id"] for item in listing_body["reports"]]
    assert report_id in ids
    assert "not legal advice" in listing_body["disclaimer"].lower()

    fetched = client.get(f"/api/reports/{report_id}")
    assert fetched.status_code == 200
    fetched_body = fetched.json()
    assert fetched_body["report_id"] == report_id
    witness = fetched_body["verification"]["counterexamples"][0]["witness"]
    assert witness["age"] == 24

    exported = client.get(
        f"/api/reports/{report_id}/export", params={"format": "json"}
    )
    assert exported.status_code == 200
    disposition = exported.headers["content-disposition"]
    assert "attachment" in disposition
    assert f"{report_id}.json" in disposition
    exported_body = json.loads(exported.content.decode("utf-8"))
    assert exported_body["report_id"] == report_id
    assert exported_body["disclaimer"] == fetched_body["disclaimer"]

    # Stored under the injected temporary data store, not the repo.
    stored_path = tmp_path / "data_store" / "reports" / f"{report_id}.json"
    assert stored_path.is_file()
    stored = json.loads(stored_path.read_text(encoding="utf-8"))
    assert stored["report_id"] == report_id


def test_report_lookup_errors(client: TestClient, versions_json):
    missing = client.get("/api/reports/rpt_does_not_exist")
    assert missing.status_code == 404

    unsafe = client.get("/api/reports/bad id!")
    assert unsafe.status_code == 404

    saved = client.post(
        "/api/verify-and-save",
        json={
            "version_a": versions_json["baseline"],
            "version_b": versions_json["control"],
        },
    )
    report_id = saved.json()["report_id"]
    assert saved.json()["report"]["simulation"] is None

    bad_format = client.get(
        f"/api/reports/{report_id}/export", params={"format": "pdf"}
    )
    assert bad_format.status_code == 400


# ---------------------------------------------------------------------------
# Alignment fallback honesty
# ---------------------------------------------------------------------------


def test_bge_m3_unavailable_by_default(monkeypatch):
    monkeypatch.delenv("EQUIRULE_USE_BGE_M3", raising=False)
    assert bge_m3_available() is False


def test_alignment_fallback_is_never_labelled_bge_m3(monkeypatch):
    monkeypatch.delenv("EQUIRULE_USE_BGE_M3", raising=False)
    source = [
        Clause(
            clause_id="si-1",
            text="අයදුම්කරුගේ වයස අවුරුදු 24 ට අඩු විය යුතුය",
            language="si",
            field="age",
        ),
        Clause(
            clause_id="si-2",
            text="වාර්ෂික ආදායම රු. 500,000 ට වැඩි නොවිය යුතුය",
            language="si",
            field="annual_parental_income",
        ),
    ]
    target = [
        Clause(
            clause_id="en-1",
            text="The applicant must be under 24 years of age",
            language="en",
            field="age",
        ),
        Clause(
            clause_id="en-2",
            text="Annual income must not exceed LKR 500,000",
            language="en",
            field="annual_parental_income",
        ),
    ]
    result = align_clauses(source, target)
    assert result.bge_m3_available is False
    assert result.method_used == "lightweight-fallback"
    assert result.encoder_name is None
    assert {match.method for match in result.matches} == {"field-key"}
    assert all(match.aligned for match in result.matches)
    assert all("bge-m3" not in match.method for match in result.matches)
    mapping = {
        match.source_clause.clause_id: match.target_clause.clause_id
        for match in result.matches
    }
    assert mapping == {"si-1": "en-1", "si-2": "en-2"}
    assert result.unmatched_source == []
    assert result.unmatched_target == []
    assert any("not embedding-based" in note for note in result.notes)


class _FakeEncoder:
    """Deterministic toy encoder for tests (not a real embedding model)."""

    name = "fake-encoder"

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            if "24" in text or "වයස" in text:
                vectors.append([1.0, 0.0])
            else:
                vectors.append([0.0, 1.0])
        return vectors


def test_alignment_uses_injected_encoder_and_reports_its_name():
    source = [
        Clause(clause_id="s1", text="වයස අවුරුදු 24", language="si"),
        Clause(clause_id="s2", text="ආදායම 500000", language="si"),
    ]
    target = [
        Clause(clause_id="t1", text="age below 24", language="en"),
        Clause(clause_id="t2", text="income 500000", language="en"),
    ]
    result = align_clauses(source, target, encoder=_FakeEncoder(), threshold=0.9)
    assert result.method_used == "fake-encoder"
    assert result.method_used != "bge-m3"
    assert result.encoder_name == "fake-encoder"
    assert all(match.method == "fake-encoder" for match in result.matches)
    mapping = {
        match.source_clause.clause_id: match.target_clause.clause_id
        for match in result.matches
    }
    assert mapping == {"s1": "t1", "s2": "t2"}


def test_align_endpoint_reports_lightweight_fallback_honestly(
    client: TestClient, monkeypatch
):
    monkeypatch.delenv("EQUIRULE_USE_BGE_M3", raising=False)
    response = client.post(
        "/api/align",
        json={
            "source_clauses": [
                {
                    "clause_id": "si-1",
                    "text": "අයදුම්කරුගේ වයස අවුරුදු 24 ට අඩු විය යුතුය",
                    "language": "si",
                    "field": "age",
                },
                {
                    "clause_id": "si-2",
                    "text": "වාර්ෂික ආදායම රු. 500,000 ට වැඩි නොවිය යුතුය",
                    "language": "si",
                    "field": "annual_parental_income",
                },
            ],
            "target_clauses": [
                {
                    "clause_id": "en-1",
                    "text": "Applicants must be below 24 years of age",
                    "language": "en",
                    "field": "age",
                },
                {
                    "clause_id": "en-2",
                    "text": "Annual parental income must not exceed LKR 500,000",
                    "language": "en",
                    "field": "annual_parental_income",
                },
            ],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["method_used"] == "lightweight-fallback"
    assert body["bge_m3_available"] is False
    assert body["encoder_name"] is None
    assert {match["method"] for match in body["matches"]} == {"field-key"}
    assert all(match["aligned"] is True for match in body["matches"])
    mapping = {
        match["source_clause"]["clause_id"]: match["target_clause"]["clause_id"]
        for match in body["matches"]
    }
    assert mapping == {"si-1": "en-1", "si-2": "en-2"}
    assert body["unmatched_source"] == []
    assert body["unmatched_target"] == []
    assert any("not embedding-based" in note for note in body["notes"])
    # The fallback is never labelled as BGE-M3.
    assert "bge-m3" not in body["method_used"].lower()
    # Sinhala UTF-8 text round-trips intact.
    assert "වයස" in response.content.decode("utf-8")


def test_align_endpoint_marks_ordinal_suggestions_for_review(
    client: TestClient, monkeypatch
):
    monkeypatch.delenv("EQUIRULE_USE_BGE_M3", raising=False)
    response = client.post(
        "/api/align",
        json={
            "source_clauses": [
                {"clause_id": "a1", "text": "පළමු වගන්තිය"},
                {"clause_id": "a2", "text": "දෙවන වගන්තිය"},
            ],
            "target_clauses": [
                {"clause_id": "b1", "text": "first clause"},
                {"clause_id": "b2", "text": "second clause"},
            ],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["method_used"] == "lightweight-fallback"
    assert len(body["matches"]) == 2
    assert all(match["aligned"] is False for match in body["matches"])
    assert {match["method"] for match in body["matches"]} == {"ordinal-position"}
    assert any("require human review" in note for note in body["notes"])


def test_align_endpoint_reports_unmatched_clauses(client: TestClient, monkeypatch):
    monkeypatch.delenv("EQUIRULE_USE_BGE_M3", raising=False)
    response = client.post(
        "/api/align",
        json={
            "source_clauses": [
                {"clause_id": "s1", "text": "age below 24", "field": "age"},
                {"clause_id": "s2", "text": "district must be Colombo", "field": "district"},
            ],
            "target_clauses": [
                {"clause_id": "t1", "text": "age below 24", "field": "age"},
            ],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert [match["source_clause"]["clause_id"] for match in body["matches"]] == ["s1"]
    assert [clause["clause_id"] for clause in body["unmatched_source"]] == ["s2"]
    assert body["unmatched_target"] == []


def test_align_endpoint_rejects_invalid_payloads(client: TestClient):
    empty_source = client.post(
        "/api/align",
        json={
            "source_clauses": [],
            "target_clauses": [{"clause_id": "t1", "text": "clause"}],
        },
    )
    assert empty_source.status_code == 422

    empty_target = client.post(
        "/api/align",
        json={
            "source_clauses": [{"clause_id": "s1", "text": "clause"}],
            "target_clauses": [],
        },
    )
    assert empty_target.status_code == 422

    extra_field = client.post(
        "/api/align",
        json={
            "source_clauses": [{"clause_id": "s1", "text": "clause"}],
            "target_clauses": [{"clause_id": "t1", "text": "clause"}],
            "unexpected": True,
        },
    )
    assert extra_field.status_code == 422

    missing_text = client.post(
        "/api/align",
        json={
            "source_clauses": [{"clause_id": "s1"}],
            "target_clauses": [{"clause_id": "t1", "text": "clause"}],
        },
    )
    assert missing_text.status_code == 422


def test_alignment_ordinal_suggestions_need_review(monkeypatch):
    monkeypatch.delenv("EQUIRULE_USE_BGE_M3", raising=False)
    source = [Clause(clause_id="s1", text="first clause"), Clause(clause_id="s2", text="second clause")]
    target = [Clause(clause_id="t1", text="pehla clause"), Clause(clause_id="t2", text="doosra clause")]
    result = align_clauses(source, target)
    assert result.method_used == "lightweight-fallback"
    assert len(result.matches) == 2
    assert all(match.aligned is False for match in result.matches)
    assert {match.method for match in result.matches} == {"ordinal-position"}
    assert any("require human review" in note for note in result.notes)
    assert result.unmatched_source == []
    assert result.unmatched_target == []
