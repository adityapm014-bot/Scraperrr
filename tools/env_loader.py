"""Lightweight configuration loader reading workspace .env without external dependencies."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class AppConfig:
    """Runtime settings for Scraperrr / Glaido."""

    host: str = "127.0.0.1"
    port: int = 8765
    window_hours: int = 24
    db_path: Path = ROOT_DIR / "data" / "scraperrr.db"
    tmp_dir: Path = ROOT_DIR / ".tmp"
    web_dir: Path = ROOT_DIR / "web"


def _parse_env_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def load_config(env_path: Path | None = None) -> AppConfig:
    """Load configuration from .env file and process environment variables."""
    file_vars = _parse_env_file(env_path or (ROOT_DIR / ".env"))

    def get_val(name: str, default: str) -> str:
        return os.environ.get(name) or file_vars.get(name) or default

    return AppConfig(
        host=get_val("SCRAPERRR_HOST", "127.0.0.1"),
        port=int(get_val("SCRAPERRR_PORT", "8765")),
        window_hours=int(get_val("SCRAPERRR_WINDOW_HOURS", "24")),
    )
