"""Cross-lingual clause alignment with pluggable embedding backends.

Primary backend: BGE-M3 multilignual embeddings (arXiv:2608.12820 is cited in
the project brief). The backend is lazy-loaded and flag-gated with
``EQUIRULE_USE_BGE_M3=1`` so optional heavy ML packages never break server
startup.

Fallback: a deterministic lightweight matcher using rule field identifiers
and semantic keys. Every result records ``method_used`` and a per-match
``method``, so a fallback match is never reported as BGE-M3.
"""

from __future__ import annotations

import importlib.util
import math
import os
import re
from typing import Protocol, Sequence, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_THRESHOLD = 0.6
BGE_M3_MODEL_NAME = "BAAI/bge-m3"


class AlignmentError(ValueError):
    """Raised when an alignment backend fails."""


class Clause(BaseModel):
    """One clause to align across languages."""

    model_config = ConfigDict(extra="forbid")

    clause_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    language: str = "unknown"
    field: str | None = None
    semantic_key: str | None = None


@runtime_checkable
class EmbeddingEncoder(Protocol):
    """Minimal embedding interface used by the aligner."""

    name: str

    def encode(self, texts: Sequence[str]) -> list[list[float]]:  # pragma: no cover
        ...


class AlignmentMatch(BaseModel):
    """A candidate pair between a source clause and a target clause."""

    model_config = ConfigDict(extra="forbid")

    source_clause: Clause
    target_clause: Clause
    score: float
    method: str
    aligned: bool


class AlignmentResult(BaseModel):
    """Result of aligning two clause lists."""

    model_config = ConfigDict(extra="forbid")

    method_used: str
    bge_m3_available: bool
    encoder_name: str | None = None
    matches: list[AlignmentMatch] = Field(default_factory=list)
    unmatched_source: list[Clause] = Field(default_factory=list)
    unmatched_target: list[Clause] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Backend detection and BGE-M3 encoder
# ---------------------------------------------------------------------------


def bge_m3_enabled() -> bool:
    """True when the operator explicitly enabled the BGE-M3 backend."""
    flag = os.environ.get("EQUIRULE_USE_BGE_M3", "").strip().lower()
    return flag in {"1", "true", "yes"}


def bge_m3_available() -> bool:
    """True when BGE-M3 is enabled AND an embedding library is importable.

    Uses ``importlib.util.find_spec`` so no heavy module is imported just to
    answer a health check.
    """
    if not bge_m3_enabled():
        return False
    for module_name in ("FlagEmbedding", "sentence_transformers"):
        try:
            if importlib.util.find_spec(module_name) is not None:
                return True
        except (ImportError, ValueError):
            continue
    return False


class BGEM3Encoder:
    """Lazy BGE-M3 encoder; the model loads on the first ``encode`` call."""

    name = "bge-m3"

    def __init__(self, model_name: str = BGE_M3_MODEL_NAME) -> None:
        self._model_name = model_name
        self._model: object | None = None
        self._backend: str | None = None
        self._load_error: str | None = None

    def _ensure_loaded(self) -> None:
        if self._model is not None or self._load_error is not None:
            return
        try:
            from FlagEmbedding import BGEM3FlagModel  # type: ignore

            self._model = BGEM3FlagModel(self._model_name, use_fp16=False)
            self._backend = "FlagEmbedding"
            return
        except Exception as first_error:  # noqa: BLE001
            first_name = type(first_error).__name__
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore

            self._model = SentenceTransformer(self._model_name)
            self._backend = "sentence-transformers"
            return
        except Exception as second_error:  # noqa: BLE001
            self._load_error = f"{first_name}, {type(second_error).__name__}"

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        self._ensure_loaded()
        if self._model is None:
            raise AlignmentError(
                "BGE-M3 model is not available "
                f"({self._load_error}). Install FlagEmbedding or "
                "sentence-transformers and retry."
            )
        if self._backend == "FlagEmbedding":
            output = self._model.encode(  # type: ignore[attr-defined]
                list(texts),
                return_dense=True,
                return_sparse=False,
                return_colbert_vecs=False,
            )
            vectors = output["dense_vecs"]
            return [[float(value) for value in row] for row in vectors]
        vectors = self._model.encode(  # type: ignore[attr-defined]
            list(texts), normalize_embeddings=True
        )
        return [[float(value) for value in row] for row in vectors]


def try_build_bge_m3_encoder() -> EmbeddingEncoder | None:
    """Return a lazy BGE-M3 encoder when it is enabled and importable."""
    if not bge_m3_available():
        return None
    return BGEM3Encoder()


def cosine_similarity(first: Sequence[float], second: Sequence[float]) -> float:
    """Cosine similarity; returns 0.0 for mismatched or zero vectors."""
    if len(first) != len(second) or not first:
        return 0.0
    dot = sum(a * b for a, b in zip(first, second))
    norm_first = math.sqrt(sum(a * a for a in first))
    norm_second = math.sqrt(sum(b * b for b in second))
    if norm_first == 0.0 or norm_second == 0.0:
        return 0.0
    return dot / (norm_first * norm_second)


# ---------------------------------------------------------------------------
# Alignment
# ---------------------------------------------------------------------------


def _normalise_key(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", value.strip().lower())
    return cleaned or None


def _coerce_clauses(clauses: Sequence[Clause | str], prefix: str) -> list[Clause]:
    result: list[Clause] = []
    for index, item in enumerate(clauses, start=1):
        if isinstance(item, Clause):
            result.append(item)
        else:
            result.append(Clause(clause_id=f"{prefix}{index}", text=str(item)))
    return result


def _embedding_matches(
    sources: list[Clause],
    targets: list[Clause],
    encoder: EmbeddingEncoder,
    threshold: float,
) -> tuple[list[AlignmentMatch], set[int], set[int]]:
    source_vectors = encoder.encode([clause.text for clause in sources])
    target_vectors = encoder.encode([clause.text for clause in targets])
    scored: list[tuple[float, int, int]] = []
    for i, source_vector in enumerate(source_vectors):
        for j, target_vector in enumerate(target_vectors):
            score = cosine_similarity(source_vector, target_vector)
            if score >= threshold:
                scored.append((score, i, j))
    scored.sort(key=lambda item: (-item[0], item[1], item[2]))

    matches: list[AlignmentMatch] = []
    matched_source: set[int] = set()
    matched_target: set[int] = set()
    for score, i, j in scored:
        if i in matched_source or j in matched_target:
            continue
        matched_source.add(i)
        matched_target.add(j)
        matches.append(
            AlignmentMatch(
                source_clause=sources[i],
                target_clause=targets[j],
                score=round(score, 4),
                method=encoder.name,
                aligned=True,
            )
        )
    return matches, matched_source, matched_target


def align_clauses(
    source_clauses: Sequence[Clause | str],
    target_clauses: Sequence[Clause | str],
    *,
    encoder: EmbeddingEncoder | None = None,
    threshold: float = DEFAULT_THRESHOLD,
) -> AlignmentResult:
    """Align source clauses to target clauses across languages.

    Args:
        source_clauses: Clauses from the first policy version.
        target_clauses: Clauses from the second policy version.
        encoder: Optional embedding encoder. When omitted, BGE-M3 is used only
            if it is enabled and importable; otherwise the lightweight
            fallback runs.
        threshold: Minimum cosine similarity for embedding matches.

    Returns:
        AlignmentResult with honest ``method_used`` labels.
    """
    sources = _coerce_clauses(source_clauses, "s")
    targets = _coerce_clauses(target_clauses, "t")
    available = bge_m3_available()
    notes: list[str] = []

    used_encoder: EmbeddingEncoder | None = encoder
    if used_encoder is None:
        used_encoder = try_build_bge_m3_encoder()
        if used_encoder is None:
            notes.append(
                "BGE-M3 is not enabled/installed (set EQUIRULE_USE_BGE_M3=1 and "
                "install FlagEmbedding or sentence-transformers). Used the "
                "deterministic field-key fallback; matches are not embedding-based."
            )

    matches: list[AlignmentMatch] = []
    matched_source: set[int] = set()
    matched_target: set[int] = set()

    if used_encoder is not None:
        encoder_name = used_encoder.name
        try:
            matches, matched_source, matched_target = _embedding_matches(
                sources, targets, used_encoder, threshold
            )
        except Exception as exc:  # noqa: BLE001
            notes.append(
                f"Embedding backend '{encoder_name}' failed "
                f"({type(exc).__name__}); used the lightweight fallback instead."
            )
            matches = []
            matched_source = set()
            matched_target = set()
            used_encoder = None

    if used_encoder is None:
        # Pass 1: exact field key.
        for i, source in enumerate(sources):
            if i in matched_source:
                continue
            source_field = _normalise_key(source.field)
            if source_field is None:
                continue
            for j, target in enumerate(targets):
                if j in matched_target:
                    continue
                if _normalise_key(target.field) == source_field:
                    matched_source.add(i)
                    matched_target.add(j)
                    matches.append(
                        AlignmentMatch(
                            source_clause=source,
                            target_clause=target,
                            score=1.0,
                            method="field-key",
                            aligned=True,
                        )
                    )
                    break

        # Pass 2: semantic key supplied by extraction/review metadata.
        for i, source in enumerate(sources):
            if i in matched_source:
                continue
            source_key = _normalise_key(source.semantic_key)
            if source_key is None:
                continue
            for j, target in enumerate(targets):
                if j in matched_target:
                    continue
                if _normalise_key(target.semantic_key) == source_key:
                    matched_source.add(i)
                    matched_target.add(j)
                    matches.append(
                        AlignmentMatch(
                            source_clause=source,
                            target_clause=target,
                            score=0.9,
                            method="semantic-key",
                            aligned=True,
                        )
                    )
                    break

        # Pass 3: ordinal suggestions for manual review only.
        remaining_source = [
            i for i in range(len(sources)) if i not in matched_source
        ]
        remaining_target = [
            j for j in range(len(targets)) if j not in matched_target
        ]
        for i, j in zip(remaining_source, remaining_target):
            matched_source.add(i)
            matched_target.add(j)
            matches.append(
                AlignmentMatch(
                    source_clause=sources[i],
                    target_clause=targets[j],
                    score=0.0,
                    method="ordinal-position",
                    aligned=False,
                )
            )
            notes.append(
                "Ordinal-position suggestions are unverified and require human review."
            )

    method_used = used_encoder.name if used_encoder is not None else "lightweight-fallback"
    return AlignmentResult(
        method_used=method_used,
        bge_m3_available=available,
        encoder_name=used_encoder.name if used_encoder is not None else None,
        matches=matches,
        unmatched_source=[
            clause for i, clause in enumerate(sources) if i not in matched_source
        ],
        unmatched_target=[
            clause for j, clause in enumerate(targets) if j not in matched_target
        ],
        notes=notes,
    )
