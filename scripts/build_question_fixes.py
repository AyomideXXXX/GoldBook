#!/usr/bin/env python3
"""Rebuild GoldBook's question data and write migrations/007_figures.sql.

What it does
  * English: puts back apostrophes that were lost when the questions were exported
    ("Moore s" -> "Moore’s"); rebuilds 26 data tables as real tables from
    data/rebuilt_tables.json; hides questions whose graph was lost.
  * Math: writes expressions the normal way ("3x² + (-5)x + (7)" -> "3x² - 5x + 7")
    and hides two questions whose equation has no single answer.
  * Adds the 100 new figure questions from data/figure_questions.json.
  * Swaps hidden questions out of the practice tests for unused questions of the
    same section, skill and difficulty.

Writes data/questions_seed.csv.gz, data/practice_tests_seed.json and
migrations/007_figures.sql. Run from the project folder:
    python scripts/generate_figure_questions.py
    python scripts/build_question_fixes.py
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from greenbook.mathfmt import tidy  # noqa: E402

SEED = ROOT / "data" / "questions_seed.csv.gz"
TESTS = ROOT / "data" / "practice_tests_seed.json"
TABLES = ROOT / "data" / "rebuilt_tables.json"
FIGURES = ROOT / "data" / "figure_questions.json"
MIGRATION = ROOT / "migrations" / "007_figures.sql"

TEXT_FIELDS = ["passage", "prompt", "choice_a", "choice_b", "choice_c", "choice_d", "rationale"]
COLUMNS = ["question_id", "test", "domain", "skill", "difficulty", "passage", "prompt",
           "choice_a", "choice_b", "choice_c", "choice_d", "correct_answer", "rationale",
           "source_file", "raw_json", "updated_at", "figure", "hidden"]

# Questions whose graph or table could not be rebuilt from the text.
LOST_FIGURE = {"24c1b7e4", "4042ff0b"}
# Math questions whose equation is true for every x, so the keyed answer is wrong.
NO_SINGLE_ANSWER = {"math_22d49d7219cc", "math_f2fac0d360c7"}

# ---- apostrophes -----------------------------------------------------------
STRAY = re.compile(r"\s’\s")
FIXES = [
    (re.compile(r"(?<=[A-Za-zÀ-ÿ0-9\)]) s\b"), "’s"),
    (re.compile(r"(?<=n) t\b"), "’t"),
    (re.compile(r"\b(they|we|you|who|what|there) re\b", re.I), r"\1’re"),
    (re.compile(r"\b(I|we|you|they|who|would|could|should|might|must) ve\b", re.I), r"\1’ve"),
    (re.compile(r"\b(I|you|he|she|we|they|it|that|there) ll\b", re.I), r"\1’ll"),
    (re.compile(r"\b(I|you|he|she|we|they|it|that|there) d\b"), r"\1’d"),
    (re.compile(r"\bI m\b"), "I’m"),
]


def fix_apostrophes(text: str) -> str:
    out = STRAY.sub(" ", text)
    for pattern, repl in FIXES:
        out = pattern.sub(repl, out)
    return re.sub(r"[ \t]{2,}", " ", out)


def is_graph_question(row: dict) -> bool:
    text = (row["passage"] + " " + row["prompt"]).lower()
    return bool(re.search(r"\bgraph\b", text)) and "data" in row["prompt"].lower()


def main() -> None:
    with gzip.open(SEED, "rt", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if "hidden" in (reader.fieldnames or []):
            raise SystemExit("The seed has already been rebuilt; restore the original questions_seed.csv.gz first.")
        rows = list(reader)
    original = {r["question_id"]: dict(r) for r in rows}
    tables = {t["id"]: t for t in json.loads(TABLES.read_text(encoding="utf-8"))}

    hidden: set[str] = set()
    for r in rows:
        r.setdefault("figure", "")
        r["hidden"] = "false"
        qid = r["question_id"]
        if r["test"] == "Math":
            for f in TEXT_FIELDS:
                r[f] = tidy(r[f])
            if qid in NO_SINGLE_ANSWER:
                hidden.add(qid)
            continue
        # English
        punctuation_item = r["skill"] in {"Boundaries", "Form, Structure, and Sense"}
        for f in TEXT_FIELDS:
            if punctuation_item and f.startswith("choice_"):
                continue  # these choices test punctuation itself; leave them exactly as written
            r[f] = fix_apostrophes(r[f])
        if qid in tables:
            t = tables[qid]
            start = r["passage"].find(t["start"])
            if start < 0:
                raise SystemExit(f"Table start phrase not found for {qid}")
            r["passage"] = r["passage"][start:].strip()
            fig = {"type": "table", "title": t["title"], "columns": t["columns"], "rows": t["rows"]}
            if t.get("note"):
                fig["note"] = t["note"]
            r["figure"] = json.dumps(fig, ensure_ascii=False)
        elif qid in LOST_FIGURE or is_graph_question(r):
            hidden.add(qid)

    for r in rows:
        if r["question_id"] in hidden:
            r["hidden"] = "true"

    new_rows = []
    for q in json.loads(FIGURES.read_text(encoding="utf-8")):
        row = {c: "" for c in COLUMNS}
        row.update({k: v for k, v in q.items() if k in COLUMNS and k != "figure"})
        row["figure"] = json.dumps(q["figure"], ensure_ascii=False)
        row["hidden"] = "false"
        row["raw_json"] = ""
        row["updated_at"] = "2026-12-28T00:00:00+00:00"
        new_rows.append(row)
    known = {r["question_id"] for r in rows}
    new_rows = [r for r in new_rows if r["question_id"] not in known]
    all_rows = rows + new_rows

    # ---- practice tests: swap hidden questions for unused look-alikes -------
    tests = json.loads(TESTS.read_text(encoding="utf-8"))
    by_id = {r["question_id"]: r for r in all_rows}
    used = {qid for t in tests["tests"] for m in t["modules"] for qid in m["question_ids"]}
    swaps: list[tuple[str, str]] = []
    for t in tests["tests"]:
        for m in t["modules"]:
            for i, qid in enumerate(m["question_ids"]):
                if qid not in hidden:
                    continue
                old = by_id[qid]
                def match(level):
                    keys = ["test", "domain", "skill", "difficulty"][:level]
                    return sorted(
                        r["question_id"] for r in rows
                        if r["question_id"] not in used and r["hidden"] == "false"
                        and all(r[k] == old[k] for k in keys)
                        and not (r["test"] != "Math" and "graph" in (r["passage"] + r["prompt"]).lower())
                    )
                pool = match(4) or match(3) or match(2)
                if not pool:
                    raise SystemExit(f"No replacement found for {qid}")
                new = pool[0]
                used.add(new)
                m["question_ids"][i] = new
                swaps.append((qid, new))
    TESTS.write_text(json.dumps(tests, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ---- seed CSV -----------------------------------------------------------
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for r in all_rows:
        writer.writerow({c: r.get(c, "") for c in COLUMNS})
    with gzip.open(SEED, "wt", encoding="utf-8", newline="") as fh:
        fh.write(buf.getvalue())

    # ---- migration ----------------------------------------------------------
    def lit(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    head = [
        "-- GoldBook 007: figures for questions, rebuilt tables, hidden lost-graph questions, 100 new graph questions.",
        "-- Generated by scripts/build_question_fixes.py. Safe to run more than once.",
        "-- Run this BEFORE pushing the code that uses the new columns.",
        "begin;",
        "",
        "alter table public.questions add column if not exists figure jsonb;",
        "alter table public.questions add column if not exists hidden boolean not null default false;",
        "create index if not exists questions_visible_idx on public.questions (test, difficulty, domain, skill) where not hidden;",
        "",
        "-- 1. English questions whose table is rebuilt as a real table",
    ]
    cleanup: list[str] = []
    changed = 0
    for r in rows:
        before = original[r["question_id"]]
        sets = [f"{f} = {lit(r[f])}" for f in TEXT_FIELDS if r[f] != before[f]]
        if r["figure"]:
            sets.append(f"figure = {lit(r['figure'])}::jsonb")
        if not sets:
            continue
        changed += 1
        stmt = f"update public.questions set {', '.join(sets)}, updated_at = now() where question_id = {lit(r['question_id'])};"
        (head if r["figure"] else cleanup).append(stmt)
    head += ["", "-- 2. Questions whose figure was lost (or whose answer is wrong) are hidden, not deleted",
             f"update public.questions set hidden = true where question_id in ({', '.join(lit(q) for q in sorted(hidden))});",
             "", "-- 3. New questions with graphs, charts, tables and diagrams"]
    for r in new_rows:
        vals = [lit(r[c]) for c in ["question_id", "test", "domain", "skill", "difficulty", "passage", "prompt",
                                     "choice_a", "choice_b", "choice_c", "choice_d", "correct_answer", "rationale", "source_file"]]
        head.append(
            "insert into public.questions (question_id, test, domain, skill, difficulty, passage, prompt, choice_a, choice_b, "
            "choice_c, choice_d, correct_answer, rationale, source_file, figure, hidden) values ("
            + ", ".join(vals) + f", {lit(r['figure'])}::jsonb, false) on conflict (question_id) do update set "
            "passage = excluded.passage, prompt = excluded.prompt, choice_a = excluded.choice_a, choice_b = excluded.choice_b, "
            "choice_c = excluded.choice_c, choice_d = excluded.choice_d, correct_answer = excluded.correct_answer, "
            "rationale = excluded.rationale, figure = excluded.figure, hidden = false, updated_at = now();"
        )
    head += ["", "-- 4. Practice tests: swap hidden questions for unused ones of the same skill and difficulty"]
    for old, new in swaps:
        head.append(f"update public.practice_test_questions set question_id = {lit(new)} where question_id = {lit(old)};")
    head += ["", "commit;", ""]
    MIGRATION.write_text("\n".join(head), encoding="utf-8")

    half = len(cleanup) // 2
    for n, part in ((8, cleanup[:half]), (9, cleanup[half:])):
        path = ROOT / "migrations" / f"00{n}_question_text_cleanup_part{n - 7}.sql"
        body = [f"-- GoldBook 00{n}: question text clean-up, part {n - 7} of 2 (apostrophes in English, maths written normally).",
                "-- Generated by scripts/build_question_fixes.py. Safe to run more than once.", "begin;", *part, "commit;", ""]
        path.write_text("\n".join(body), encoding="utf-8")
        print(f"Wrote {path.name} ({path.stat().st_size // 1024} KB)")

    print(f"Rows cleaned: {changed}; hidden: {len(hidden)}; new: {len(new_rows)}; practice-test swaps: {len(swaps)}")
    print(f"Wrote {SEED.name}, {TESTS.name}, {MIGRATION.name} ({MIGRATION.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
