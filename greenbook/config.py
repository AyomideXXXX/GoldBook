from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "public"


def _load_local_env() -> None:
    """Load .env for local development without adding python-dotenv."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_local_env()

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_PUBLISHABLE_KEY = (
    os.environ.get("SUPABASE_PUBLISHABLE_KEY")
    or os.environ.get("SUPABASE_ANON_KEY")
    or ""
).strip()
SUPABASE_SECRET_KEY = (
    os.environ.get("SUPABASE_SECRET_KEY")
    or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    or ""
).strip()
EDUCATOR_INVITE_CODE = os.environ.get("EDUCATOR_INVITE_CODE", "").strip()
SITE_URL = os.environ.get("SITE_URL", "http://127.0.0.1:5000").rstrip("/")


def _looks_placeholder(value: str) -> bool:
    upper = (value or "").upper()
    return any(marker in upper for marker in ("YOUR_PROJECT_REF", "REPLACE_ME", "YOUR-PASSWORD", "YOUR_PASSWORD"))


def missing_runtime_settings() -> list[str]:
    missing = []
    if not DATABASE_URL or _looks_placeholder(DATABASE_URL):
        missing.append("DATABASE_URL")
    if (
        not SUPABASE_URL
        or _looks_placeholder(SUPABASE_URL)
        or SUPABASE_URL.endswith("/rest/v1")
    ):
        missing.append("SUPABASE_URL")
    if not SUPABASE_PUBLISHABLE_KEY or _looks_placeholder(SUPABASE_PUBLISHABLE_KEY):
        missing.append("SUPABASE_PUBLISHABLE_KEY")
    return missing
