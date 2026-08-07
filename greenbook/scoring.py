from __future__ import annotations

from collections import defaultdict
from typing import Any


def score_section(correct: int, total: int) -> int:
    if total <= 0:
        return 200
    raw = 200 + 600 * (correct / total)
    return max(200, min(800, int(round(raw / 10.0) * 10)))


def grade_rows(rows: list[dict[str, Any]], question_ids: list[str], answers: dict[str, Any]) -> dict[str, Any]:
    by_id = {str(row["question_id"]): row for row in rows}
    missing = [qid for qid in question_ids if qid not in by_id]
    if missing:
        raise ValueError(f"Some questions were not found: {', '.join(missing[:5])}")

    details: list[dict[str, Any]] = []
    section_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    domain_counts: dict[str, dict[str, Any]] = defaultdict(lambda: {"correct": 0, "total": 0, "section": ""})

    for question_id in question_ids:
        row = by_id[question_id]
        submitted = str(answers.get(question_id, "") or "").upper()
        submitted = submitted if submitted in {"A", "B", "C", "D"} else ""
        is_correct = submitted == row["correct_answer"]
        section = "English" if row["test"] == "Reading and Writing" else "Math"
        section_counts[section]["total"] += 1
        section_counts[section]["correct"] += int(is_correct)
        domain_counts[row["domain"]]["total"] += 1
        domain_counts[row["domain"]]["correct"] += int(is_correct)
        domain_counts[row["domain"]]["section"] = section
        details.append({
            "question_id": question_id,
            "section": section,
            "domain": row["domain"],
            "skill": row["skill"],
            "difficulty": row["difficulty"],
            "submitted_answer": submitted or None,
            "correct_answer": row["correct_answer"],
            "correct": is_correct,
            "rationale": row["rationale"],
        })

    section_summary: dict[str, Any] = {}
    for section in ("English", "Math"):
        counts = section_counts.get(section, {"correct": 0, "total": 0})
        section_summary[section] = {
            **counts,
            "percentage": round(100 * counts["correct"] / counts["total"], 1) if counts["total"] else 0,
            "projected_score": score_section(counts["correct"], counts["total"]) if counts["total"] else None,
        }

    total_correct = sum(item["correct"] for item in section_counts.values())
    total_questions = sum(item["total"] for item in section_counts.values())
    domain_summary = [
        {
            "domain": domain,
            "section": counts["section"],
            "correct": counts["correct"],
            "total": counts["total"],
            "percentage": round(100 * counts["correct"] / counts["total"], 1),
        }
        for domain, counts in domain_counts.items()
    ]
    domain_summary.sort(key=lambda item: (item["section"], item["percentage"], item["domain"]))
    return {
        "correct": total_correct,
        "incorrect": total_questions - total_correct,
        "total": total_questions,
        "percentage": round(100 * total_correct / total_questions, 1) if total_questions else 0,
        "projected_total_score": sum(
            item["projected_score"] for item in section_summary.values() if item["projected_score"] is not None
        ),
        "section_summary": section_summary,
        "domain_summary": domain_summary,
        "details": details,
        "score_note": "Projected scores are Greenbook estimates and are not official SAT score conversions.",
    }
