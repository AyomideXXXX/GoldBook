#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
DEMO_USERS = [
    ("educator@greenbook.demo", "Educator123!", "Demo Educator", "educator"),
    ("student@greenbook.demo", "Student123!", "Demo Student", "student"),
    ("amina@greenbook.demo", "Student123!", "Amina Bello", "student"),
    ("david@greenbook.demo", "Student123!", "David Okafor", "student"),
    ("zainab@greenbook.demo", "Student123!", "Zainab Musa", "student"),
    ("chinedu@greenbook.demo", "Student123!", "Chinedu Eze", "student"),
]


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


def admin_create_user(base_url: str, secret: str, email: str, password: str, name: str, role: str) -> None:
    payload = json.dumps({
        "email": email,
        "password": password,
        "email_confirm": True,
        "user_metadata": {"full_name": name},
        "app_metadata": {"role": role},
    }).encode("utf-8")
    request = Request(
        f"{base_url}/auth/v1/admin/users",
        data=payload,
        method="POST",
        headers={"Authorization": f"Bearer {secret}", "apikey": secret, "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=20) as response:
            response.read()
            print(f"Created {role}: {email}")
    except HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        if error.code in (400, 422) and ("already" in body.lower() or "registered" in body.lower()):
            print(f"Exists: {email}")
            return
        raise RuntimeError(f"Unable to create {email}: HTTP {error.code} {body}") from error


def main() -> None:
    load_dotenv()
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    secret = os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    database_url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url or not secret or not database_url:
        raise SystemExit("Set SUPABASE_URL, SUPABASE_SECRET_KEY, and MIGRATION_DATABASE_URL/DATABASE_URL.")
    for email, password, name, role in DEMO_USERS:
        admin_create_user(url, secret, email, password, name, role)

    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        users = conn.execute(
            "select id, email from auth.users where email = any(%s)",
            ([item[0] for item in DEMO_USERS],),
        ).fetchall()
        ids = {row["email"]: row["id"] for row in users}
        for email, _, name, role in DEMO_USERS:
            conn.execute(
                """
                insert into public.profiles(id, email, full_name, role)
                values (%s, %s, %s, %s::public.app_role)
                on conflict (id) do update set email = excluded.email, full_name = excluded.full_name, role = excluded.role
                """,
                (ids[email], email, name, role),
            )
        educator_id = ids["educator@greenbook.demo"]
        class_row = conn.execute(
            """
            insert into public.classes(educator_id, name, code, description)
            values (%s, 'SAT Prep Cohort - Consulate Demo', 'GB-LAG-01', 'Greenbook demonstration class')
            on conflict (code) do update set educator_id = excluded.educator_id, name = excluded.name
            returning id
            """,
            (educator_id,),
        ).fetchone()
        class_id = class_row["id"]
        for email, _, _, role in DEMO_USERS:
            if role == "student":
                conn.execute(
                    """
                    insert into public.class_memberships(class_id, student_id, status)
                    values (%s, %s, 'active') on conflict (class_id, student_id) do update set status = 'active'
                    """,
                    (class_id, ids[email]),
                )
        due = datetime.now(timezone.utc) + timedelta(days=7)
        assignments = [
            ("Baseline 40-question diagnostic", "Diagnostic", "Both", "Mixed", "All domains", 40, "diagnostic.html"),
            ("Full Practice Test 1", "Practice test", "Both", "Mixed", "Full SAT simulation", 98, "practice-test.html"),
            ("Math recovery: algebra", "Question bank set", "Math", "Medium", "Algebra", 15, "question-bank.html"),
        ]
        for index, item in enumerate(assignments, start=1):
            conn.execute(
                """
                insert into public.assignments
                  (educator_id, class_id, title, assignment_type, section, difficulty, topic,
                   question_count, due_at, status, published, instructions, route, code)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'active', true, %s, %s, %s)
                on conflict (code) do update set title = excluded.title, due_at = excluded.due_at, published = true
                """,
                (
                    educator_id, class_id, *item[:6], due + timedelta(days=index),
                    "Complete the activity and submit it from the Assignments page.", item[6], f"GB-DEMO-{index:03d}",
                ),
            )
        conn.execute(
            """
            insert into public.announcements
              (educator_id, class_id, title, body, audience, status, pinned, publish_at)
            select %s, %s, 'Welcome to Greenbook',
                   'Complete the baseline diagnostic before beginning your first full practice test.',
                   'students', 'published', true, now()
            where not exists (
              select 1 from public.announcements where educator_id = %s and title = 'Welcome to Greenbook'
            )
            """,
            (educator_id, class_id, educator_id),
        )
        conn.commit()
    print("Demo accounts and class data are ready.")
    print("Student: student@greenbook.demo / Student123!")
    print("Educator: educator@greenbook.demo / Educator123!")


if __name__ == "__main__":
    main()
