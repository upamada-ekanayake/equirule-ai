"""Document ingestion for PDF and UTF-8 text inputs.

Preserves Sinhala and Tamil Unicode text exactly. PDF text is extracted with
PyMuPDF (``fitz``); plain text is decoded as UTF-8 (BOM supported). The module
returns a structured ``DocumentPayload`` with page numbers and clause
candidate segments.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

MAX_INGEST_BYTES = 10 * 1024 * 1024
MAX_CLAUSES = 500

_SENTENCE_SPLIT = re.compile(r"(?<=[.;:!?])\s+")


class IngestionError(ValueError):
    """Raised when an uploaded document cannot be ingested."""


class PageSegment(BaseModel):
    """Text of one page (1-based page number)."""

    model_config = ConfigDict(extra="forbid")

    page: int = Field(ge=1)
    text: str


class DocumentPayload(BaseModel):
    """Ingested document with Unicode text and clause candidates."""

    model_config = ConfigDict(extra="forbid")

    source_name: str
    content_type: str  # "pdf" | "text"
    language: str | None = None
    encoding: str | None = None
    page_count: int
    total_chars: int
    text: str
    pages: list[PageSegment]
    clauses: list[str]


def _clean_text(text: str) -> str:
    """Normalise line endings and surrounding whitespace only.

    Characters are kept as-is so Sinhala and Tamil text is not altered.
    """
    normalised = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in normalised.split("\n")]
    collapsed = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return collapsed.strip()


def segment_clauses(text: str) -> list[str]:
    """Split text into candidate clause segments.

    Splits on line breaks (list items, paragraphs) and after sentence
    terminators followed by whitespace. Deterministic and Unicode-safe.
    """
    clauses: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        for piece in _SENTENCE_SPLIT.split(stripped):
            candidate = piece.strip()
            if candidate:
                clauses.append(candidate)
                if len(clauses) >= MAX_CLAUSES:
                    return clauses
    return clauses


def ingest_text(
    text: str,
    *,
    source_name: str = "inline.txt",
    language: str | None = None,
) -> DocumentPayload:
    """Build a DocumentPayload from plain Unicode text."""
    if not isinstance(text, str):
        raise IngestionError("Text input must be a string")
    cleaned = _clean_text(text)
    if not cleaned:
        raise IngestionError("Text input is empty")
    page = PageSegment(page=1, text=cleaned)
    return DocumentPayload(
        source_name=source_name or "inline.txt",
        content_type="text",
        language=language,
        encoding="utf-8",
        page_count=1,
        total_chars=len(cleaned),
        text=cleaned,
        pages=[page],
        clauses=segment_clauses(cleaned),
    )


def ingest_pdf(
    data: bytes,
    *,
    source_name: str = "upload.pdf",
    language: str | None = None,
) -> DocumentPayload:
    """Extract Unicode text page by page from PDF bytes using PyMuPDF."""
    if not data:
        raise IngestionError("PDF file is empty")
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:  # pragma: no cover - dependency is pinned
        raise IngestionError("PyMuPDF (fitz) is not installed") from exc

    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise IngestionError(f"Could not open PDF file: {exc}") from None

    if getattr(document, "needs_pass", False):
        document.close()
        raise IngestionError(
            "PDF is password-protected. Remove the password and try again."
        )

    pages: list[PageSegment] = []
    try:
        for index, page in enumerate(document, start=1):
            try:
                raw_text = page.get_text("text") or ""
            except Exception as exc:
                raise IngestionError(
                    f"Could not read PDF page {index}: {exc}"
                ) from None
            pages.append(PageSegment(page=index, text=_clean_text(raw_text)))
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(f"Could not read PDF document: {exc}") from None
    finally:
        document.close()

    full_text = "\n\n".join(page.text for page in pages if page.text).strip()
    if not full_text:
        raise IngestionError(
            "PDF contains no extractable text. It may be a scanned image; "
            "OCR is not supported in the MVP."
        )
    return DocumentPayload(
        source_name=source_name or "upload.pdf",
        content_type="pdf",
        language=language,
        encoding=None,
        page_count=len(pages),
        total_chars=len(full_text),
        text=full_text,
        pages=pages,
        clauses=segment_clauses(full_text),
    )


def ingest_bytes(
    data: bytes,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    language: str | None = None,
) -> DocumentPayload:
    """Ingest raw upload bytes, choosing PDF or UTF-8 text detection."""
    if data is None or len(data) == 0:
        raise IngestionError("Uploaded file is empty")
    if len(data) > MAX_INGEST_BYTES:
        raise IngestionError(
            f"File is too large ({len(data)} bytes). Limit is {MAX_INGEST_BYTES} bytes."
        )
    name = filename or "upload.txt"
    is_pdf = (
        name.lower().endswith(".pdf")
        or (content_type or "").lower() == "application/pdf"
        or data[:5] == b"%PDF-"
    )
    if is_pdf:
        return ingest_pdf(data, source_name=name, language=language)
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise IngestionError(
            "Text file must be UTF-8 encoded (UnicodeDecodeError at byte "
            f"{exc.start})."
        ) from None
    return ingest_text(decoded, source_name=name, language=language)


def payload_to_dict(payload: DocumentPayload) -> dict[str, Any]:
    """Return a JSON-ready dict for the payload (UTF-8 safe)."""
    return payload.model_dump(mode="json")
