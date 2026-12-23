"""Lightweight JSON persistence for verification runs and audit reports.

Reports are stored as UTF-8 JSON files under ``<data_store_dir>/reports/``.
No secrets and no real applicant data are stored. Writes are atomic (temp
file + replace) so a crash cannot leave a half-written report.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .rule_engine.schema import PolicyVersion
from .rule_engine.simulator import SimulationResult
from .rule_engine.verifier import VerificationResult

DISCLAIMER = (
    "EquiRule AI output is decision support only and is not legal advice. "
    "Every finding must be reviewed by a qualified human before any real decision."
)

REPORT_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def generate_report_id() -> str:
    """Return a sortable, filesystem-safe report id."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"rpt_{stamp}_{secrets.token_hex(4)}"


def is_valid_report_id(report_id: str) -> bool:
    """Reject path separators, control characters and other unsafe ids."""
    return (
        isinstance(report_id, str)
        and REPORT_ID_PATTERN.fullmatch(report_id) is not None
    )


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ReportSummary(BaseModel):
    """Short report entry for list endpoints."""

    model_config = ConfigDict(extra="forbid")

    report_id: str
    created_at: str
    title: str | None = None
    version_a: str
    version_b: str
    status: str
    equivalent: bool
    has_simulation: bool


class AuditReport(BaseModel):
    """Stored audit report: inputs, Z3 verification, optional simulation."""

    model_config = ConfigDict(extra="forbid")

    report_id: str = Field(min_length=1)
    created_at: str
    title: str | None = None
    version_a: PolicyVersion
    version_b: PolicyVersion
    verification: VerificationResult
    simulation: SimulationResult | None = None
    disclaimer: str = DISCLAIMER
    source: str = "api"

    def summary(self) -> ReportSummary:
        return ReportSummary(
            report_id=self.report_id,
            created_at=self.created_at,
            title=self.title,
            version_a=self.version_a.version_id,
            version_b=self.version_b.version_id,
            status=self.verification.status.value,
            equivalent=self.verification.equivalent,
            has_simulation=self.simulation is not None,
        )


class ReportStore:
    """File-backed report store under ``<directory>/reports``."""

    def __init__(self, directory: Path | str) -> None:
        self.directory = Path(directory)
        self.reports_dir = self.directory / "reports"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, report_id: str) -> Path:
        if not is_valid_report_id(report_id):
            raise ValueError(f"Invalid report id: {report_id!r}")
        return self.reports_dir / f"{report_id}.json"

    def save(self, report: AuditReport) -> AuditReport:
        """Write the report as UTF-8 JSON (atomic replace)."""
        path = self._path(report.report_id)
        temp_path = path.with_suffix(".json.tmp")
        payload = report.model_dump(mode="json")
        temp_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(temp_path, path)
        return report

    def get(self, report_id: str) -> AuditReport | None:
        """Return the stored report, or None when missing or unreadable."""
        if not is_valid_report_id(report_id):
            return None
        path = self.reports_dir / f"{report_id}.json"
        if not path.is_file():
            return None
        try:
            return AuditReport.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except ValueError:
            return None

    def list_summaries(self) -> list[ReportSummary]:
        """Return summaries, newest first (report ids are timestamp-sortable)."""
        summaries: list[ReportSummary] = []
        paths = sorted(self.reports_dir.glob("*.json"), key=lambda p: p.name, reverse=True)
        for path in paths:
            try:
                report = AuditReport.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
            except ValueError:
                continue
            summaries.append(report.summary())
        return summaries
