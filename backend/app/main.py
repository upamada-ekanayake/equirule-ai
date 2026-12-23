"""EquiRule AI FastAPI application.

Endpoints:
- GET  /api/health
- GET  /api/demo/mahapola
- GET  /api/policies/catalog
- POST /api/ingest
- POST /api/extract
- POST /api/align
- POST /api/verify
- POST /api/simulate
- POST /api/verify-and-save
- GET  /api/reports
- GET  /api/reports/{report_id}
- GET  /api/reports/{report_id}/export?format=json

All outputs are decision support only and are not legal advice.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any, Literal

import z3
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .alignment import AlignmentResult, Clause, align_clauses, bge_m3_available
from .config import DEMO_DATA_PATH, POLICY_CATALOG_PATH, Settings
from .extraction import (
    CanonicalField,
    ExtractionError,
    ExtractionResult,
    ExtractionValidationError,
    GeminiNotConfiguredError,
    OpenAICompatNotConfiguredError,
    ProviderUnavailableError,
    extract_policy_version,
)
from .ingestion import (
    MAX_INGEST_BYTES,
    DocumentPayload,
    IngestionError,
    ingest_bytes,
    ingest_text,
)
from .rule_engine.schema import PolicyVersion
from .rule_engine.simulator import (
    SimulationResult,
    build_profiles,
    simulate,
)
from .rule_engine.verifier import VerificationResult, verify_equivalence
from .storage import (
    DISCLAIMER,
    AuditReport,
    ReportStore,
    ReportSummary,
    generate_report_id,
    utc_now_iso,
)


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class VerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_a: PolicyVersion
    version_b: PolicyVersion
    simulation_profiles: list[dict[str, Any]] | None = Field(
        default=None, min_length=1
    )


class VerifyResponse(BaseModel):
    verification: VerificationResult
    simulation: SimulationResult | None = None
    disclaimer: str = DISCLAIMER


class SimulateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    versions: dict[str, PolicyVersion] = Field(min_length=1)
    profiles: list[dict[str, Any]] = Field(min_length=1)
    reference: str | None = None


class SimulateResponse(BaseModel):
    simulation: SimulationResult
    disclaimer: str = DISCLAIMER


class VerifyAndSaveRequest(VerifyRequest):
    title: str | None = Field(default=None, max_length=200)


class SaveReportResponse(BaseModel):
    report_id: str
    report: AuditReport


class ReportsListResponse(BaseModel):
    count: int
    reports: list[ReportSummary]
    disclaimer: str = DISCLAIMER


class IngestJsonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    source_name: str = Field(default="inline.txt", max_length=255)
    language: str | None = Field(default=None, max_length=16)


class ExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=400000)
    language: Literal["en", "si", "ta"]
    version_label: str = Field(min_length=1, max_length=200)
    version_id: str | None = Field(default=None, max_length=100)
    canonical_fields: list[CanonicalField] | None = Field(
        default=None, max_length=50
    )
    provider: Literal["auto", "gemini", "openai_compat"] | None = Field(
        default=None
    )

    @field_validator("canonical_fields")
    @classmethod
    def _validate_canonical_fields(
        cls, value: list[CanonicalField] | None
    ) -> list[CanonicalField] | None:
        """Reject empty or duplicate canonical field ids."""
        if value is None:
            return None
        seen: set[str] = set()
        normalised: list[CanonicalField] = []
        for field in value:
            name = field.name.strip()
            if not name:
                raise ValueError("canonical_fields names must not be empty")
            if name in seen:
                raise ValueError(f"Duplicate canonical field name: {name}")
            seen.add(name)
            normalised.append(
                field if name == field.name else field.model_copy(update={"name": name})
            )
        return normalised


class AlignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_clauses: list[Clause] = Field(min_length=1, max_length=500)
    target_clauses: list[Clause] = Field(min_length=1, max_length=500)


# ---------------------------------------------------------------------------
# Demo data
# ---------------------------------------------------------------------------


def load_demo_dataset() -> dict[str, Any]:
    """Load the Mahapola PoC and recompute Z3 results deterministically."""
    if not DEMO_DATA_PATH.is_file():
        raise HTTPException(
            status_code=503,
            detail="Mahapola demo dataset is missing (data/mahapola_poc.json).",
        )
    raw = json.loads(DEMO_DATA_PATH.read_text(encoding="utf-8"))
    versions = {
        key: PolicyVersion.model_validate(payload)
        for key, payload in raw["versions"].items()
    }
    baseline = versions["baseline"]
    verification = {
        "baseline_vs_variant_a": verify_equivalence(
            baseline, versions["variant_a"]
        ).model_dump(mode="json"),
        "baseline_vs_variant_b": verify_equivalence(
            baseline, versions["variant_b"]
        ).model_dump(mode="json"),
        "baseline_vs_control": verify_equivalence(
            baseline, versions["control"]
        ).model_dump(mode="json"),
    }
    profiles = build_profiles(raw["simulation_grid"])
    simulation = simulate(
        {key: version.rule_set for key, version in versions.items()},
        profiles,
        reference="baseline",
    )
    return {
        "experiment_id": raw.get("experiment_id"),
        "title": raw.get("title"),
        "policy": raw.get("policy", {}),
        "metadata": raw.get("metadata", {}),
        "versions": {
            key: version.model_dump(mode="json")
            for key, version in versions.items()
        },
        "simulation_grid": raw["simulation_grid"],
        "profile_count": len(profiles),
        "verification": verification,
        "simulation": simulation.model_dump(mode="json"),
        "disclaimer": DISCLAIMER,
    }


def _sanitize_json_value(value: Any) -> Any:
    """Replace non-finite floats so payloads are always valid JSON.

    Pydantic validation errors echo the offending input value. A NaN or
    Infinity input would then crash the JSON encoder of the error response.
    """
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: _sanitize_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item) for item in value]
    return value


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the FastAPI app. Tests inject their own Settings."""
    resolved = settings or Settings.from_env()
    app = FastAPI(
        title="EquiRule AI API",
        description=(
            "Multilingual policy consistency verification and outcome simulation. "
            "Decision support only; not legal advice."
        ),
        version="0.1.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved.cors_origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        detail = _sanitize_json_value(jsonable_encoder(exc.errors()))
        return JSONResponse(status_code=422, content={"detail": detail})

    app.state.settings = resolved
    app.state.report_store = ReportStore(resolved.data_store_dir)

    def _settings(request: Request) -> Settings:
        return request.app.state.settings  # type: ignore[no-any-return]

    def _store(request: Request) -> ReportStore:
        return request.app.state.report_store  # type: ignore[no-any-return]

    # -- health ------------------------------------------------------------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        current = app.state.settings
        return {
            "status": "ok",
            "service": "equirule-ai-backend",
            "api_version": app.version,
            "z3_version": z3.get_version_string(),
            "gemini_configured": current.gemini_configured,
            "gemini_model": current.gemini_model,
            "providers": {
                "gemini": current.gemini_configured,
                "openai_compat": current.openai_compat_configured,
                "openai_compat_model": current.openai_compat_model,
                "default_provider": current.default_extraction_provider,
            },
            "bge_m3_available": bge_m3_available(),
            "persistence": "json-files",
        }

    # -- demo --------------------------------------------------------------

    @app.get("/api/demo/mahapola")
    def demo_mahapola() -> dict[str, Any]:
        return load_demo_dataset()

    # -- real public policy catalog -----------------------------------------

    @app.get("/api/policies/catalog")
    def policies_catalog() -> dict[str, Any]:
        """Return the catalog of verified real public policy documents."""
        if not POLICY_CATALOG_PATH.is_file():
            raise HTTPException(
                status_code=503,
                detail=(
                    "The real public policy catalog is missing "
                    "(data/real_policies/catalog.json)."
                ),
            )
        try:
            catalog = json.loads(POLICY_CATALOG_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise HTTPException(
                status_code=503,
                detail="The real public policy catalog could not be read.",
            ) from None
        documents = catalog.get("documents")
        if not isinstance(documents, list):
            raise HTTPException(
                status_code=503,
                detail="The real public policy catalog is malformed.",
            )
        return {**catalog, "count": len(documents)}

    # -- ingest ------------------------------------------------------------

    @app.post("/api/ingest", response_model=DocumentPayload)
    async def ingest(request: Request) -> DocumentPayload:
        content_type = request.headers.get("content-type", "").lower()
        try:
            if content_type.startswith("multipart/form-data"):
                try:
                    form = await request.form()
                except Exception:
                    raise HTTPException(
                        status_code=400, detail="Could not parse multipart form data."
                    ) from None
                upload = form.get("file")
                if upload is None or not hasattr(upload, "read"):
                    raise HTTPException(
                        status_code=422,
                        detail="Multipart request must include a file field named 'file'.",
                    )
                language_raw = form.get("language")
                language = None
                if language_raw is not None:
                    language = str(language_raw).strip() or None
                size = getattr(upload, "size", None)
                if isinstance(size, int) and size > MAX_INGEST_BYTES:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"File is too large ({size} bytes). "
                            f"Limit is {MAX_INGEST_BYTES} bytes."
                        ),
                    )
                # Read at most limit + 1 bytes so an oversized upload cannot
                # exhaust memory before the limit check in ingest_bytes.
                data = await upload.read(MAX_INGEST_BYTES + 1)  # type: ignore[union-attr]
                return ingest_bytes(
                    data,
                    filename=getattr(upload, "filename", None) or "upload.txt",
                    content_type=getattr(upload, "content_type", None),
                    language=language,
                )
            if content_type.startswith("application/json"):
                try:
                    payload = await request.json()
                except (json.JSONDecodeError, ValueError):
                    raise HTTPException(
                        status_code=400, detail="Request body is not valid JSON."
                    ) from None
                try:
                    body = IngestJsonRequest.model_validate(payload)
                except ValidationError as exc:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Invalid ingest payload: {exc.errors()[0]['msg']}",
                    ) from None
                return ingest_text(
                    body.text, source_name=body.source_name, language=body.language
                )
        except IngestionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        raise HTTPException(
            status_code=415,
            detail=(
                "Use multipart/form-data with a 'file' field, or application/json "
                "with {text, source_name, language}."
            ),
        )

    # -- extract -----------------------------------------------------------

    @app.post("/api/extract", response_model=ExtractionResult)
    def extract(payload: ExtractRequest, request: Request) -> ExtractionResult:
        current = _settings(request)
        try:
            return extract_policy_version(
                payload.text,
                language=payload.language,
                version_label=payload.version_label,
                settings=current,
                version_id=payload.version_id,
                canonical_fields=payload.canonical_fields,
                provider=payload.provider,
            )
        except GeminiNotConfiguredError as exc:
            raise HTTPException(
                status_code=503,
                detail={"error": "gemini_not_configured", "message": str(exc)},
            ) from None
        except OpenAICompatNotConfiguredError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "openai_compat_not_configured",
                    "message": str(exc),
                },
            ) from None
        except ProviderUnavailableError as exc:
            raise HTTPException(
                status_code=exc.http_status,
                detail={"error": exc.code, "message": str(exc)},
            ) from None
        except ExtractionValidationError as exc:
            raise HTTPException(
                status_code=502,
                detail={"error": "extraction_invalid", "message": str(exc)},
            ) from None
        except ExtractionError as exc:
            raise HTTPException(
                status_code=502,
                detail={"error": "extraction_failed", "message": str(exc)},
            ) from None

    # -- align -------------------------------------------------------------

    @app.post("/api/align", response_model=AlignmentResult)
    def align(payload: AlignRequest) -> AlignmentResult:
        """Align clause candidates across languages with an honest method label."""
        return align_clauses(payload.source_clauses, payload.target_clauses)

    # -- verify / simulate -------------------------------------------------

    @app.post("/api/verify", response_model=VerifyResponse)
    def verify(payload: VerifyRequest) -> VerifyResponse:
        verification = verify_equivalence(payload.version_a, payload.version_b)
        simulation: SimulationResult | None = None
        if payload.simulation_profiles:
            try:
                simulation = simulate(
                    {
                        "version_a": payload.version_a.rule_set,
                        "version_b": payload.version_b.rule_set,
                    },
                    payload.simulation_profiles,
                    reference="version_a",
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from None
        return VerifyResponse(verification=verification, simulation=simulation)

    @app.post("/api/simulate", response_model=SimulateResponse)
    def simulate_endpoint(payload: SimulateRequest) -> SimulateResponse:
        reference = payload.reference or next(iter(payload.versions))
        rule_sets = {
            key: version.rule_set for key, version in payload.versions.items()
        }
        try:
            result = simulate(rule_sets, payload.profiles, reference=reference)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        return SimulateResponse(simulation=result)

    # -- reports -----------------------------------------------------------

    @app.post("/api/verify-and-save", response_model=SaveReportResponse)
    def verify_and_save(
        payload: VerifyAndSaveRequest, request: Request
    ) -> SaveReportResponse:
        verification = verify_equivalence(payload.version_a, payload.version_b)
        simulation: SimulationResult | None = None
        if payload.simulation_profiles:
            try:
                simulation = simulate(
                    {
                        "version_a": payload.version_a.rule_set,
                        "version_b": payload.version_b.rule_set,
                    },
                    payload.simulation_profiles,
                    reference="version_a",
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from None
        report = AuditReport(
            report_id=generate_report_id(),
            created_at=utc_now_iso(),
            title=payload.title,
            version_a=payload.version_a,
            version_b=payload.version_b,
            verification=verification,
            simulation=simulation,
        )
        _store(request).save(report)
        return SaveReportResponse(report_id=report.report_id, report=report)

    @app.get("/api/reports", response_model=ReportsListResponse)
    def list_reports(request: Request) -> ReportsListResponse:
        summaries = _store(request).list_summaries()
        return ReportsListResponse(count=len(summaries), reports=summaries)

    def _require_report(report_id: str, request: Request) -> AuditReport:
        report = _store(request).get(report_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found.")
        return report

    @app.get("/api/reports/{report_id}", response_model=AuditReport)
    def get_report(report_id: str, request: Request) -> AuditReport:
        return _require_report(report_id, request)

    @app.get("/api/reports/{report_id}/export")
    def export_report(
        report_id: str,
        request: Request,
        format: str = Query(default="json"),
    ) -> Response:
        if format.lower() != "json":
            raise HTTPException(
                status_code=400, detail="Only format=json is supported."
            )
        report = _require_report(report_id, request)
        body = json.dumps(
            report.model_dump(mode="json"), indent=2, ensure_ascii=False
        )
        return Response(
            content=body,
            media_type="application/json; charset=utf-8",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{report.report_id}.json"'
                )
            },
        )

    return app


app = create_app()
