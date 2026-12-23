"""QA edge-case, security, dataset-integrity and deploy-readiness tests.

Covers the pre-deployment audit:
- report id validation and path-traversal rejection,
- CORS multi-origin parsing and middleware behaviour,
- health endpoint secret safety,
- Rule IR / Z3 edge cases (empty rules, self-contradiction, disjoint domains,
  bool-as-int, NaN/Infinity, large integers, real/Fraction witnesses, nested
  logical operators and exceptions),
- ingestion edge cases (empty, image-only, corrupt, encrypted, oversized,
  whitespace, Sinhala/Tamil UTF-8),
- extraction resilience (Gemini 429/503 mapping, canonical field validation),
- simulation errors returning 422 (never 500),
- Adaption dataset integrity and repo JSON consistency,
- frontend hardcoded-URL scan.

No live Gemini or embedding call is made in this module.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import math
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings, parse_cors_origins
from app.extraction import (
    ExtractionError,
    GeminiUnavailableError,
    _gemini_error_to_extraction_error,
)
from app.ingestion import IngestionError, ingest_bytes
from app.main import create_app
from app.rule_engine.schema import (
    FieldDomain,
    FieldType,
    PolicyVersion,
    RuleSet,
    coerce_value,
)
from app.rule_engine.simulator import ProfileFieldError, evaluate_profile, simulate
from app.rule_engine.verifier import EquivalenceStatus, verify_equivalence
from app.storage import is_valid_report_id

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
FRONTEND_SRC = PROJECT_ROOT / "frontend" / "src"

SINHALA_TEXT = (
    "මහපොල ශිෂ්‍යාධාර 2026: අයදුම්කරුගේ වයස අවුරුදු 24 ට අඩු විය යුතුය. "
    "වාර්ෂික ආදායම රු. 500,000 ට වැඩි නොවිය යුතුය."
)
TAMIL_TEXT = (
    "2026 மகப்பொல உதவித்தொகை: விண்ணப்பிப்பவரின் வயது 24 ஆண்டுகளுக்கு குறைவாக "
    "இருக்க வேண்டும். ஆண்டு வருமானம் ரூ. 500,000 ஐ தாண்டக்கூடாது."
)


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def poc_payload() -> dict[str, Any]:
    return json.loads((DATA_DIR / "mahapola_poc.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def versions_json(poc_payload: dict[str, Any]) -> dict[str, Any]:
    return poc_payload["versions"]


def _make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "gemini_api_key": None,
        "adaption_api_key": None,
        "gemini_model": "test-model",
        "cors_origins": ("http://localhost:3000",),
        "data_store_dir": tmp_path / "data_store",
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture()
def client(tmp_path: Path):
    with TestClient(create_app(_make_settings(tmp_path))) as test_client:
        yield test_client


def _atom(field: str, op: str, value: Any) -> dict[str, Any]:
    return {"kind": "atomic", "field": field, "op": op, "value": value}


def _logical(op: str, *operands: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "logical", "op": op, "operands": list(operands)}


def _policy_version(
    version_id: str = "v",
    fields: dict[str, dict[str, Any]] | None = None,
    rules: list[dict[str, Any]] | None = None,
    exceptions: list[dict[str, Any]] | None = None,
) -> PolicyVersion:
    return PolicyVersion.model_validate(
        {
            "version_id": version_id,
            "label": version_id,
            "rule_set": {
                "fields": fields or {},
                "rules": rules or [],
                "exceptions": exceptions or [],
            },
        }
    )


def _int_field(name: str = "age", **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": name, "type": "integer"}
    payload.update(extra)
    return payload


def _real_field(name: str = "income", **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": name, "type": "real"}
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# 1. Report id security / path traversal
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        ".",
        "..",
        "../secret",
        "..\\secret",
        "a/b",
        "a\\b",
        "a\x00b",
        "abc\n",
        "-leading-dash",
        "bad id",
        "bad!id",
        "a" * 65,
        "..%2F..%2F.env",
    ],
)
def test_invalid_report_ids_are_rejected(bad_id: str):
    assert is_valid_report_id(bad_id) is False


@pytest.mark.parametrize(
    "good_id",
    ["rpt_20260101T000000Z_deadbeef", "abc", "A1_b-2", "a" * 64],
)
def test_valid_report_ids_are_accepted(good_id: str):
    assert is_valid_report_id(good_id) is True


@pytest.mark.parametrize(
    "path",
    [
        "/api/reports/..%2F..%2Fbackend%2F.env",
        "/api/reports/..%2F..%2F.env",
        "/api/reports/%2e%2e%2f%2e%2e%2f.env",
        "/api/reports/..%5C..%5Cbackend%5C.env",
        "/api/reports/abc%00def",
        "/api/reports/..%2F..%2Fbackend%2F.env/export?format=json",
        "/api/reports/..%5C.env/export?format=json",
    ],
)
def test_report_routes_reject_path_traversal_cleanly(client: TestClient, path: str):
    response = client.get(path)
    assert response.status_code in (400, 404)
    assert response.status_code not in (200, 500)
    assert "GEMINI_API_KEY" not in response.text
    body = response.json()
    assert "detail" in body


def test_valid_but_missing_report_returns_404(client: TestClient):
    response = client.get("/api/reports/rpt_does_not_exist")
    assert response.status_code == 404
    assert response.json()["detail"] == "Report not found."


# ---------------------------------------------------------------------------
# 2. CORS multi-origin parsing and middleware
# ---------------------------------------------------------------------------


def test_parse_cors_origins_strips_trailing_slashes_and_dedupes():
    parsed = parse_cors_origins(
        "http://localhost:3000/ , https://equirule-ai.vercel.app/ , "
        "http://localhost:3000 , "
    )
    assert parsed == ("http://localhost:3000", "https://equirule-ai.vercel.app")


def test_cors_middleware_allows_each_configured_origin_and_denies_others(
    tmp_path: Path,
):
    origins = parse_cors_origins(
        "http://localhost:3000/, https://equirule-ai.vercel.app/"
    )
    with TestClient(
        create_app(_make_settings(tmp_path, cors_origins=origins))
    ) as test_client:
        for origin in origins:
            allowed = test_client.get(
                "/api/health", headers={"Origin": origin}
            )
            assert allowed.status_code == 200
            assert allowed.headers.get("access-control-allow-origin") == origin

        denied = test_client.get(
            "/api/health", headers={"Origin": "https://evil.example"}
        )
        assert denied.headers.get("access-control-allow-origin") is None


# ---------------------------------------------------------------------------
# 3. Health endpoint never leaks secrets
# ---------------------------------------------------------------------------


def test_health_never_leaks_secret_values(tmp_path: Path):
    settings = _make_settings(
        tmp_path,
        gemini_api_key="qa-gemini-secret-value",
        adaption_api_key="qa-adaption-secret-value",
    )
    with TestClient(create_app(settings)) as test_client:
        response = test_client.get("/api/health")
        assert response.status_code == 200
        assert "qa-gemini-secret-value" not in response.text
        assert "qa-adaption-secret-value" not in response.text
        body = response.json()
        assert set(body) == {
            "status",
            "service",
            "api_version",
            "z3_version",
            "gemini_configured",
            "gemini_model",
            "providers",
            "bge_m3_available",
            "persistence",
        }
        assert body["gemini_configured"] is True
        assert body["providers"] == {
            "gemini": True,
            "openai_compat": False,
            "openai_compat_model": None,
            "default_provider": "auto",
        }


# ---------------------------------------------------------------------------
# 4. Rule engine and Z3 edge cases
# ---------------------------------------------------------------------------


def test_bool_is_not_accepted_as_integer_or_real():
    for field_type in (FieldType.INTEGER, FieldType.REAL):
        for value in (True, False):
            with pytest.raises(ValueError):
                coerce_value(value, field_type)


def test_ruleset_rejects_bool_value_for_numeric_field():
    with pytest.raises(ValidationError):
        _policy_version(
            "bool_as_int",
            {"age": _int_field()},
            [_atom("age", "<=", True)],
        )
    with pytest.raises(ValidationError):
        _policy_version(
            "bool_as_real",
            {"income": _real_field()},
            [_atom("income", "<=", False)],
        )


def test_non_finite_real_values_are_rejected():
    for value in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            coerce_value(value, FieldType.REAL)
        with pytest.raises(ValidationError):
            _policy_version(
                "nan_rule",
                {"income": _real_field()},
                [_atom("income", "<=", value)],
            )
        with pytest.raises(ValidationError):
            FieldDomain(min=value, max=10)


def test_verify_endpoint_rejects_nan_json_with_422(client: TestClient):
    fields_a = {"income": _real_field()}
    version_a = {
        "version_id": "a",
        "label": "a",
        "rule_set": {
            "fields": fields_a,
            "rules": [_atom("income", "<=", float("nan"))],
            "exceptions": [],
        },
    }
    version_b = {
        "version_id": "b",
        "label": "b",
        "rule_set": {
            "fields": fields_a,
            "rules": [_atom("income", "<=", 500000.0)],
            "exceptions": [],
        },
    }
    raw = json.dumps(
        {"version_a": version_a, "version_b": version_b}, allow_nan=True
    )
    response = client.post(
        "/api/verify",
        content=raw,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.status_code != 500


def test_empty_rule_sets_are_equivalent():
    result = verify_equivalence(_policy_version("empty_a"), _policy_version("empty_b"))
    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True
    assert result.counterexamples == []


def test_empty_rule_set_vs_non_empty_rule_set_is_invalid_field_universe():
    empty = _policy_version("empty")
    restricted = _policy_version(
        "restricted", {"age": _int_field()}, [_atom("age", "<=", 24)]
    )
    result = verify_equivalence(empty, restricted)
    assert result.status is EquivalenceStatus.INVALID
    assert result.equivalent is False
    assert result.extra_in_b == ["age"]
    assert result.a_not_b_solver == "not_run"
    assert result.b_not_a_solver == "not_run"


def test_self_contradictory_ruleset_handles_cleanly():
    fields = {"age": _int_field()}
    contradictory = [_atom("age", "<", 20), _atom("age", ">", 30)]
    left = _policy_version("contra_a", fields, contradictory)
    right = _policy_version("contra_b", fields, contradictory)

    same = verify_equivalence(left, right)
    assert same.status is EquivalenceStatus.EQUIVALENT
    assert same.equivalent is True

    real_rule = _policy_version("age_le_24", fields, [_atom("age", "<=", 24)])
    different = verify_equivalence(left, real_rule)
    assert different.status is EquivalenceStatus.NOT_EQUIVALENT
    assert len(different.counterexamples) == 1
    witness = different.counterexamples[0].witness
    assert evaluate_profile(left.rule_set, witness) is False
    assert evaluate_profile(real_rule.rule_set, witness) is True


def test_disjoint_domains_return_invalid_not_an_exception():
    fields_a = {"age": _int_field(domain={"min": 16, "max": 20})}
    fields_b = {"age": _int_field(domain={"min": 25, "max": 30})}
    version_a = _policy_version("a", fields_a, [_atom("age", "<=", 24)])
    version_b = _policy_version("b", fields_b, [_atom("age", "<=", 24)])

    result = verify_equivalence(version_a, version_b)
    assert result.status is EquivalenceStatus.INVALID
    assert result.equivalent is False
    assert result.counterexamples == []
    assert result.a_not_b_solver == "not_run"
    assert result.b_not_a_solver == "not_run"
    assert any("disjoint declared domains" in note for note in result.notes)
    assert any("do not intersect" in note for note in result.notes)


def test_open_single_point_domain_is_treated_as_empty():
    fields_a = {
        "age": _int_field(
            domain={"min": 20, "max": 20, "min_inclusive": False, "max_inclusive": True}
        )
    }
    fields_b = {"age": _int_field(domain={"min": 20, "max": 20})}
    result = verify_equivalence(
        _policy_version("a", fields_a, [_atom("age", "==", 20)]),
        _policy_version("b", fields_b, [_atom("age", "==", 20)]),
    )
    assert result.status is EquivalenceStatus.INVALID
    assert any("disjoint declared domains" in note for note in result.notes)


def test_verify_endpoint_disjoint_domains_returns_200_invalid(client: TestClient):
    payload = {
        "version_a": {
            "version_id": "a",
            "label": "a",
            "rule_set": {
                "fields": {
                    "age": _int_field(domain={"min": 16, "max": 20}),
                },
                "rules": [_atom("age", "<=", 24)],
            },
        },
        "version_b": {
            "version_id": "b",
            "label": "b",
            "rule_set": {
                "fields": {
                    "age": _int_field(domain={"min": 25, "max": 30}),
                },
                "rules": [_atom("age", "<=", 24)],
            },
        },
    }
    response = client.post("/api/verify", json=payload)
    assert response.status_code == 200
    body = response.json()["verification"]
    assert body["status"] == "INVALID"
    assert any("do not intersect" in note for note in body["notes"])


def test_large_integer_boundary_witness_is_exact_int():
    large = 10**15
    fields = {"income": _int_field("income")}
    version_a = _policy_version("le", fields, [_atom("income", "<=", large)])
    version_b = _policy_version("lt", fields, [_atom("income", "<", large)])
    result = verify_equivalence(version_a, version_b)
    assert result.status is EquivalenceStatus.NOT_EQUIVALENT
    assert len(result.counterexamples) == 1
    witness = result.counterexamples[0].witness
    assert witness["income"] == large
    assert isinstance(witness["income"], int)
    json.dumps(witness)


def test_equal_and_not_equal_boundary_witness():
    fields = {"age": _int_field()}
    version_a = _policy_version("eq", fields, [_atom("age", "==", 24)])
    version_b = _policy_version("ne", fields, [_atom("age", "!=", 24)])
    result = verify_equivalence(version_a, version_b)
    assert result.status is EquivalenceStatus.NOT_EQUIVALENT
    assert len(result.counterexamples) == 2
    for counterexample in result.counterexamples:
        witness = counterexample.witness
        assert evaluate_profile(
            version_a.rule_set, witness
        ) is not evaluate_profile(version_b.rule_set, witness)


def test_de_morgan_nested_not_and_or_is_equivalent():
    fields = {"age": _int_field(), "income": _int_field("income")}
    version_a = _policy_version(
        "de_morgan_not",
        fields,
        [
            _logical(
                "NOT",
                _logical(
                    "AND",
                    _atom("age", "<", 24),
                    _atom("income", "<=", 500000),
                ),
            )
        ],
    )
    version_b = _policy_version(
        "de_morgan_or",
        fields,
        [_logical("OR", _atom("age", ">=", 24), _atom("income", ">", 500000))],
    )
    result = verify_equivalence(version_a, version_b)
    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True


def test_exception_matches_equivalent_positive_rule():
    fields = {"age": _int_field()}
    with_exception = _policy_version(
        "with_exception",
        fields,
        [_atom("age", "<", 24)],
        exceptions=[_atom("age", "<", 18)],
    )
    with_rule = _policy_version(
        "with_rule",
        fields,
        [_atom("age", "<", 24), _atom("age", ">=", 18)],
    )
    result = verify_equivalence(with_exception, with_rule)
    assert result.status is EquivalenceStatus.EQUIVALENT
    assert result.equivalent is True


def test_real_fractional_witness_is_json_safe_float():
    fields = {"income": _real_field()}
    version_a = _policy_version(
        "inside",
        fields,
        [_logical("AND", _atom("income", ">", 0), _atom("income", "<", 1))],
    )
    version_b = _policy_version(
        "outside",
        fields,
        [_logical("OR", _atom("income", "<=", 0), _atom("income", ">=", 1))],
    )
    result = verify_equivalence(version_a, version_b)
    assert result.status is EquivalenceStatus.NOT_EQUIVALENT
    assert len(result.counterexamples) == 2
    for counterexample in result.counterexamples:
        value = counterexample.witness["income"]
        assert isinstance(value, float)
        assert math.isfinite(value)
        json.dumps(counterexample.witness)


def test_simulation_rejects_missing_field_and_bool_as_int():
    rule_set = RuleSet.model_validate(
        {
            "fields": {"age": _int_field()},
            "rules": [_atom("age", "<=", 24)],
        }
    )
    with pytest.raises(ProfileFieldError):
        simulate({"v": rule_set}, [{"other": 1}], reference="v")
    with pytest.raises(ProfileFieldError):
        simulate({"v": rule_set}, [{"age": True}], reference="v")


def test_simulation_endpoint_errors_are_422_not_500(
    client: TestClient, versions_json: dict[str, Any]
):
    missing_field = client.post(
        "/api/simulate",
        json={
            "versions": {"baseline": versions_json["baseline"]},
            "profiles": [{"age": 23}],
        },
    )
    assert missing_field.status_code == 422
    assert "missing value for field" in missing_field.text.lower()

    bool_as_int = client.post(
        "/api/simulate",
        json={
            "versions": {"baseline": versions_json["baseline"]},
            "profiles": [
                {
                    "age": True,
                    "annual_parental_income": 500000,
                    "previous_scholarship": False,
                    "currently_employed": False,
                }
            ],
        },
    )
    assert bool_as_int.status_code == 422

    verify_with_bad_profile = client.post(
        "/api/verify",
        json={
            "version_a": versions_json["baseline"],
            "version_b": versions_json["variant_a"],
            "simulation_profiles": [{"age": 23}],
        },
    )
    assert verify_with_bad_profile.status_code == 422


# ---------------------------------------------------------------------------
# 5. Ingestion edge cases
# ---------------------------------------------------------------------------


def _image_only_pdf() -> bytes:
    import fitz

    document = fitz.open()
    document.new_page(width=200, height=200)
    data = document.tobytes()
    document.close()
    return data


def _text_pdf() -> bytes:
    import fitz

    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Applicants must be below 24 years of age.")
    data = document.tobytes()
    document.close()
    return data


def _encrypted_pdf() -> bytes:
    import fitz

    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Password protected policy text.")
    data = document.tobytes(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner-secret",
        user_pw="user-secret",
    )
    document.close()
    return data


def test_ingest_rejects_empty_pdf(client: TestClient):
    response = client.post(
        "/api/ingest",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 422
    assert "empty" in response.json()["detail"].lower()


def test_ingest_rejects_image_only_pdf_with_ocr_message(client: TestClient):
    pdf = _image_only_pdf()
    response = client.post(
        "/api/ingest",
        files={"file": ("scanned.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 422
    detail = response.json()["detail"].lower()
    assert "no extractable text" in detail
    assert "ocr" in detail


def test_ingest_rejects_corrupted_pdf_bytes(client: TestClient):
    for payload in (
        b"%PDF-1.4 this is not really a pdf",
        b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n",
    ):
        response = client.post(
            "/api/ingest",
            files={"file": ("broken.pdf", payload, "application/pdf")},
        )
        assert response.status_code == 422
        assert response.status_code != 500


def test_ingest_rejects_password_protected_pdf(client: TestClient):
    pdf = _encrypted_pdf()
    response = client.post(
        "/api/ingest",
        files={"file": ("locked.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 422
    assert "password-protected" in response.json()["detail"].lower()


def test_ingest_rejects_whitespace_text(client: TestClient):
    whitespace = client.post("/api/ingest", json={"text": "   \n\t  "})
    assert whitespace.status_code == 422
    assert "empty" in whitespace.json()["detail"].lower()

    empty = client.post("/api/ingest", json={"text": ""})
    assert empty.status_code == 422


def test_ingest_rejects_non_utf8_text_bytes(client: TestClient):
    response = client.post(
        "/api/ingest",
        files={"file": ("latin1.txt", b"\xff\xfe bad bytes \x80", "text/plain")},
    )
    assert response.status_code == 422
    assert "utf-8" in response.json()["detail"].lower()
    with pytest.raises(IngestionError):
        ingest_bytes(b"\xff\xfe bad bytes \x80", filename="latin1.txt")


def test_ingest_rejects_oversized_upload(client: TestClient):
    from app.ingestion import MAX_INGEST_BYTES

    big = b"a" * (MAX_INGEST_BYTES + 1)
    response = client.post(
        "/api/ingest",
        files={"file": ("big.txt", big, "text/plain")},
    )
    assert response.status_code == 422
    assert "too large" in response.json()["detail"].lower()


def test_ingest_accepts_utf8_sinhala_and_tamil_filenames_and_content(
    client: TestClient,
):
    sinhala = client.post(
        "/api/ingest",
        files={
            "file": (
                "නිවේදනය-2026.txt",
                SINHALA_TEXT.encode("utf-8-sig"),
                "text/plain",
            )
        },
    )
    assert sinhala.status_code == 200
    body = sinhala.json()
    assert body["total_chars"] == len(SINHALA_TEXT)
    assert body["text"] == SINHALA_TEXT
    assert body["clauses"]
    assert body["source_name"].endswith(".txt")

    tamil = client.post(
        "/api/ingest",
        files={
            "file": (
                "அறிவிப்பு-2026.txt",
                TAMIL_TEXT.encode("utf-8"),
                "text/plain",
            )
        },
    )
    assert tamil.status_code == 200
    assert tamil.json()["text"] == TAMIL_TEXT


def test_ingest_accepts_valid_text_pdf(client: TestClient):
    response = client.post(
        "/api/ingest",
        files={"file": ("notice.pdf", _text_pdf(), "application/pdf")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["content_type"] == "pdf"
    assert "below 24 years" in body["text"]


# ---------------------------------------------------------------------------
# 6. Extraction resilience
# ---------------------------------------------------------------------------


class _FakeGeminiError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        status: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def test_gemini_error_classifier_maps_429_and_503():
    secret = "qa-secret-key-123"
    limited = _gemini_error_to_extraction_error(
        _FakeGeminiError(f"429 RESOURCE_EXHAUSTED for {secret}", code=429), secret
    )
    assert isinstance(limited, GeminiUnavailableError)
    assert limited.http_status == 429
    assert limited.code == "gemini_rate_limited"
    assert secret not in str(limited)

    unavailable = _gemini_error_to_extraction_error(
        _FakeGeminiError("The service is UNAVAILABLE", code=503, status="UNAVAILABLE"),
        secret,
    )
    assert isinstance(unavailable, GeminiUnavailableError)
    assert unavailable.http_status == 503
    assert unavailable.code == "gemini_unavailable"

    overloaded = _gemini_error_to_extraction_error(
        RuntimeError("The model is overloaded right now"), secret
    )
    assert isinstance(overloaded, GeminiUnavailableError)
    assert overloaded.http_status == 503

    generic = _gemini_error_to_extraction_error(
        RuntimeError(f"unexpected failure with {secret}"), secret
    )
    assert type(generic) is ExtractionError
    assert "[redacted]" in str(generic)
    assert secret not in str(generic)


@pytest.mark.parametrize(
    ("http_status", "code", "message"),
    [
        (429, "gemini_rate_limited", "Gemini rate limit reached (HTTP 429)."),
        (503, "gemini_unavailable", "Gemini is temporarily unavailable (HTTP 503)."),
    ],
)
def test_extract_endpoint_returns_structured_transient_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    http_status: int,
    code: str,
    message: str,
):
    import app.extraction as extraction_module

    def fake_generate_json(**kwargs: Any) -> str:
        raise extraction_module.GeminiUnavailableError(
            message, http_status=http_status, code=code
        )

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    secret = "qa-secret-gemini-key"
    settings = _make_settings(tmp_path, gemini_api_key=secret)
    with TestClient(create_app(settings)) as test_client:
        response = test_client.post(
            "/api/extract",
            json={"text": "Policy text", "language": "en", "version_label": "QA"},
        )
        assert response.status_code == http_status
        detail = response.json()["detail"]
        assert detail["error"] == code
        assert secret not in response.text


def test_extract_endpoint_keeps_502_for_generic_gemini_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import app.extraction as extraction_module

    def fake_generate_json(**kwargs: Any) -> str:
        raise ExtractionError("Gemini extraction failed: upstream error")

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    settings = _make_settings(tmp_path, gemini_api_key="qa-secret-gemini-key")
    with TestClient(create_app(settings)) as test_client:
        response = test_client.post(
            "/api/extract",
            json={"text": "Policy text", "language": "en", "version_label": "QA"},
        )
        assert response.status_code == 502
        assert response.json()["detail"]["error"] == "extraction_failed"


def test_canonical_fields_reject_empty_and_duplicate_names(client: TestClient):
    base = {"text": "Policy text", "language": "si", "version_label": "QA"}
    bad_payloads = [
        [{"name": "   ", "type": "integer"}],
        [{"name": "", "type": "integer"}],
        [
            {"name": "age", "type": "integer"},
            {"name": "age", "type": "boolean"},
        ],
        [
            {"name": " age", "type": "integer"},
            {"name": "age", "type": "integer"},
        ],
    ]
    for canonical_fields in bad_payloads:
        response = client.post(
            "/api/extract", json={**base, "canonical_fields": canonical_fields}
        )
        assert response.status_code == 422
        assert response.status_code != 500

    valid = client.post(
        "/api/extract",
        json={
            **base,
            "canonical_fields": [
                {"name": " age ", "type": "integer", "unit": "years"},
                {"name": "annual_parental_income", "type": "real", "unit": "LKR"},
            ],
        },
    )
    # Validation succeeds (names are trimmed); the test client has no Gemini
    # key, so the request stops at the honest 503 path.
    assert valid.status_code == 503
    assert valid.json()["detail"]["error"] == "gemini_not_configured"


# ---------------------------------------------------------------------------
# 7. Adaption dataset integrity
# ---------------------------------------------------------------------------


def _load_jsonl() -> list[dict[str, Any]]:
    raw = (DATA_DIR / "adaption_policy_pairs.jsonl").read_bytes()
    text = raw.decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_adaption_jsonl_dataset_integrity():
    raw = (DATA_DIR / "adaption_policy_pairs.jsonl").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    raw.decode("utf-8")
    records = _load_jsonl()

    assert len(records) == 60
    ids = [record["id"] for record in records]
    assert len(set(ids)) == 60

    labels = [record["label"] for record in records]
    label_counts = {label: labels.count(label) for label in set(labels)}
    assert label_counts == {
        "EQUIVALENT": 15,
        "BOUNDARY_MISMATCH": 15,
        "THRESHOLD_MISMATCH": 10,
        "NEGATION_CONFLICT": 10,
        "MISSING_OR_EXTRA_CONDITION": 10,
    }
    pairs = [f"{record['lang_a']}-{record['lang_b']}" for record in records]
    pair_counts = {pair: pairs.count(pair) for pair in set(pairs)}
    assert pair_counts == {"en-si": 20, "en-ta": 20, "si-ta": 20}

    required = (
        "id",
        "domain",
        "lang_a",
        "lang_b",
        "clause_a",
        "clause_b",
        "label",
        "severity",
        "expected_rule_diff",
        "explanation",
        "is_synthetic",
    )
    for record in records:
        assert tuple(record.keys()) == required
        assert record["is_synthetic"] is True
        assert record["lang_a"] in {"en", "si", "ta"}
        assert record["lang_b"] in {"en", "si", "ta"}
        assert record["lang_a"] != record["lang_b"]
        for field in required:
            value = record[field]
            if isinstance(value, str):
                assert value.strip() == value
                assert value != ""


def test_adaption_csv_matches_jsonl():
    records = _load_jsonl()
    csv_text = (DATA_DIR / "adaption_policy_pairs.csv").read_text(encoding="utf-8")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 60
    assert list(rows[0].keys()) == list(records[0].keys())
    for row, record in zip(rows, records):
        for key, value in record.items():
            expected = (
                "true"
                if key == "is_synthetic" and value is True
                else "false"
                if key == "is_synthetic" and value is False
                else str(value)
            )
            assert row[key] == expected


def test_adaption_generator_matches_committed_dataset():
    script_path = PROJECT_ROOT / "scripts" / "generate_adaption_dataset.py"
    spec = importlib.util.spec_from_file_location("adaption_generator", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    generated = module.build_records()
    module.validate(generated)
    assert generated == _load_jsonl()


# ---------------------------------------------------------------------------
# 8. Repo JSON consistency
# ---------------------------------------------------------------------------


def test_mahapola_results_json_expected_verdicts_and_counts():
    data = json.loads(
        (DATA_DIR / "mahapola_poc_results.json").read_text(encoding="utf-8")
    )
    verification = data["verification"]

    variant_a = verification["baseline_vs_variant_a"]
    assert variant_a["status"] == "NOT_EQUIVALENT"
    assert variant_a["a_not_b_solver"] == "unsat"
    assert variant_a["b_not_a_solver"] == "sat"
    assert variant_a["counterexamples"][0]["witness"] == {
        "age": 24,
        "annual_parental_income": 500000,
        "previous_scholarship": False,
        "currently_employed": False,
    }

    variant_b = verification["baseline_vs_variant_b"]
    assert variant_b["status"] == "NOT_EQUIVALENT"
    assert variant_b["a_not_b_solver"] == "sat"
    assert variant_b["b_not_a_solver"] == "unsat"
    assert variant_b["counterexamples"][0]["witness"] == {
        "age": 16,
        "annual_parental_income": 500000,
        "previous_scholarship": False,
        "currently_employed": False,
    }

    control = verification["baseline_vs_control"]
    assert control["status"] == "EQUIVALENT"
    assert control["equivalent"] is True
    assert control["counterexamples"] == []

    simulation = data["simulation"]
    assert simulation["total_profiles"] == 36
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


def test_live_gemini_eval_json_expected_verdicts_and_latencies():
    data = json.loads(
        (DATA_DIR / "live_gemini_eval.json").read_text(encoding="utf-8")
    )
    assert data["health"]["z3_version"] == "5.5.0"
    assert data["health"]["gemini_model"] == "gemini-3.5-flash-lite"
    assert data["health"]["bge_m3_available"] is False

    baseline = data["evaluations"]["unconstrained_baseline"]
    for lang in ("en", "si", "ta"):
        assert baseline["samples"][lang]["extraction"]["http_status"] == 200
    for pair in ("en_vs_si", "en_vs_ta", "si_vs_ta"):
        result = baseline["verification"][pair]["result"]
        assert result["status"] == "INVALID"
        assert result["a_not_b_solver"] == "not_run"
        assert result["b_not_a_solver"] == "not_run"
    assert baseline["samples"]["en"]["extraction"]["latency_ms"] == 5156.4
    assert baseline["samples"]["si"]["extraction"]["latency_ms"] == 3508.3
    assert baseline["samples"]["ta"]["extraction"]["latency_ms"] == 4724.6

    guided = data["evaluations"]["schema_guided"]
    for lang in ("en", "si", "ta"):
        fields = guided["samples"][lang]["extraction"]["result"]["version"][
            "rule_set"
        ]["fields"]
        assert set(fields) == {
            "age",
            "annual_parental_income",
            "previously_received_mahapola_scholarship",
            "is_employed",
        }
    assert guided["samples"]["en"]["extraction"]["latency_ms"] == 4967.8
    assert guided["samples"]["si"]["extraction"]["latency_ms"] == 5557.0
    assert guided["samples"]["ta"]["extraction"]["latency_ms"] == 5687.6

    for pair in ("en_vs_si", "en_vs_ta"):
        result = guided["verification"][pair]["result"]
        assert result["status"] == "NOT_EQUIVALENT"
        assert result["a_not_b_solver"] == "unsat"
        assert result["b_not_a_solver"] == "sat"
        witness = result["counterexamples"][0]["witness"]
        assert witness["age"] == 24
        assert witness["annual_parental_income"] == 500000.0
    assert guided["verification"]["en_vs_si"]["latency_ms"] == 6.9
    assert guided["verification"]["en_vs_ta"]["latency_ms"] == 5.3

    si_ta = guided["verification"]["si_vs_ta"]["result"]
    assert si_ta["status"] == "EQUIVALENT"
    assert si_ta["a_not_b_solver"] == "unsat"
    assert si_ta["b_not_a_solver"] == "unsat"
    assert si_ta["counterexamples"] == []
    assert guided["verification"]["si_vs_ta"]["latency_ms"] == 3.3


# ---------------------------------------------------------------------------
# 9. Frontend deploy-readiness static checks
# ---------------------------------------------------------------------------


def test_frontend_has_no_hardcoded_backend_urls_outside_api_client():
    api_ts = FRONTEND_SRC / "lib" / "api.ts"
    assert api_ts.is_file()
    offenders: list[tuple[str, str]] = []
    for path in FRONTEND_SRC.rglob("*"):
        if path.suffix not in {".ts", ".tsx", ".js", ".jsx"}:
            continue
        text = path.read_text(encoding="utf-8")
        for needle in ("localhost:8000", "127.0.0.1:8000"):
            if needle in text and path.resolve() != api_ts.resolve():
                offenders.append((path.relative_to(FRONTEND_SRC).as_posix(), needle))
    assert offenders == []

    api_text = api_ts.read_text(encoding="utf-8")
    assert api_text.count("localhost:8000") == 1
    assert "127.0.0.1:8000" not in api_text
    assert "NEXT_PUBLIC_API_BASE_URL" in api_text
    assert '.replace(/\\/+$/, "")' in api_text
