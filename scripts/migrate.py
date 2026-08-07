#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]


def load_dotenv() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    load_dotenv()
    database_url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("Set MIGRATION_DATABASE_URL (preferred) or DATABASE_URL.")
    files = sorted((ROOT / "migrations").glob("*.sql"))
    if not files:
        raise SystemExit("No migration files found.")
    with psycopg.connect(database_url) as conn:
        conn.execute(
            """
            create table if not exists public.greenbook_schema_migrations (
              filename text primary key,
              applied_at timestamptz not null default now()
            )
            """
        )
        conn.commit()
        applied = {row[0] for row in conn.execute("select filename from public.greenbook_schema_migrations")}
        for path in files:
            if path.name in applied:
                print(f"Skipping {path.name} (already applied).")
                continue
            print(f"Applying {path.name}...")
            try:
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute("insert into public.greenbook_schema_migrations(filename) values (%s)", (path.name,))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    print("Migrations are current.")


if __name__ == "__main__":
    main()
