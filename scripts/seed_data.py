#!/usr/bin/env python3
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
QUESTION_COLUMNS = [
    "question_id", "test", "domain", "skill", "difficulty", "passage", "prompt",
    "choice_a", "choice_b", "choice_c", "choice_d", "correct_answer", "rationale",
    "source_file", "raw_json", "updated_at", "figure", "hidden",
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


def seed_questions(conn: psycopg.Connection) -> int:
    source = ROOT / "data" / "questions_seed.csv.gz"
    columns = ", ".join(QUESTION_COLUMNS)
    update_columns = [column for column in QUESTION_COLUMNS if column != "question_id"]
    with conn.cursor() as cur:
        cur.execute("drop table if exists greenbook_question_stage")
        cur.execute("create temporary table greenbook_question_stage (like public.questions including defaults)")
        with gzip.open(source, "rt", encoding="utf-8", newline="") as input_file:
            with cur.copy(f"copy greenbook_question_stage ({columns}) from stdin with (format csv, header true)") as copy:
                while chunk := input_file.read(1024 * 1024):
                    copy.write(chunk)
        cur.execute(
            f"""
            insert into public.questions ({columns})
            select {columns} from greenbook_question_stage
            on conflict (question_id) do update set
              {', '.join(f'{column} = excluded.{column}' for column in update_columns)}
            """
        )
        return cur.execute("select count(*)::int as count from public.questions").fetchone()["count"]


def seed_practice_tests(conn: psycopg.Connection) -> tuple[int, int]:
    payload = json.loads((ROOT / "data" / "practice_tests_seed.json").read_text(encoding="utf-8"))
    test_count = 0
    question_count = 0
    with conn.cursor() as cur:
        for test in payload["tests"]:
            cur.execute(
                """
                insert into public.practice_tests(id, title, description, total_questions, max_score, is_active)
                values (%s, %s, %s, %s, %s, true)
                on conflict (id) do update set title = excluded.title, description = excluded.description,
                  total_questions = excluded.total_questions, max_score = excluded.max_score, is_active = true
                """,
                (test["id"], test["title"], test["description"], test["total_questions"], test["max_score"]),
            )
            cur.execute("delete from public.practice_test_modules where practice_test_id = %s", (test["id"],))
            for order, module in enumerate(test["modules"], start=1):
                module_id = cur.execute(
                    """
                    insert into public.practice_test_modules
                      (practice_test_id, module_key, section, title, question_count, recommended_minutes, module_order)
                    values (%s, %s, %s, %s, %s, %s, %s) returning id
                    """,
                    (
                        test["id"], module["key"], module["section"], module["title"],
                        module["question_count"], module["recommended_minutes"], order,
                    ),
                ).fetchone()["id"]
                cur.executemany(
                    "insert into public.practice_test_questions(module_id, question_id, question_order) values (%s, %s, %s)",
                    [(module_id, question_id, index) for index, question_id in enumerate(module["question_ids"], start=1)],
                )
                question_count += len(module["question_ids"])
            test_count += 1
    return test_count, question_count


def main() -> None:
    load_dotenv()
    database_url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("Set MIGRATION_DATABASE_URL (preferred) or DATABASE_URL.")
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        total_questions = seed_questions(conn)
        tests, assigned = seed_practice_tests(conn)
        conn.commit()
        missing = conn.execute(
            """
            select count(*)::int as count from public.practice_test_questions ptq
            left join public.questions q on q.question_id = ptq.question_id
            where q.question_id is null
            """
        ).fetchone()["count"]
        sections = conn.execute("select test, count(*)::int as count from public.questions group by test order by test").fetchall()
    if missing:
        raise SystemExit(f"Seed validation failed: {missing} practice-test questions are missing.")
    print(f"Questions in PostgreSQL: {total_questions}")
    for row in sections:
        print(f"  {row['test']}: {row['count']}")
    print(f"Practice tests: {tests}; assigned question slots: {assigned}")
    print("Seed completed successfully.")


if __name__ == "__main__":
    main()
