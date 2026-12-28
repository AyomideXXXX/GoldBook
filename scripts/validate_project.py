#!/usr/bin/env python3
from __future__ import annotations

import csv
import gzip
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    with gzip.open(ROOT / "data" / "questions_seed.csv.gz", "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    ids = {row["question_id"] for row in rows}
    assert len(rows) == 2165, len(rows)
    assert len(ids) == len(rows), "Duplicate question IDs"
    assert sum(row["test"] == "Reading and Writing" for row in rows) == 1535
    assert sum(row["test"] == "Math" for row in rows) == 630
    assert all(row["correct_answer"] in {"A", "B", "C", "D"} for row in rows)

    tests = json.loads((ROOT / "data" / "practice_tests_seed.json").read_text(encoding="utf-8"))["tests"]
    assert len(tests) == 4
    assigned: list[str] = []
    for test in tests:
        assert [module["question_count"] for module in test["modules"]] == [27, 27, 22, 22]
        assert sum(module["question_count"] for module in test["modules"]) == 98
        for module in test["modules"]:
            assert len(module["question_ids"]) == module["question_count"]
            assert set(module["question_ids"]) <= ids
            assigned.extend(module["question_ids"])
    assert len(assigned) == 392
    assert len(set(assigned)) == 392

    public = ROOT / "public"
    for page in public.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert "static/js/vendor/supabase-" in text, f"Supabase client missing from {page.name}"
        for script in re.findall(r'src="(static/js/[^"]+)"', text):
            assert (public / script).is_file(), f"Missing {script} referenced by {page.name}"
    runtime_files = [
        path for path in ROOT.rglob("*.py")
        if path.resolve() != Path(__file__).resolve() and "__pycache__" not in path.parts
    ]
    runtime_text = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in runtime_files)
    forbidden_sqlite_module = "sqlite" + "3"
    assert forbidden_sqlite_module not in runtime_text.lower(), "SQLite remains in Python runtime/scripts"

    for sql_file in sorted((ROOT / "migrations").glob("*.sql")):
        sql = sql_file.read_text(encoding="utf-8")
        assert sql.count("$$") % 2 == 0, f"Unbalanced dollar quotes in {sql_file.name}"
        if sql_file.name == "002_rls.sql":
            classes_policy = sql.split("create policy classes_manage", 1)[1].split("create policy memberships_read", 1)[0]
            assert "class_id" not in classes_policy, "classes_manage policy references a nonexistent class_id column"

    print("Greenbook project validation passed.")
    figures = [json.loads(row["figure"]) for row in rows if row.get("figure")]
    assert len(figures) == 126 and all(f.get("type") in {"chart", "bar", "table", "shape"} for f in figures)
    hidden = sum(row.get("hidden") == "true" for row in rows)
    print(f"Questions: 2,165 (1,535 English; 630 Math); {len(figures)} with figures; {hidden} hidden")
    print("Practice tests: 4 x 98 questions; 392 unique assigned questions")


if __name__ == "__main__":
    main()
