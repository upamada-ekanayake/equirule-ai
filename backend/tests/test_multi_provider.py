"""Multi-provider extraction and real public policy catalog tests.

Every provider call is mocked (``httpx.post`` or ``_generate_json``). No live
LLM call is made and no real API key is used. The policy catalog is read from
the repository file and only checks documented metadata and URLs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

import app.extraction as extraction_module
import app.main as main_module
from app.config import Settings
from app.extraction import (
    ExtractionError,
    GeminiUnavailableError,
    OpenAICompatNotConfiguredError,
    ProviderUnavailableError,
    extract_policy_version,
)
from app.main import create_app
from app.rule_engine.simulator import evaluate_profile

PROJECT_ROOT = Path(__file__).resolve().parents[2]

POLICY_TEXT = (
    "Applicants must be under 24 years of age. "
    "Annual parental income must not exceed LKR 500,000."
)

COMPAT_BASE_URL = "https://integrate.api.nvidia.com/v1"
COMPAT_MODEL = "meta/llama-3.3-70b-instruct"
GEMINI_MODEL = "gemini-test-model"
GEMINI_SECRET = "test-gemini-secret-key-multi-provider"
COMPAT_SECRET = "test-compat-secret-key-multi-provider"

SAMPLE_MODEL_JSON: dict[str, Any] = {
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
    "notes": ["Mocked model payload for multi-provider tests."],
}

EXPECTED_CATALOG_URLS = {
    "sllc-mahapola-2026": "https://www.sllc.ac.lk/uploaded_docs/1778593118_Mahapola_Scholarship_2026.pdf",
    "sllc-colin-de-soysa-2026": "https://www.sllc.ac.lk/uploaded_docs/1778305735_A_B_COLIN_DE_SOYSA-05112026100744.pdf",
    "sllc-gb-de-silva-2026": "https://www.sllc.ac.lk/uploaded_docs/1778306604_G_B_De_Silva-05112026092932.pdf",
    "gazette-2026-10-09-nursing-recruitment": (
        "https://documents.gov.lk/api/content-file-proxy?file="
        "/gazette-content/I-II(A)%20-%20(09.10.2026)%20-%20Press%20(E)_1792148816.pdf"
    ),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class FakeResponse:
    """Minimal stand-in for ``httpx.Response`` used by the mocked provider."""

    def __init__(
        self,
        status_code: int = 200,
        payload: Any = None,
        text: str | None = None,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = (
            text
            if text is not None
            else ("" if payload is None else json.dumps(payload))
        )

    def json(self) -> Any:
        if self._payload is None:
            raise ValueError("No JSON payload")
        return self._payload


def _compat_payload(content: Any) -> dict[str, Any]:
    return {
        "id": "chatcmpl-mock",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
    }


def _make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "gemini_api_key": None,
        "adaption_api_key": None,
        "openai_compat_api_key": None,
        "gemini_model": GEMINI_MODEL,
        "openai_compat_base_url": None,
        "openai_compat_model": None,
        "default_extraction_provider": "auto",
        "cors_origins": ("http://localhost:3000",),
        "data_store_dir": tmp_path / "data_store",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _compat_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "openai_compat_base_url": COMPAT_BASE_URL,
        "openai_compat_api_key": COMPAT_SECRET,
        "openai_compat_model": COMPAT_MODEL,
    }
    defaults.update(overrides)
    return _make_settings(tmp_path, **defaults)


def _both_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "gemini_api_key": GEMINI_SECRET,
        "openai_compat_base_url": COMPAT_BASE_URL,
        "openai_compat_api_key": COMPAT_SECRET,
        "openai_compat_model": COMPAT_MODEL,
    }
    defaults.update(overrides)
    return _make_settings(tmp_path, **defaults)


def _assert_valid_mahapola_rule_ir(result: Any) -> None:
    rule_set = result.version.rule_set
    assert evaluate_profile(
        rule_set, {"age": 23, "annual_parental_income": 500000}
    ) is True
    assert evaluate_profile(
        rule_set, {"age": 24, "annual_parental_income": 400000}
    ) is False
    assert evaluate_profile(
        rule_set, {"age": 22, "annual_parental_income": 500001}
    ) is False


@pytest.fixture()
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_post(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("httpx.post must not be called in this test")

    monkeypatch.setattr(extraction_module.httpx, "post", fail_post)


@pytest.fixture()
def client(tmp_path: Path):
    with TestClient(create_app(_make_settings(tmp_path))) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# OpenAI-compatible provider
# ---------------------------------------------------------------------------


def test_openai_compat_extracts_rule_ir_and_sends_expected_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        calls.append({"url": url, **kwargs})
        return FakeResponse(
            200, _compat_payload("```json\n" + json.dumps(SAMPLE_MODEL_JSON) + "\n```")
        )

    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _compat_settings(tmp_path)

    result = extract_policy_version(
        POLICY_TEXT,
        language="en",
        version_label="Mahapola EN (compat)",
        settings=settings,
        provider="openai_compat",
    )

    assert result.provider_used == "openai_compat"
    assert result.model_used == COMPAT_MODEL
    assert result.model == COMPAT_MODEL
    assert result.extraction_method == "openai-compat-chat-completions"
    assert result.fallback_reason is None
    assert result.version.metadata["extraction"]["provider"] == "openai_compat"
    assert result.version.metadata["extraction"]["method"] == (
        "openai-compat-chat-completions"
    )
    _assert_valid_mahapola_rule_ir(result)

    assert len(calls) == 1
    call = calls[0]
    assert call["url"] == f"{COMPAT_BASE_URL}/chat/completions"
    assert call["headers"]["Authorization"] == f"Bearer {COMPAT_SECRET}"
    body = call["json"]
    assert body["model"] == COMPAT_MODEL
    assert body["temperature"] == 0.0
    assert body["response_format"] == {"type": "json_object"}
    assert body["stream"] is False
    assert [message["role"] for message in body["messages"]] == [
        "system",
        "user",
    ]
    assert POLICY_TEXT in body["messages"][1]["content"]


def test_openai_compat_local_server_omits_auth_and_accepts_content_parts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        calls.append({"url": url, **kwargs})
        content = [
            {"type": "text", "text": "```json\n"},
            {"type": "text", "text": json.dumps(SAMPLE_MODEL_JSON)},
            {"type": "text", "text": "\n```"},
        ]
        return FakeResponse(200, _compat_payload(content))

    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _make_settings(
        tmp_path,
        openai_compat_base_url="http://localhost:11434/v1/",
        openai_compat_model="llama3.1",
        openai_compat_api_key=None,
    )

    result = extract_policy_version(
        POLICY_TEXT,
        language="en",
        version_label="Ollama EN",
        settings=settings,
        provider="openai_compat",
    )

    assert result.provider_used == "openai_compat"
    assert result.model_used == "llama3.1"
    _assert_valid_mahapola_rule_ir(result)
    assert calls[0]["url"] == "http://localhost:11434/v1/chat/completions"
    assert "Authorization" not in calls[0]["headers"]


def test_openai_compat_error_never_leaks_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(
            400, text=f"bad request while using key {COMPAT_SECRET}"
        )

    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _compat_settings(tmp_path)

    with pytest.raises(ExtractionError) as excinfo:
        extract_policy_version(
            POLICY_TEXT,
            language="en",
            version_label="Compat EN",
            settings=settings,
            provider="openai_compat",
        )
    message = str(excinfo.value)
    assert COMPAT_SECRET not in message
    assert "[redacted]" in message
    assert "HTTP 400" in message


def test_openai_compat_connect_error_maps_to_503_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_post(url: str, **kwargs: Any) -> Any:
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _compat_settings(tmp_path)

    with pytest.raises(ProviderUnavailableError) as excinfo:
        extract_policy_version(
            POLICY_TEXT,
            language="en",
            version_label="Compat EN",
            settings=settings,
            provider="openai_compat",
        )
    assert isinstance(excinfo.value, ProviderUnavailableError)
    assert excinfo.value.http_status == 503
    assert excinfo.value.code == "openai_compat_unavailable"
    assert COMPAT_SECRET not in str(excinfo.value)


def test_openai_compat_retries_without_response_format_when_server_rejects_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        calls.append(kwargs)
        if len(calls) == 1:
            return FakeResponse(400, text="response_format is not supported")
        return FakeResponse(200, _compat_payload(json.dumps(SAMPLE_MODEL_JSON)))

    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _compat_settings(tmp_path)

    result = extract_policy_version(
        POLICY_TEXT,
        language="en",
        version_label="Local EN",
        settings=settings,
        provider="openai_compat",
    )

    assert result.provider_used == "openai_compat"
    assert len(calls) == 2
    assert "response_format" in calls[0]["json"]
    assert "response_format" not in calls[1]["json"]


# ---------------------------------------------------------------------------
# Auto mode and fallback
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("http_status", "code", "message", "reason_fragment"),
    [
        (
            429,
            "gemini_rate_limited",
            "Gemini rate limit reached (HTTP 429).",
            "rate limit",
        ),
        (
            503,
            "gemini_unavailable",
            "Gemini is temporarily unavailable (HTTP 503).",
            "temporarily unavailable",
        ),
    ],
)
def test_auto_falls_back_to_openai_compat_on_gemini_429_and_503(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    http_status: int,
    code: str,
    message: str,
    reason_fragment: str,
):
    def fake_generate_json(**kwargs: Any) -> str:
        raise GeminiUnavailableError(
            message, http_status=http_status, code=code
        )

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(200, _compat_payload(json.dumps(SAMPLE_MODEL_JSON)))

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _both_settings(tmp_path)

    result = extract_policy_version(
        POLICY_TEXT,
        language="en",
        version_label="Mahapola EN",
        settings=settings,
    )

    assert result.provider_used == "openai_compat"
    assert result.model_used == COMPAT_MODEL
    assert result.extraction_method == "openai-compat-chat-completions"
    assert result.fallback_reason is not None
    assert reason_fragment in result.fallback_reason
    assert GEMINI_SECRET not in result.fallback_reason
    assert COMPAT_SECRET not in result.fallback_reason
    assert "OpenAI-compatible provider" in result.fallback_reason
    _assert_valid_mahapola_rule_ir(result)


def test_auto_falls_back_when_gemini_is_not_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_generate_json(**kwargs: Any) -> str:
        raise AssertionError("Gemini must not be called without a key")

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(200, _compat_payload(json.dumps(SAMPLE_MODEL_JSON)))

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _compat_settings(tmp_path)

    result = extract_policy_version(
        POLICY_TEXT,
        language="en",
        version_label="Compat Only EN",
        settings=settings,
    )

    assert result.provider_used == "openai_compat"
    assert result.model_used == COMPAT_MODEL
    assert result.fallback_reason is not None
    assert "Gemini is not configured" in result.fallback_reason
    _assert_valid_mahapola_rule_ir(result)


def test_auto_falls_back_on_generic_gemini_failure_when_compat_is_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_generate_json(**kwargs: Any) -> str:
        raise ExtractionError("Gemini extraction failed: upstream hiccup")

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(200, _compat_payload(json.dumps(SAMPLE_MODEL_JSON)))

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _both_settings(tmp_path)

    result = extract_policy_version(
        POLICY_TEXT,
        language="en",
        version_label="Mahapola EN",
        settings=settings,
    )

    assert result.provider_used == "openai_compat"
    assert result.fallback_reason is not None
    assert "Gemini extraction failed" in result.fallback_reason
    _assert_valid_mahapola_rule_ir(result)


def test_auto_does_not_fall_back_when_gemini_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_generate_json(**kwargs: Any) -> str:
        return json.dumps(SAMPLE_MODEL_JSON)

    def fake_post(url: str, **kwargs: Any) -> Any:
        raise AssertionError("OpenAI-compatible provider must not be called")

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _both_settings(tmp_path)

    result = extract_policy_version(
        POLICY_TEXT,
        language="en",
        version_label="Mahapola EN",
        settings=settings,
    )

    assert result.provider_used == "gemini"
    assert result.model_used == GEMINI_MODEL
    assert result.extraction_method == "gemini-structured-json"
    assert result.fallback_reason is None
    _assert_valid_mahapola_rule_ir(result)


def test_explicit_gemini_does_not_fall_back_to_openai_compat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_network: None
):
    def fake_generate_json(**kwargs: Any) -> str:
        raise GeminiUnavailableError(
            "Gemini rate limit reached (HTTP 429).",
            http_status=429,
            code="gemini_rate_limited",
        )

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    settings = _both_settings(tmp_path)

    with pytest.raises(GeminiUnavailableError) as excinfo:
        extract_policy_version(
            POLICY_TEXT,
            language="en",
            version_label="Mahapola EN",
            settings=settings,
            provider="gemini",
        )
    assert excinfo.value.http_status == 429
    assert excinfo.value.code == "gemini_rate_limited"


def test_auto_reports_compat_failure_when_fallback_also_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_generate_json(**kwargs: Any) -> str:
        raise GeminiUnavailableError(
            "Gemini rate limit reached (HTTP 429).",
            http_status=429,
            code="gemini_rate_limited",
        )

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(503, text="backend overloaded")

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _both_settings(tmp_path)

    with pytest.raises(ProviderUnavailableError) as excinfo:
        extract_policy_version(
            POLICY_TEXT,
            language="en",
            version_label="Mahapola EN",
            settings=settings,
        )
    assert excinfo.value.http_status == 503
    assert excinfo.value.code == "openai_compat_unavailable"
    assert COMPAT_SECRET not in str(excinfo.value)
    assert GEMINI_SECRET not in str(excinfo.value)


def test_explicit_openai_compat_unconfigured_raises_clean_error(
    tmp_path: Path, no_network: None
):
    settings = _make_settings(tmp_path)

    with pytest.raises(OpenAICompatNotConfiguredError):
        extract_policy_version(
            POLICY_TEXT,
            language="en",
            version_label="Compat EN",
            settings=settings,
            provider="openai_compat",
        )


# ---------------------------------------------------------------------------
# API endpoint behaviour
# ---------------------------------------------------------------------------


def test_extract_endpoint_openai_compat_unconfigured_returns_clean_503(
    tmp_path: Path, no_network: None
):
    settings = _make_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/api/extract",
            json={
                "text": POLICY_TEXT,
                "language": "en",
                "version_label": "Compat EN",
                "provider": "openai_compat",
            },
        )
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["error"] == "openai_compat_not_configured"
    assert "OPENAI_COMPAT_BASE_URL" in detail["message"]
    assert "OPENAI_COMPAT_MODEL" in detail["message"]
    assert "version" not in response.json()


def test_extract_endpoint_accepts_provider_and_returns_provider_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_generate_json(**kwargs: Any) -> str:
        raise GeminiUnavailableError(
            "Gemini rate limit reached (HTTP 429).",
            http_status=429,
            code="gemini_rate_limited",
        )

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(200, _compat_payload(json.dumps(SAMPLE_MODEL_JSON)))

    monkeypatch.setattr(extraction_module, "_generate_json", fake_generate_json)
    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _both_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/api/extract",
            json={
                "text": POLICY_TEXT,
                "language": "en",
                "version_label": "Mahapola EN",
                "provider": "auto",
            },
        )
    assert response.status_code == 200
    body = response.json()
    assert body["provider_used"] == "openai_compat"
    assert body["model_used"] == COMPAT_MODEL
    assert body["extraction_method"] == "openai-compat-chat-completions"
    assert body["fallback_reason"] is not None
    assert "rate limit" in body["fallback_reason"]
    assert body["version"]["metadata"]["extraction"]["provider"] == (
        "openai_compat"
    )
    assert GEMINI_SECRET not in response.text
    assert COMPAT_SECRET not in response.text


@pytest.mark.parametrize(
    ("upstream_status", "upstream_text", "expected_status", "expected_code"),
    [
        (429, "slow down", 429, "openai_compat_rate_limited"),
        (500, "upstream failure", 503, "openai_compat_unavailable"),
        (503, "service unavailable", 503, "openai_compat_unavailable"),
    ],
)
def test_extract_endpoint_maps_openai_compat_transient_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    upstream_status: int,
    upstream_text: str,
    expected_status: int,
    expected_code: str,
):
    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(upstream_status, text=upstream_text)

    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _compat_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/api/extract",
            json={
                "text": POLICY_TEXT,
                "language": "en",
                "version_label": "Compat EN",
                "provider": "openai_compat",
            },
        )
    assert response.status_code == expected_status
    assert response.json()["detail"]["error"] == expected_code
    assert COMPAT_SECRET not in response.text


def test_extract_endpoint_maps_openai_compat_auth_error_to_502_without_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(401, text=f"invalid key {COMPAT_SECRET}")

    monkeypatch.setattr(extraction_module.httpx, "post", fake_post)
    settings = _compat_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/api/extract",
            json={
                "text": POLICY_TEXT,
                "language": "en",
                "version_label": "Compat EN",
                "provider": "openai_compat",
            },
        )
    assert response.status_code == 502
    assert response.json()["detail"]["error"] == "extraction_failed"
    assert COMPAT_SECRET not in response.text


def test_extract_endpoint_rejects_unknown_provider(client: TestClient):
    response = client.post(
        "/api/extract",
        json={
            "text": POLICY_TEXT,
            "language": "en",
            "version_label": "Bad provider",
            "provider": "some-other-provider",
        },
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Health and settings
# ---------------------------------------------------------------------------


def test_health_exposes_provider_booleans_without_leaking_keys(tmp_path: Path):
    settings = _both_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/health")
        catalog = client.get("/api/policies/catalog")
    assert response.status_code == 200
    body = response.json()
    assert body["gemini_configured"] is True
    assert body["providers"] == {
        "gemini": True,
        "openai_compat": True,
        "openai_compat_model": COMPAT_MODEL,
        "default_provider": "auto",
    }
    for payload in (response, catalog):
        assert GEMINI_SECRET not in payload.text
        assert COMPAT_SECRET not in payload.text
        assert "Bearer " not in payload.text


def test_health_reports_compat_provider_false_without_base_url_or_model(
    tmp_path: Path, client: TestClient
):
    body = client.get("/api/health").json()
    assert body["providers"] == {
        "gemini": False,
        "openai_compat": False,
        "openai_compat_model": None,
        "default_provider": "auto",
    }

    base_only = _make_settings(tmp_path, openai_compat_base_url=COMPAT_BASE_URL)
    with TestClient(create_app(base_only)) as test_client:
        assert test_client.get("/api/health").json()["providers"][
            "openai_compat"
        ] is False


def test_settings_repr_hides_openai_compat_key():
    settings = _make_settings(
        Path("."),
        openai_compat_api_key="secret-compat-xyz",
        openai_compat_base_url=COMPAT_BASE_URL,
        openai_compat_model=COMPAT_MODEL,
    )
    rendered = repr(settings)
    assert "secret-compat-xyz" not in rendered
    assert "compat-xyz" not in rendered


# ---------------------------------------------------------------------------
# Real public policy catalog
# ---------------------------------------------------------------------------


def test_policy_catalog_returns_four_real_public_documents_with_exact_urls(
    client: TestClient,
):
    response = client.get("/api/policies/catalog")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 4
    assert "disclaimer" in body
    assert "real_public_document" in body["source_types"]
    assert "controlled_mutation_benchmark" in body["source_types"]

    documents = body["documents"]
    assert len(documents) == 4
    by_id = {document["id"]: document for document in documents}
    assert set(by_id) == set(EXPECTED_CATALOG_URLS)

    for doc_id, expected_url in EXPECTED_CATALOG_URLS.items():
        document = by_id[doc_id]
        assert document["source_url"] == expected_url
        assert document["source_url"].startswith("https://")
        assert document["source_type"] == "real_public_document"
        assert document["title"]
        assert document["short_title"]
        assert document["institution"]
        assert document["document_date"]
        assert document["application_deadline"]
        assert document["language"] == "en"
        assert document["text_source"]
        assert document["summary"]
        assert document["sample_text"]
        assert isinstance(document["clauses"], list) and document["clauses"]
        for clause in document["clauses"]:
            assert clause["text"]
            assert "rule_ir" in clause

    mahapola = by_id["sllc-mahapola-2026"]
    assert "less than or equal to Rs. 500,000" in mahapola["sample_text"]
    assert any(
        clause.get("rule_ir")
        and clause["rule_ir"].get("field") == "age"
        and clause["rule_ir"].get("value") == 24
        and clause["rule_ir"].get("op") == "<"
        for clause in mahapola["clauses"]
    )
    assert any(
        clause.get("rule_ir")
        and clause["rule_ir"].get("field") == "annual_parental_income"
        and clause["rule_ir"].get("value") == 500000
        and clause["rule_ir"].get("op") == "<="
        for clause in mahapola["clauses"]
    )

    gazette = by_id["gazette-2026-10-09-nursing-recruitment"]
    assert "not be less than 18 years and not more than 35 years" in gazette["sample_text"]
    age_clause = next(
        clause
        for clause in gazette["clauses"]
        if (clause.get("rule_ir") or {}).get("all_of")
    )
    age_rule = age_clause["rule_ir"]["all_of"]
    assert {(item["op"], item["value"]) for item in age_rule} == {
        (">=", 18),
        ("<=", 35),
    }


def test_policy_catalog_separates_controlled_mutation_benchmarks(client: TestClient):
    documents = client.get("/api/policies/catalog").json()["documents"]
    with_variants = [
        document
        for document in documents
        if document.get("controlled_mutation_benchmarks")
    ]
    assert [document["id"] for document in with_variants] == [
        "sllc-mahapola-2026"
    ]
    variants = with_variants[0]["controlled_mutation_benchmarks"]
    assert [variant["version_id"] for variant in variants] == [
        "variant_a",
        "variant_b",
        "control",
    ]
    for variant in variants:
        assert variant["source_type"] == "controlled_mutation_benchmark"
        assert variant["source_type"] != "real_public_document"
        assert "NOT" in variant["note"]


def test_policy_catalog_missing_file_returns_clean_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: TestClient
):
    monkeypatch.setattr(
        main_module, "POLICY_CATALOG_PATH", tmp_path / "missing_catalog.json"
    )
    response = client.get("/api/policies/catalog")
    assert response.status_code == 503
    assert "catalog" in response.json()["detail"].lower()
