from __future__ import annotations

import random
from collections import defaultdict
from typing import Any


def section_test_name(section: str | None) -> str | None:
    if not section:
        return None
    normalized = section.strip().lower()
    if normalized in {"english", "reading and writing", "reading", "r&w"}:
        return "Reading and Writing"
    if normalized in {"math", "mathematics", "maths"}:
        return "Math"
    return None


def public_question(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "question_id": row["question_id"],
        "section": "English" if row["test"] == "Reading and Writing" else "Math",
        "test": row["test"],
        "domain": row["domain"],
        "skill": row["skill"],
        "difficulty": row["difficulty"],
        "passage": row["passage"],
        "prompt": row["prompt"],
        "choices": {
            "A": row["choice_a"],
            "B": row["choice_b"],
            "C": row["choice_c"],
            "D": row["choice_d"],
        },
        "figure": row.get("figure"),
    }


def balanced_sample(rows: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    secure_random = random.SystemRandom()
    rows = list(rows)
    secure_random.shuffle(rows)
    grouped: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["difficulty"]][row["domain"]].append(row)
    targets = {"Easy": 7, "Medium": 7, "Hard": 6} if count == 20 else {
        "Easy": count // 3,
        "Medium": count // 3,
        "Hard": count - 2 * (count // 3),
    }
    selected: list[dict[str, Any]] = []
    usage: dict[str, int] = defaultdict(int)
    for difficulty, target in targets.items():
        for _ in range(target):
            available = [domain for domain, items in grouped[difficulty].items() if items]
            if not available:
                break
            lowest = min(usage[domain] for domain in available)
            domain = secure_random.choice([domain for domain in available if usage[domain] == lowest])
            selected.append(grouped[difficulty][domain].pop())
            usage[domain] += 1
    if len(selected) < count:
        used = {row["question_id"] for row in selected}
        selected.extend([row for row in rows if row["question_id"] not in used][: count - len(selected)])
    secure_random.shuffle(selected)
    return [public_question(row) for row in selected[:count]]
