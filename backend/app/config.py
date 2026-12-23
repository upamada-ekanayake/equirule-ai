"""Application settings for the EquiRule AI backend.

Settings come from environment variables and, when present, from
``backend/.env`` (never committed). Secret values are excluded from the
dataclass ``repr`` and are never logged or returned by any API endpoint.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
ENV_PATH = BACKEND_DIR / ".env"
DEFAULT_DATA_STORE_DIR = BACKEND_DIR / "data_store"
DEMO_DATA_PATH = PROJECT_ROOT / "data" / "mahapola_poc.json"
DEMO_RESULTS_PATH = PROJECT_ROOT / "data" / "mahapola_poc_results.json"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_CORS_ORIGINS: tuple[str, ...] = ("http://localhost:3000",)


def parse_cors_origins(raw: str | None) -> tuple[str, ...]:
    """Parse a comma-separated CORS origin list, with a safe default.

    Trailing slashes are stripped so an origin such as
    ``https://app.example.com/`` matches the browser ``Origin`` header
    (which never has a trailing slash). Duplicates are removed.
    """
    if not raw:
        return DEFAULT_CORS_ORIGINS
    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return tuple(origins) or DEFAULT_CORS_ORIGINS


def _optional_secret(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


@dataclass(frozen=True)
class Settings:
    """Runtime settings. Secrets are never shown in ``repr``."""

    gemini_api_key: str | None = field(default=None, repr=False)
    adaption_api_key: str | None = field(default=None, repr=False)
    gemini_model: str = DEFAULT_GEMINI_MODEL
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    data_store_dir: Path = DEFAULT_DATA_STORE_DIR

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @classmethod
    def from_env(cls) -> "Settings":
        """Load settings from ``backend/.env`` and the process environment.

        Real environment variables win over values in ``.env``.
        """
        load_dotenv(ENV_PATH, override=False)
        model = os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
        cors_origins = parse_cors_origins(os.environ.get("CORS_ORIGINS"))
        store_raw = os.environ.get("EQUIRULE_DATA_STORE_DIR", "").strip()
        data_store_dir = Path(store_raw) if store_raw else DEFAULT_DATA_STORE_DIR
        return cls(
            gemini_api_key=_optional_secret("GEMINI_API_KEY"),
            adaption_api_key=_optional_secret("ADAPTION_API_KEY"),
            gemini_model=model,
            cors_origins=cors_origins,
            data_store_dir=data_store_dir,
        )
