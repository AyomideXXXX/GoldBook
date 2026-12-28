from __future__ import annotations

import json
import re
import os
import secrets
import string
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, g, jsonify, redirect, request, send_from_directory

from greenbook.auth import load_current_user, profile_payload, require_auth, require_roles
from greenbook.config import (
    EDUCATOR_INVITE_CODE,
    PUBLIC_DIR,
    SITE_URL,
    SUPABASE_PUBLISHABLE_KEY,
    SUPABASE_URL,
    missing_runtime_settings,
)
from greenbook.db import close_request_connection, connection
from greenbook.questions import balanced_sample, public_question, section_test_name
from greenbook.scoring import grade_rows
from greenbook import whatsapp

app = Flask(__name__, static_folder=str(PUBLIC_DIR), static_url_path="")
app.config["JSON_SORT_KEYS"] = False
app.config["MAX_CONTENT_LENGTH"] = 2_000_000

QUESTION_GRADE_COLUMNS = "question_id, test, domain, skill, difficulty, correct_answer, rationale"
QUESTION_PUBLIC_COLUMNS = (
    "question_id, test, domain, skill, difficulty, passage, prompt, "
    "choice_a, choice_b, choice_c, choice_d, figure"
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def json_body() -> dict[str, Any]:
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object")
    return payload


def format_datetime(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def safe_int(value: Any, default: int | None = None) -> int | None:
    if value in (None, ""):
        return default
    return int(value)


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, ""):
        return default
    return float(value)


def unique_code(prefix: str = "GB") -> str:
    alphabet = string.ascii_uppercase + string.digits
    return f"{prefix}-" + "".join(secrets.choice(alphabet) for _ in range(7))


def owns_class(conn: Any, profile: dict[str, Any], class_id: Any) -> bool:
    if not class_id:
        return True
    if profile.get("role") == "admin":
        return bool(conn.execute("select 1 from public.classes where id = %s", (class_id,)).fetchone())
    return bool(conn.execute(
        "select 1 from public.classes where id = %s and educator_id = %s",
        (class_id, profile["id"]),
    ).fetchone())


def fetch_grade_rows(conn: Any, question_ids: list[str]) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"select {QUESTION_GRADE_COLUMNS} from public.questions where question_id = any(%s)",
        (question_ids,),
    ).fetchall()
    return [dict(row) for row in rows]


def require_configured() -> tuple[Any, int] | None:
    missing = missing_runtime_settings()
    if missing:
        return jsonify(error="GoldBook is not configured", missing=missing), 503
    return None


@app.before_request
def configuration_guard():
    if request.path in {"/api/config", "/api/health"} or not request.path.startswith("/api/"):
        return None
    return require_configured()


@app.teardown_appcontext
def teardown_database(_error=None):
    close_request_connection()


@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.path == "/api/config":
        # The project URL and publishable key are public client configuration.
        # A short cache avoids a serverless round-trip on every page navigation.
        response.headers["Cache-Control"] = "public, max-age=300"
    elif request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(ValueError)
def handle_value_error(error: ValueError):
    return jsonify(error=str(error)), 400


@app.errorhandler(Exception)
def handle_unexpected(error: Exception):
    app.logger.exception("Unhandled GoldBook error")

    return jsonify(
        error=type(error).__name__,
        message=str(error),
    ), 500


@app.get("/")
def index():
    return redirect("/login.html", code=302)


@app.get("/api/config")
def api_config():
    return jsonify(
        supabaseUrl=SUPABASE_URL,
        supabasePublishableKey=SUPABASE_PUBLISHABLE_KEY,
        siteUrl=SITE_URL,
        configured=not missing_runtime_settings(),
        missing=missing_runtime_settings(),
    )


@app.get("/api/health")
def api_health():
    missing = missing_runtime_settings()
    if missing:
        return jsonify(status="configuration-required", missing=missing), 503
    with connection() as conn:
        counts = conn.execute(
            "select test, count(*)::int as count from public.questions where not hidden group by test order by test"
        ).fetchall()
    return jsonify(status="ok", database="postgresql", questions={row["test"]: row["count"] for row in counts})


@app.get("/api/me")
@require_auth
def api_me():
    auth_user, profile = load_current_user()
    with connection() as conn:
        memberships = conn.execute(
            """
            select c.id, c.name, c.code, c.educator_id
            from public.class_memberships cm
            join public.classes c on c.id = cm.class_id
            where cm.student_id = %s and cm.status = 'active'
            order by c.name
            """,
            (profile["id"],),
        ).fetchall()
        owned_classes = []
        if profile["role"] in ("educator", "admin"):
            owned_classes = conn.execute(
                "select id, name, code from public.classes where educator_id = %s order by name",
                (profile["id"],),
            ).fetchall()
    return jsonify(
        user=profile_payload(profile),
        emailConfirmed=bool(auth_user.get("email_confirmed_at")),
        classes=[{**dict(row), "id": str(row["id"]), "educator_id": str(row["educator_id"])} for row in memberships],
        ownedClasses=[{**dict(row), "id": str(row["id"])} for row in owned_classes],
    )


@app.route("/api/profile", methods=["GET", "PUT"])
@require_auth
def api_profile():
    _, profile = load_current_user()
    if request.method == "GET":
        return jsonify(profile=profile_payload(profile))
    body = json_body()
    updates: dict[str, Any] = {}
    mapping = {
        "name": "full_name",
        "schoolName": "school_name",
        "graduationYear": "graduation_year",
        "gpa": "gpa",
        "waecScores": "waec_scores",
        "preferences": "preferences",
    }
    for source, target in mapping.items():
        if source in body:
            updates[target] = body[source]
    if "graduation_year" in updates and updates["graduation_year"] not in (None, ""):
        updates["graduation_year"] = int(updates["graduation_year"])
    if "gpa" in updates and updates["gpa"] not in (None, ""):
        updates["gpa"] = float(updates["gpa"])
        if not 0 <= updates["gpa"] <= 4:
            raise ValueError("GPA must be between 0 and 4")
    elif updates.get("gpa") == "":
        updates["gpa"] = None
    if "waec_scores" in updates and not isinstance(updates["waec_scores"], dict):
        raise ValueError("waecScores must be an object")
    if "preferences" in updates and not isinstance(updates["preferences"], dict):
        raise ValueError("preferences must be an object")
    if not updates:
        return jsonify(profile=profile_payload(profile))
    columns = list(updates)
    values = [json.dumps(updates[column]) if column in {"waec_scores", "preferences"} else updates[column] for column in columns]
    set_sql = ", ".join(f"{column} = %s" for column in columns)
    with connection() as conn:
        updated = conn.execute(
            f"update public.profiles set {set_sql} where id = %s returning *",
            (*values, profile["id"]),
        ).fetchone()
    g.profile = dict(updated)
    return jsonify(profile=profile_payload(dict(updated)))


@app.post("/api/auth/validate-educator-invite")
def api_validate_educator_invite():
    body = json_body()
    code = str(body.get("inviteCode", "")).strip()
    if not EDUCATOR_INVITE_CODE:
        return jsonify(error="Educator invitations are disabled. Ask an administrator to provision the account."), 403
    if not code or not secrets.compare_digest(code, EDUCATOR_INVITE_CODE):
        return jsonify(error="The educator invite code is invalid."), 403
    return jsonify(valid=True)


@app.post("/api/auth/claim-educator")
@require_auth
def api_claim_educator():
    _, profile = load_current_user()
    body = json_body()
    code = str(body.get("inviteCode", "")).strip()
    if not EDUCATOR_INVITE_CODE:
        return jsonify(error="Educator invite claims are disabled. Ask an administrator to provision the account."), 403
    if not secrets.compare_digest(code, EDUCATOR_INVITE_CODE):
        return jsonify(error="The educator invite code is invalid."), 403
    with connection() as conn:
        updated = conn.execute(
            "update public.profiles set role = 'educator' where id = %s returning *",
            (profile["id"],),
        ).fetchone()
    g.profile = dict(updated)
    return jsonify(user=profile_payload(dict(updated)))


@app.get("/api/meta")
@require_auth
def api_meta():
    with connection() as conn:
        counts = conn.execute("select test, count(*)::int as count from public.questions where not hidden group by test").fetchall()
    by_test = {row["test"]: row["count"] for row in counts}
    return jsonify(
        sections={"English": by_test.get("Reading and Writing", 0), "Math": by_test.get("Math", 0)},
        diagnostic={"English": 20, "Math": 20, "total": 40},
        practice_test={"English": 54, "Math": 44, "total": 98, "max_score": 1600},
        score_note="Scores are GoldBook projections, not official SAT scores.",
    )


@app.get("/api/filters")
@require_auth
def api_filters():
    test_name = section_test_name(request.args.get("section"))
    params: list[Any] = []
    where = "where not hidden"
    if test_name:
        where = "where not hidden and test = %s"
        params.append(test_name)
    with connection() as conn:
        rows = conn.execute(
            f"""
            select test, domain, skill, difficulty, count(*)::int as count
            from public.questions {where}
            group by test, domain, skill, difficulty
            order by test, domain, skill, difficulty
            """,
            params,
        ).fetchall()
    sections: dict[str, Any] = {}
    for row in rows:
        label = "English" if row["test"] == "Reading and Writing" else "Math"
        section = sections.setdefault(label, {"domains": {}, "difficulties": set(), "count": 0})
        domain = section["domains"].setdefault(row["domain"], {"skills": set(), "count": 0})
        domain["skills"].add(row["skill"])
        domain["count"] += row["count"]
        section["difficulties"].add(row["difficulty"])
        section["count"] += row["count"]
    order = {"Easy": 0, "Medium": 1, "Hard": 2}
    for section in sections.values():
        section["difficulties"] = sorted(section["difficulties"], key=lambda value: order.get(value, 99))
        for domain in section["domains"].values():
            domain["skills"] = sorted(domain["skills"])
        section["domains"] = dict(sorted(section["domains"].items()))
    return jsonify(sections=sections)


@app.get("/api/questions/<question_id>")
@require_auth
def api_question_by_id(question_id: str):
    with connection() as conn:
        row = conn.execute(
            f"select {QUESTION_PUBLIC_COLUMNS} from public.questions where question_id = %s",
            (question_id,),
        ).fetchone()
    if row is None:
        return jsonify(error="Question not found"), 404
    return jsonify(question=public_question(dict(row)))


@app.get("/api/question-bank/random")
@require_auth
def api_random_question():
    test_name = section_test_name(request.args.get("section", "English"))
    if test_name is None:
        return jsonify(error="section must be English or Math"), 400
    conditions = ["test = %s", "not hidden"]
    params: list[Any] = [test_name]
    for field in ("domain", "skill", "difficulty"):
        value = request.args.get(field, "").strip()
        if value:
            conditions.append(f"{field} = %s")
            params.append(value)
    where = " and ".join(conditions)
    with connection() as conn:
        available = conn.execute(f"select count(*)::int as count from public.questions where {where}", params).fetchone()["count"]
        row = conn.execute(
            f"select {QUESTION_PUBLIC_COLUMNS} from public.questions where {where} order by random() limit 1",
            params,
        ).fetchone()
    if row is None:
        return jsonify(error="No questions match those filters", available=0), 404
    return jsonify(question=public_question(dict(row)), available=available)


@app.get("/api/diagnostic/new")
@require_auth
def api_diagnostic():
    with connection() as conn:
        english_rows = conn.execute(f"select {QUESTION_PUBLIC_COLUMNS} from public.questions where test = 'Reading and Writing' and not hidden").fetchall()
        math_rows = conn.execute(f"select {QUESTION_PUBLIC_COLUMNS} from public.questions where test = 'Math' and not hidden").fetchall()
    return jsonify(
        title="40-Question Diagnostic",
        score_note="Projected section scores use a transparent 200–800 GoldBook scale and are not official SAT scores.",
        sections=[
            {"name": "English", "questions": balanced_sample([dict(row) for row in english_rows], 20)},
            {"name": "Math", "questions": balanced_sample([dict(row) for row in math_rows], 20)},
        ],
        total_questions=40,
    )


@app.get("/api/practice-tests")
@require_auth
def api_practice_tests():
    _, profile = load_current_user()
    user_id = profile["id"]
    with connection() as conn:
        tests = conn.execute(
            "select id, title, description, total_questions, max_score from public.practice_tests where is_active order by id"
        ).fetchall()
        modules = conn.execute(
            """
            select practice_test_id, module_key, section, title, question_count, recommended_minutes, module_order
            from public.practice_test_modules order by practice_test_id, module_order
            """
        ).fetchall()
        saved_row = conn.execute(
            "select payload from public.user_state where user_id = %s and state_key = 'current-practice-test'",
            (user_id,),
        ).fetchone()
        completion_rows = conn.execute(
            """
            select assessment_type, title, percentage, total_score, completed_at, metadata
            from public.assessment_results
            where user_id = %s and assessment_type = 'practice-test'
            order by completed_at desc
            """,
            (user_id,),
        ).fetchall()

    module_map: dict[int, list[dict[str, Any]]] = {}
    for module in modules:
        module_map.setdefault(module["practice_test_id"], []).append({
            "key": module["module_key"],
            "section": module["section"],
            "title": module["title"],
            "question_count": module["question_count"],
            "recommended_minutes": module["recommended_minutes"],
        })

    activities = []
    for row in completion_rows:
        metadata = row.get("metadata") or {}
        activities.append({
            "type": row["assessment_type"],
            "testId": metadata.get("testId"),
            "title": row["title"],
            "percentage": float(row["percentage"]),
            "totalScore": row["total_score"],
            "completedAt": format_datetime(row["completed_at"]),
        })

    return jsonify(
        tests=[{
            "id": test["id"],
            "title": test["title"],
            "description": test["description"],
            "total_questions": test["total_questions"],
            "max_score": test["max_score"],
            "modules": module_map.get(test["id"], []),
        } for test in tests],
        currentState=saved_row["payload"] if saved_row else None,
        activities=activities,
    )


@app.get("/api/practice-tests/<int:test_id>")
@require_auth
def api_practice_test(test_id: int):
    with connection() as conn:
        test = conn.execute(
            "select id, title, description, total_questions, max_score from public.practice_tests where id = %s and is_active",
            (test_id,),
        ).fetchone()
        if test is None:
            return jsonify(error="Practice test not found"), 404

        rows = conn.execute(
            f"""
            select pm.module_key, pm.section, pm.title as module_title, pm.question_count,
                   pm.recommended_minutes, pm.module_order, ptq.question_order,
                   {', '.join('q.' + col.strip() for col in QUESTION_PUBLIC_COLUMNS.split(','))}
            from public.practice_test_modules pm
            join public.practice_test_questions ptq on ptq.module_id = pm.id
            join public.questions q on q.question_id = ptq.question_id
            where pm.practice_test_id = %s
            order by pm.module_order, ptq.question_order
            """,
            (test_id,),
        ).fetchall()

    module_map: dict[str, dict[str, Any]] = {}
    module_order: list[str] = []
    for row in rows:
        key = row["module_key"]
        if key not in module_map:
            module_order.append(key)
            module_map[key] = {
                "key": key,
                "section": row["section"],
                "title": row["module_title"],
                "question_count": row["question_count"],
                "recommended_minutes": row["recommended_minutes"],
                "questions": [],
            }
        question_row = {column.strip(): row[column.strip()] for column in QUESTION_PUBLIC_COLUMNS.split(',')}
        module_map[key]["questions"].append(public_question(question_row))

    modules = [module_map[key] for key in module_order]
    return jsonify(
        id=test["id"],
        title=test["title"],
        description=test["description"],
        total_questions=test["total_questions"],
        max_score=test["max_score"],
        score_note="This GoldBook projection is not an official SAT conversion.",
        modules=modules,
    )


@app.post("/api/grade")
@require_auth
def api_grade():
    body = json_body()
    question_ids = body.get("question_ids")
    answers = body.get("answers")
    if not isinstance(question_ids, list) or not question_ids or not all(isinstance(item, str) for item in question_ids):
        raise ValueError("question_ids must be a non-empty list of strings")
    if len(question_ids) > 200:
        raise ValueError("Too many questions in one grading request")
    if len(set(question_ids)) != len(question_ids):
        raise ValueError("question_ids must not contain duplicates")
    if not isinstance(answers, dict):
        raise ValueError("answers must be an object keyed by question_id")
    with connection() as conn:
        rows = fetch_grade_rows(conn, question_ids)
    try:
        return jsonify(grade_rows(rows, question_ids, answers))
    except ValueError as error:
        return jsonify(error=str(error)), 400


def result_to_activity(result: dict[str, Any], details: list[dict[str, Any]]) -> dict[str, Any]:
    metadata = result.get("metadata") or {}
    return {
        "id": str(result["id"]),
        "type": result["assessment_type"],
        "testId": metadata.get("testId"),
        "title": result["title"],
        "correct": result["correct_count"],
        "total": result["total_count"],
        "percentage": float(result["percentage"]),
        "totalScore": result.get("total_score"),
        "englishScore": result.get("english_score"),
        "mathScore": result.get("math_score"),
        "durationSeconds": result.get("duration_seconds"),
        "completedAt": format_datetime(result.get("completed_at")),
        "domainSummary": metadata.get("domainSummary", []),
        "details": details,
    }


@app.route("/api/activity", methods=["GET", "POST", "DELETE"])
@require_auth
def api_activity():
    _, profile = load_current_user()
    user_id = profile["id"]

    if request.method == "DELETE":
        with connection() as conn:
            conn.execute(
                "update public.assignment_submissions set result_id = null where student_id = %s",
                (user_id,),
            )
            conn.execute(
                "delete from public.assessment_results where user_id = %s",
                (user_id,),
            )
            conn.execute(
                "update public.profiles set projected_english = null, projected_math = null where id = %s",
                (user_id,),
            )
        return jsonify(ok=True)

    if request.method == "GET":
        limit = min(200, max(1, int(request.args.get("limit", "100"))))
        with connection() as conn:
            results = conn.execute(
                "select * from public.assessment_results where user_id = %s order by completed_at desc limit %s",
                (user_id, limit),
            ).fetchall()

            result_ids = [row["id"] for row in results]
            attempts = []

            if result_ids:
                attempts = conn.execute(
                    """
                    select qa.result_id, qa.question_id,
                           case when q.test = 'Reading and Writing' then 'English' else 'Math' end as section,
                           q.domain, q.skill, q.difficulty,
                           qa.selected_answer as submitted_answer,
                           qa.correct
                    from public.question_attempts qa
                    join public.questions q on q.question_id = qa.question_id
                    where qa.result_id = any(%s)
                    order by qa.attempted_at, qa.id
                    """,
                    (result_ids,),
                ).fetchall()

        by_result: dict[str, list[dict[str, Any]]] = {}

        for attempt in attempts:
            by_result.setdefault(str(attempt["result_id"]), []).append(
                {
                    "question_id": attempt["question_id"],
                    "section": attempt["section"],
                    "domain": attempt["domain"],
                    "skill": attempt["skill"],
                    "difficulty": attempt["difficulty"],
                    "submitted_answer": attempt["submitted_answer"],
                    "correct": attempt["correct"],
                }
            )

        return jsonify(
            activities=[
                result_to_activity(
                    dict(row),
                    by_result.get(str(row["id"]), []),
                )
                for row in results
            ]
        )

    body = json_body()
    activity_type = str(body.get("type", "")).strip()

    if activity_type not in {
        "diagnostic",
        "practice-test",
        "question-bank",
        "revisitor",
        "assignment",
    }:
        raise ValueError("Unsupported activity type")

    title = str(body.get("title") or "GoldBook activity").strip()[:250]
    details_input = body.get("details")

    if not isinstance(details_input, list) or not details_input:
        raise ValueError("Activity details are required")

    question_ids = [
        str(item.get("question_id", ""))
        for item in details_input
        if isinstance(item, dict)
    ]

    if not question_ids or any(not value for value in question_ids):
        raise ValueError("Every activity detail must include question_id")

    if len(question_ids) > 200:
        raise ValueError("Too many questions in one activity")

    if len(set(question_ids)) != len(question_ids):
        raise ValueError("Activity details must not contain duplicate question IDs")

    answers = {
        str(item["question_id"]): item.get("submitted_answer")
        for item in details_input
        if isinstance(item, dict)
    }

    with connection() as conn:
        rows = fetch_grade_rows(conn, question_ids)
        grade = grade_rows(rows, question_ids, answers)

        english_score = (
            grade["section_summary"]["English"]["projected_score"]
            if activity_type in {"diagnostic", "practice-test"}
            else None
        )

        math_score = (
            grade["section_summary"]["Math"]["projected_score"]
            if activity_type in {"diagnostic", "practice-test"}
            else None
        )

        total_score = (
            grade["projected_total_score"]
            if english_score is not None and math_score is not None
            else None
        )

        metadata = {
            "testId": body.get("testId"),
            "domainSummary": grade["domain_summary"],
            "clientMetadata": (
                body.get("metadata")
                if isinstance(body.get("metadata"), dict)
                else {}
            ),
        }

        result = conn.execute(
            """
            insert into public.assessment_results
              (user_id, assessment_type, title, correct_count, total_count, percentage,
               english_score, math_score, total_score, duration_seconds, metadata)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            returning *
            """,
            (
                user_id,
                activity_type,
                title,
                grade["correct"],
                grade["total"],
                grade["percentage"],
                english_score,
                math_score,
                total_score,
                safe_int(body.get("durationSeconds")),
                json.dumps(metadata),
            ),
        ).fetchone()

        with conn.cursor() as cur:
            cur.executemany(
                """
                insert into public.question_attempts
                  (user_id, result_id, question_id, selected_answer, correct, activity_type)
                values (%s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        user_id,
                        result["id"],
                        detail["question_id"],
                        detail["submitted_answer"],
                        detail["correct"],
                        activity_type,
                    )
                    for detail in grade["details"]
                ],
            )

        if (
            activity_type in {"diagnostic", "practice-test"}
            and english_score is not None
            and math_score is not None
        ):
            conn.execute(
                "update public.profiles set projected_english = %s, projected_math = %s where id = %s",
                (english_score, math_score, user_id),
            )

    activity = result_to_activity(
        dict(result),
        [
            {
                key: detail[key]
                for key in (
                    "question_id",
                    "section",
                    "domain",
                    "skill",
                    "difficulty",
                    "submitted_answer",
                    "correct",
                )
            }
            for detail in grade["details"]
        ],
    )

    return jsonify(activity=activity, grade=grade), 201


@app.get("/api/dashboard")
@require_auth
def api_dashboard():
    _, profile = load_current_user()
    user_id = profile["id"]
    with connection() as conn:
        summary = conn.execute(
            """
            select count(*)::int as attempted,
                   count(*) filter (where correct)::int as correct,
                   round(100.0 * count(*) filter (where correct) / nullif(count(*), 0), 1) as percentage
            from public.question_attempts where user_id = %s and selected_answer is not null
            """,
            (user_id,),
        ).fetchone()
        sections = conn.execute(
            """
            select case when q.test = 'Reading and Writing' then 'English' else 'Math' end as section,
                   count(*)::int as total,
                   count(*) filter (where qa.correct)::int as correct,
                   round(100.0 * count(*) filter (where qa.correct) / nullif(count(*), 0), 1) as percentage
            from public.question_attempts qa join public.questions q on q.question_id = qa.question_id
            where qa.user_id = %s and qa.selected_answer is not null group by 1 order by 1
            """,
            (user_id,),
        ).fetchall()
        domains = conn.execute(
            """
            select case when q.test = 'Reading and Writing' then 'English' else 'Math' end as section,
                   q.domain, count(*)::int as total,
                   count(*) filter (where qa.correct)::int as correct,
                   round(100.0 * count(*) filter (where qa.correct) / nullif(count(*), 0), 1) as percentage
            from public.question_attempts qa join public.questions q on q.question_id = qa.question_id
            where qa.user_id = %s and qa.selected_answer is not null group by 1, q.domain order by percentage, q.domain
            """,
            (user_id,),
        ).fetchall()
        activities = conn.execute(
            "select * from public.assessment_results where user_id = %s order by completed_at desc limit 8",
            (user_id,),
        ).fetchall()
        fresh_profile = conn.execute("select * from public.profiles where id = %s", (user_id,)).fetchone()
    return jsonify(
        summary={
            "attempted": summary["attempted"],
            "correct": summary["correct"],
            "missed": summary["attempted"] - summary["correct"],
            "percentage": float(summary["percentage"]) if summary["percentage"] is not None else None,
        },
        projected={
            "English": fresh_profile["projected_english"],
            "Math": fresh_profile["projected_math"],
            "total": (fresh_profile["projected_english"] + fresh_profile["projected_math"])
            if fresh_profile["projected_english"] and fresh_profile["projected_math"] else None,
        },
        sections=[{**dict(row), "percentage": float(row["percentage"]) if row["percentage"] is not None else None} for row in sections],
        domains=[{**dict(row), "percentage": float(row["percentage"])} for row in domains],
        activities=[result_to_activity(dict(row), []) for row in activities],
    )


@app.get("/api/revisitor")
@require_auth
def api_revisitor():
    _, profile = load_current_user()
    with connection() as conn:
        rows = conn.execute(
            """
            with attempts as (
              select qa.*,
                     case when q.test = 'Reading and Writing' then 'English' else 'Math' end as section,
                     q.domain, q.skill, q.difficulty,
                     row_number() over (partition by qa.question_id order by qa.attempted_at desc, qa.id desc) as latest_rank,
                     count(*) filter (where not qa.correct) over (partition by qa.question_id) as wrong_count,
                     min(qa.attempted_at) filter (where not qa.correct) over (partition by qa.question_id) as first_wrong_at,
                     max(qa.attempted_at) filter (where not qa.correct) over (partition by qa.question_id) as last_wrong_at
              from public.question_attempts qa
              join public.questions q on q.question_id = qa.question_id
              where qa.user_id = %s and qa.selected_answer is not null and not q.hidden
            )
            select question_id, section, domain, skill, difficulty, wrong_count,
                   first_wrong_at, last_wrong_at, attempted_at as latest_attempt_at, correct as latest_correct
            from attempts where latest_rank = 1 and wrong_count > 0
            order by last_wrong_at desc
            """,
            (profile["id"],),
        ).fetchall()
    return jsonify(records=[{
        "question_id": row["question_id"],
        "section": row["section"],
        "domain": row["domain"],
        "skill": row["skill"],
        "difficulty": row["difficulty"],
        "wrongCount": row["wrong_count"],
        "firstWrongAt": format_datetime(row["first_wrong_at"]),
        "lastWrongAt": format_datetime(row["last_wrong_at"]),
        "latestAttemptAt": format_datetime(row["latest_attempt_at"]),
        "latestCorrect": row["latest_correct"],
        "status": "mastered" if row["latest_correct"] else "needs-review",
    } for row in rows])


@app.route("/api/scholar-profile", methods=["GET", "PUT"])
@require_auth
def api_scholar_profile():
    _, profile = load_current_user()
    if request.method == "PUT":
        body = json_body()
        gpa = safe_float(body.get("gpa"))
        if gpa is not None and not 0 <= gpa <= 4:
            raise ValueError("GPA must be between 0 and 4")
        waec = body.get("waecScores") or {}
        preferences = body.get("preferences") or profile.get("preferences") or {}
        if not isinstance(waec, dict) or not isinstance(preferences, dict):
            raise ValueError("Invalid ScholarFind profile")
        with connection() as conn:
            profile = conn.execute(
                """
                update public.profiles set gpa = %s, waec_scores = %s::jsonb, preferences = %s::jsonb
                where id = %s returning *
                """,
                (gpa, json.dumps(waec), json.dumps(preferences), profile["id"]),
            ).fetchone()
    with connection() as conn:
        fresh = conn.execute("select * from public.profiles where id = %s", (profile["id"],)).fetchone()
        schools = conn.execute(
            "select school_id, notes, saved_at from public.saved_schools where user_id = %s order by saved_at desc",
            (profile["id"],),
        ).fetchall()
    projected_total = None
    if fresh["projected_english"] and fresh["projected_math"]:
        projected_total = fresh["projected_english"] + fresh["projected_math"]
    return jsonify(
        profile={
            "sat": projected_total,
            "gpa": float(fresh["gpa"]) if fresh["gpa"] is not None else None,
            "waecScores": fresh["waec_scores"] or {},
            "preferences": fresh["preferences"] or {},
            "projectedEnglish": fresh["projected_english"],
            "projectedMath": fresh["projected_math"],
        },
        savedSchools=[{"schoolId": row["school_id"], "notes": row["notes"], "savedAt": format_datetime(row["saved_at"])} for row in schools],
    )


@app.route("/api/saved-schools/<school_id>", methods=["PUT", "DELETE"])
@require_auth
def api_saved_school(school_id: str):
    _, profile = load_current_user()
    with connection() as conn:
        if request.method == "DELETE":
            conn.execute("delete from public.saved_schools where user_id = %s and school_id = %s", (profile["id"], school_id))
        else:
            body = json_body()
            conn.execute(
                """
                insert into public.saved_schools(user_id, school_id, notes)
                values (%s, %s, %s)
                on conflict (user_id, school_id) do update set notes = excluded.notes, saved_at = now()
                """,
                (profile["id"], school_id, str(body.get("notes", ""))[:2000]),
            )
    return jsonify(ok=True)


def assignment_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "title": row["title"],
        "type": row["assignment_type"],
        "section": row["section"],
        "difficulty": row["difficulty"],
        "topic": row["topic"],
        "questionCount": row["question_count"],
        "dueDate": format_datetime(row.get("due_at")),
        "status": row["status"],
        "published": row["published"],
        "instructions": row["instructions"],
        "route": row["route"],
        "code": row["code"],
        "classId": str(row["class_id"]) if row.get("class_id") else None,
        "className": row.get("class_name"),
        "completedCount": row.get("completed_count", 0),
        "assignedCount": row.get("assigned_count", 0),
        "submitted": bool(row.get("submitted")),
        "submittedAt": format_datetime(row.get("submitted_at")),
        "createdAt": format_datetime(row.get("created_at")),
    }


@app.route("/api/assignments", methods=["GET", "POST"])
@require_auth
def api_assignments():
    _, profile = load_current_user()
    role = profile["role"]
    if request.method == "GET":
        with connection() as conn:
            if role in ("educator", "admin"):
                rows = conn.execute(
                    """
                    select a.*, c.name as class_name,
                           count(distinct cm.student_id)::int as assigned_count,
                           count(distinct s.student_id)::int as completed_count
                    from public.assignments a
                    left join public.classes c on c.id = a.class_id
                    left join public.class_memberships cm on cm.class_id = a.class_id and cm.status = 'active'
                    left join public.assignment_submissions s on s.assignment_id = a.id
                    where a.educator_id = %s
                    group by a.id, c.name order by a.created_at desc
                    """,
                    (profile["id"],),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    select a.*, c.name as class_name,
                           case when s.id is null then false else true end as submitted,
                           s.submitted_at
                    from public.assignments a
                    left join public.classes c on c.id = a.class_id
                    left join public.assignment_submissions s on s.assignment_id = a.id and s.student_id = %s
                    where a.published = true
                      and (a.class_id is null or exists (
                        select 1 from public.class_memberships cm
                        where cm.class_id = a.class_id and cm.student_id = %s and cm.status = 'active'
                      ))
                    order by a.due_at nulls last, a.created_at desc
                    """,
                    (profile["id"], profile["id"]),
                ).fetchall()
        return jsonify(assignments=[assignment_payload(dict(row)) for row in rows], role=role)

    if role not in ("educator", "admin"):
        return jsonify(error="Only educators can create assignments."), 403
    body = json_body()
    title = str(body.get("title", "")).strip()
    if not title:
        raise ValueError("Assignment title is required")
    status = str(body.get("status", "active"))
    if status not in {"draft", "active", "closed"}:
        raise ValueError("Invalid assignment status")
    class_id = body.get("classId") or None
    code = str(body.get("code") or unique_code("GB-ASG")).upper()
    with connection() as conn:
        if class_id:
            owned = conn.execute("select 1 from public.classes where id = %s and educator_id = %s", (class_id, profile["id"])).fetchone()
            if not owned and role != "admin":
                return jsonify(error="You do not manage that class."), 403
        row = conn.execute(
            """
            insert into public.assignments
              (educator_id, class_id, title, assignment_type, section, difficulty, topic,
               question_count, due_at, status, published, instructions, route, code, metadata)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            returning *
            """,
            (
                profile["id"], class_id, title, str(body.get("type") or "Question bank set"),
                str(body.get("section") or "Both"), str(body.get("difficulty") or "Mixed"),
                str(body.get("topic") or "All domains"), int(body.get("questionCount") or 1),
                body.get("dueDate") or None, status, bool(body.get("published", status != "draft")),
                str(body.get("instructions") or ""), str(body.get("route") or "question-bank.html"),
                code, json.dumps(body.get("metadata") or {}),
            ),
        ).fetchone()
    return jsonify(assignment=assignment_payload(dict(row))), 201


@app.route("/api/assignments/<assignment_id>", methods=["PATCH", "DELETE"])
@require_roles("educator", "admin")
def api_assignment_detail(assignment_id: str):
    _, profile = load_current_user()
    with connection() as conn:
        existing = conn.execute("select * from public.assignments where id = %s", (assignment_id,)).fetchone()
        if not existing:
            return jsonify(error="Assignment not found"), 404
        if existing["educator_id"] != profile["id"] and profile["role"] != "admin":
            return jsonify(error="You do not manage this assignment."), 403
        if request.method == "DELETE":
            conn.execute("delete from public.assignments where id = %s", (assignment_id,))
            return jsonify(ok=True)
        body = json_body()
        if "classId" in body and not owns_class(conn, profile, body.get("classId")):
            return jsonify(error="You do not manage that class."), 403
        allowed = {
            "title": "title", "type": "assignment_type", "section": "section", "difficulty": "difficulty",
            "topic": "topic", "questionCount": "question_count", "dueDate": "due_at", "status": "status",
            "published": "published", "instructions": "instructions", "route": "route", "classId": "class_id",
        }
        updates = {target: body[source] for source, target in allowed.items() if source in body}
        if not updates:
            return jsonify(assignment=assignment_payload(dict(existing)))
        columns = list(updates)
        values = [updates[column] for column in columns]
        row = conn.execute(
            f"update public.assignments set {', '.join(f'{column} = %s' for column in columns)} where id = %s returning *",
            (*values, assignment_id),
        ).fetchone()
    return jsonify(assignment=assignment_payload(dict(row)))


@app.post("/api/assignments/<assignment_id>/submit")
@require_roles("student")
def api_submit_assignment(assignment_id: str):
    _, profile = load_current_user()
    body = json_body()
    result_id = body.get("resultId") or None
    with connection() as conn:
        assignment = conn.execute(
            """
            select a.* from public.assignments a
            where a.id = %s and a.published = true and a.status = 'active'
              and (a.class_id is null or exists (
                select 1 from public.class_memberships cm
                where cm.class_id = a.class_id and cm.student_id = %s and cm.status = 'active'
              ))
            """,
            (assignment_id, profile["id"]),
        ).fetchone()
        if assignment is None:
            return jsonify(error="Assignment not available"), 404
        if result_id and not conn.execute(
            "select 1 from public.assessment_results where id = %s and user_id = %s",
            (result_id, profile["id"]),
        ).fetchone():
            return jsonify(error="The selected assessment result does not belong to this account."), 403
        row = conn.execute(
            """
            insert into public.assignment_submissions(assignment_id, student_id, result_id)
            values (%s, %s, %s)
            on conflict (assignment_id, student_id) do nothing
            returning id, submitted_at
            """,
            (assignment_id, profile["id"], result_id),
        ).fetchone()
        if row is None:
            return jsonify(error="This assignment has already been submitted."), 409
    return jsonify(ok=True, submissionId=str(row["id"]), submittedAt=format_datetime(row["submitted_at"])), 201


def announcement_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "title": row["title"],
        "message": row["body"],
        "audience": row["audience"],
        "status": row["status"],
        "pinned": row["pinned"],
        "publishAt": format_datetime(row.get("publish_at")),
        "classId": str(row["class_id"]) if row.get("class_id") else None,
        "className": row.get("class_name"),
        "createdAt": format_datetime(row.get("created_at")),
        "updatedAt": format_datetime(row.get("updated_at")),
    }


@app.route("/api/announcements", methods=["GET", "POST"])
@require_auth
def api_announcements():
    _, profile = load_current_user()
    if request.method == "GET":
        with connection() as conn:
            if profile["role"] in ("educator", "admin"):
                rows = conn.execute(
                    """
                    select a.*, c.name as class_name from public.announcements a
                    left join public.classes c on c.id = a.class_id
                    where a.educator_id = %s order by a.pinned desc, coalesce(a.publish_at, a.created_at) desc
                    """,
                    (profile["id"],),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    select a.*, c.name as class_name from public.announcements a
                    left join public.classes c on c.id = a.class_id
                    where a.status = 'published' and coalesce(a.publish_at, a.created_at) <= now()
                      and a.audience in ('all', 'students')
                      and (a.class_id is null or exists (
                        select 1 from public.class_memberships cm
                        where cm.class_id = a.class_id and cm.student_id = %s and cm.status = 'active'
                      ))
                    order by a.pinned desc, coalesce(a.publish_at, a.created_at) desc
                    """,
                    (profile["id"],),
                ).fetchall()
        return jsonify(announcements=[announcement_payload(dict(row)) for row in rows], role=profile["role"])
    if profile["role"] not in ("educator", "admin"):
        return jsonify(error="Only educators can create announcements."), 403
    body = json_body()
    title = str(body.get("title", "")).strip()
    message = str(body.get("message", "")).strip()
    if not title or not message:
        raise ValueError("Announcement title and message are required")
    status = str(body.get("status", "published"))
    if status not in {"draft", "scheduled", "published"}:
        raise ValueError("Invalid announcement status")
    audience = str(body.get("audience") or "all")
    if audience not in {"all", "students", "educators"}:
        raise ValueError("Invalid announcement audience")
    if status == "scheduled" and not body.get("publishAt"):
        raise ValueError("Scheduled announcements require a publish date")
    with connection() as conn:
        if not owns_class(conn, profile, body.get("classId")):
            return jsonify(error="You do not manage that class."), 403
        row = conn.execute(
            """
            insert into public.announcements
              (educator_id, class_id, title, body, audience, status, pinned, publish_at)
            values (%s, %s, %s, %s, %s, %s, %s, %s) returning *
            """,
            (
                profile["id"], body.get("classId") or None, title, message,
                audience, status, bool(body.get("pinned")),
                body.get("publishAt") or (now_iso() if status == "published" else None),
            ),
        ).fetchone()
    return jsonify(announcement=announcement_payload(dict(row))), 201


@app.route("/api/announcements/<announcement_id>", methods=["PATCH", "DELETE"])
@require_roles("educator", "admin")
def api_announcement_detail(announcement_id: str):
    _, profile = load_current_user()
    with connection() as conn:
        existing = conn.execute("select * from public.announcements where id = %s", (announcement_id,)).fetchone()
        if not existing:
            return jsonify(error="Announcement not found"), 404
        if existing["educator_id"] != profile["id"] and profile["role"] != "admin":
            return jsonify(error="You do not manage this announcement."), 403
        if request.method == "DELETE":
            conn.execute("delete from public.announcements where id = %s", (announcement_id,))
            return jsonify(ok=True)
        body = json_body()
        if "classId" in body and not owns_class(conn, profile, body.get("classId")):
            return jsonify(error="You do not manage that class."), 403
        if "audience" in body and body["audience"] not in {"all", "students", "educators"}:
            raise ValueError("Invalid announcement audience")
        if "status" in body and body["status"] not in {"draft", "scheduled", "published"}:
            raise ValueError("Invalid announcement status")
        mapping = {
            "title": "title", "message": "body", "audience": "audience", "status": "status",
            "pinned": "pinned", "publishAt": "publish_at", "classId": "class_id",
        }
        updates = {target: body[source] for source, target in mapping.items() if source in body}
        if not updates:
            return jsonify(announcement=announcement_payload(dict(existing)))
        row = conn.execute(
            f"update public.announcements set {', '.join(f'{col} = %s' for col in updates)} where id = %s returning *",
            (*updates.values(), announcement_id),
        ).fetchone()
    return jsonify(announcement=announcement_payload(dict(row)))


@app.route("/api/classes", methods=["GET", "POST"])
@require_auth
def api_classes():
    _, profile = load_current_user()
    if request.method == "GET":
        with connection() as conn:
            if profile["role"] in ("educator", "admin"):
                rows = conn.execute(
                    """
                    select c.*, count(cm.student_id)::int as student_count
                    from public.classes c left join public.class_memberships cm on cm.class_id = c.id and cm.status = 'active'
                    where c.educator_id = %s group by c.id order by c.name
                    """,
                    (profile["id"],),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    select c.*, 0::int as student_count from public.classes c
                    join public.class_memberships cm on cm.class_id = c.id
                    where cm.student_id = %s and cm.status = 'active' order by c.name
                    """,
                    (profile["id"],),
                ).fetchall()
        return jsonify(classes=[{**dict(row), "id": str(row["id"]), "educator_id": str(row["educator_id"])} for row in rows])
    if profile["role"] not in ("educator", "admin"):
        return jsonify(error="Only educators can create classes."), 403
    body = json_body()
    name = str(body.get("name", "")).strip()
    if not name:
        raise ValueError("Class name is required")
    code = str(body.get("code") or unique_code("GB-CLASS")).upper()
    with connection() as conn:
        row = conn.execute(
            "insert into public.classes(educator_id, name, code, description) values (%s, %s, %s, %s) returning *",
            (profile["id"], name, code, str(body.get("description") or "")),
        ).fetchone()
    return jsonify(classroom={**dict(row), "id": str(row["id"]), "educator_id": str(row["educator_id"])}), 201


@app.post("/api/classes/join")
@require_roles("student")
def api_join_class():
    _, profile = load_current_user()
    code = str(json_body().get("code", "")).strip().upper()
    if not code:
        raise ValueError("Enter a class code")
    with connection() as conn:
        classroom = conn.execute("select * from public.classes where upper(code) = %s and is_active", (code,)).fetchone()
        if not classroom:
            return jsonify(error="Class code not found"), 404
        conn.execute(
            """
            insert into public.class_memberships(class_id, student_id, status)
            values (%s, %s, 'active') on conflict (class_id, student_id) do update set status = 'active'
            """,
            (classroom["id"], profile["id"]),
        )
    return jsonify(ok=True, classroom={"id": str(classroom["id"]), "name": classroom["name"], "code": classroom["code"]})


@app.route("/api/sessions", methods=["GET", "POST"])
@require_roles("educator", "admin")
def api_sessions():
    _, profile = load_current_user()
    if request.method == "GET":
        with connection() as conn:
            rows = conn.execute(
                """
                select s.*, c.name as class_name from public.educator_sessions s
                left join public.classes c on c.id = s.class_id
                where s.educator_id = %s order by s.starts_at
                """,
                (profile["id"],),
            ).fetchall()
        return jsonify(sessions=[session_payload(dict(row)) for row in rows])
    body = json_body()
    title = str(body.get("title", "")).strip()
    if not title or not body.get("startsAt"):
        raise ValueError("Session title and start time are required")
    with connection() as conn:
        if not owns_class(conn, profile, body.get("classId")):
            return jsonify(error="You do not manage that class."), 403
        row = conn.execute(
            """
            insert into public.educator_sessions
              (educator_id, class_id, title, focus, starts_at, duration_minutes, format, notes, status)
            values (%s, %s, %s, %s, %s, %s, %s, %s, 'scheduled') returning *
            """,
            (
                profile["id"], body.get("classId") or None, title, str(body.get("focus") or ""),
                body["startsAt"], int(body.get("duration") or 60), str(body.get("format") or "In person"),
                str(body.get("notes") or ""),
            ),
        ).fetchone()
    return jsonify(session=session_payload(dict(row))), 201


def session_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]), "title": row["title"], "focus": row["focus"],
        "startsAt": format_datetime(row["starts_at"]), "duration": row["duration_minutes"],
        "format": row["format"], "notes": row["notes"], "status": row["status"],
        "classId": str(row["class_id"]) if row.get("class_id") else None,
        "className": row.get("class_name"),
    }


@app.route("/api/sessions/<session_id>", methods=["PATCH", "DELETE"])
@require_roles("educator", "admin")
def api_session_detail(session_id: str):
    _, profile = load_current_user()
    with connection() as conn:
        row = conn.execute("select * from public.educator_sessions where id = %s", (session_id,)).fetchone()
        if not row:
            return jsonify(error="Session not found"), 404
        if row["educator_id"] != profile["id"] and profile["role"] != "admin":
            return jsonify(error="You do not manage this session."), 403
        if request.method == "DELETE":
            conn.execute("delete from public.educator_sessions where id = %s", (session_id,))
            return jsonify(ok=True)
        body = json_body()
        if "classId" in body and not owns_class(conn, profile, body.get("classId")):
            return jsonify(error="You do not manage that class."), 403
        if "status" in body and body["status"] not in {"scheduled", "completed", "cancelled"}:
            raise ValueError("Invalid session status")
        mapping = {"title": "title", "focus": "focus", "startsAt": "starts_at", "duration": "duration_minutes", "format": "format", "notes": "notes", "status": "status", "classId": "class_id"}
        updates = {target: body[source] for source, target in mapping.items() if source in body}
        updated = conn.execute(
            f"update public.educator_sessions set {', '.join(f'{col} = %s' for col in updates)} where id = %s returning *",
            (*updates.values(), session_id),
        ).fetchone() if updates else row
    return jsonify(session=session_payload(dict(updated)))


@app.get("/api/educator/overview")
@require_roles("educator", "admin")
def api_educator_overview():
    _, profile = load_current_user()
    with connection() as conn:
        classes = conn.execute("select * from public.classes where educator_id = %s order by name", (profile["id"],)).fetchall()
        students = conn.execute(
            """
            with owned_students as (
              select distinct p.id, p.full_name, p.email, p.projected_english, p.projected_math
              from public.classes c
              join public.class_memberships cm on cm.class_id = c.id and cm.status = 'active'
              join public.profiles p on p.id = cm.student_id
              where c.educator_id = %s
            ), attempt_stats as (
              select qa.user_id, count(*)::int as attempted,
                     count(*) filter (where qa.correct)::int as correct,
                     round(100.0 * count(*) filter (where qa.correct) / nullif(count(*), 0), 1) as accuracy,
                     max(qa.attempted_at) as last_active
              from public.question_attempts qa
              where qa.user_id in (select id from owned_students) and qa.selected_answer is not null
              group by qa.user_id
            ), assignment_stats as (
              select cm.student_id, count(distinct a.id)::int as assigned_count,
                     count(distinct s.assignment_id)::int as completed_assignments
              from public.classes c
              join public.class_memberships cm on cm.class_id = c.id and cm.status = 'active'
              left join public.assignments a on a.class_id = c.id and a.published = true
              left join public.assignment_submissions s on s.assignment_id = a.id and s.student_id = cm.student_id
              where c.educator_id = %s
              group by cm.student_id
            )
            select os.*, coalesce(ast.attempted, 0) as attempted, coalesce(ast.correct, 0) as correct,
                   ast.accuracy, coalesce(ans.completed_assignments, 0) as completed_assignments,
                   coalesce(ans.assigned_count, 0) as assigned_count, ast.last_active
            from owned_students os
            left join attempt_stats ast on ast.user_id = os.id
            left join assignment_stats ans on ans.student_id = os.id
            order by os.full_name
            """,
            (profile["id"], profile["id"]),
        ).fetchall()
        focus_rows = conn.execute(
            """
            select q.skill, count(*)::int as attempts,
                   round(100.0 * count(*) filter (where qa.correct) / nullif(count(*), 0), 1) as accuracy
            from public.classes c
            join public.class_memberships cm on cm.class_id = c.id and cm.status = 'active'
            join public.question_attempts qa on qa.user_id = cm.student_id
            join public.questions q on q.question_id = qa.question_id
            where c.educator_id = %s and qa.selected_answer is not null
            group by q.skill order by accuracy, attempts desc limit 8
            """,
            (profile["id"],),
        ).fetchall()
        assignment_summary = conn.execute(
            """
            select count(distinct a.id)::int as total,
                   count(distinct a.id) filter (where a.status = 'active')::int as active,
                   count(distinct (s.assignment_id, s.student_id))::int as submissions
            from public.assignments a left join public.assignment_submissions s on s.assignment_id = a.id
            where a.educator_id = %s
            """,
            (profile["id"],),
        ).fetchone()
    student_payload = []
    for row in students:
        english = row["projected_english"]
        math_score = row["projected_math"]
        student_payload.append({
            "id": str(row["id"]), "name": row["full_name"], "email": row["email"],
            "english": english, "math": math_score,
            "total": english + math_score if english and math_score else None,
            "attempted": row["attempted"], "correct": row["correct"],
            "accuracy": float(row["accuracy"]) if row["accuracy"] is not None else None,
            "completed": row["completed_assignments"], "assigned": row["assigned_count"],
            "lastActive": format_datetime(row["last_active"]),
        })
    return jsonify(
        classes=[{**dict(row), "id": str(row["id"]), "educator_id": str(row["educator_id"])} for row in classes],
        students=student_payload,
        focus=[{**dict(row), "accuracy": float(row["accuracy"])} for row in focus_rows],
        assignments=dict(assignment_summary),
    )


@app.route("/api/state/<state_key>", methods=["GET", "PUT", "DELETE"])
@require_auth
def api_user_state(state_key: str):
    _, profile = load_current_user()
    if not state_key or len(state_key) > 100 or not all(ch.isalnum() or ch in "-_." for ch in state_key):
        raise ValueError("Invalid state key")
    with connection() as conn:
        if request.method == "GET":
            row = conn.execute(
                "select payload, updated_at from public.user_state where user_id = %s and state_key = %s",
                (profile["id"], state_key),
            ).fetchone()
            return jsonify(payload=row["payload"] if row else None, updatedAt=format_datetime(row["updated_at"]) if row else None)
        if request.method == "DELETE":
            conn.execute(
                "delete from public.user_state where user_id = %s and state_key = %s",
                (profile["id"], state_key),
            )
            return jsonify(ok=True)
        body = json_body()
        payload = body.get("payload")
        if payload is not None and not isinstance(payload, (dict, list, str, int, float, bool)):
            raise ValueError("State payload is not JSON-compatible")
        row = conn.execute(
            """
            insert into public.user_state(user_id, state_key, payload)
            values (%s, %s, %s::jsonb)
            on conflict (user_id, state_key) do update set payload = excluded.payload, updated_at = now()
            returning updated_at
            """,
            (profile["id"], state_key, json.dumps(payload)),
        ).fetchone()
    return jsonify(ok=True, updatedAt=format_datetime(row["updated_at"]))


# ---------------------------------------------------------------------------
# Friend challenges: a student sets subject, difficulty, number of questions
# and a time limit; friends open the code, take the same questions against the
# clock, and the server grades every attempt and ranks them.
# ---------------------------------------------------------------------------
CHALLENGE_SUBJECTS = {"English": ["Reading and Writing"], "Math": ["Math"], "Mixed": ["Reading and Writing", "Math"]}
CHALLENGE_DIFFICULTIES = {"Easy", "Medium", "Hard", "Mixed"}
CHALLENGE_GRACE_SECONDS = 20


def challenge_payload(conn: Any, row: dict[str, Any], user_id: Any) -> dict[str, Any]:
    creator = conn.execute("select full_name from public.profiles where id = %s", (row["creator_id"],)).fetchone()
    board = conn.execute(
        """
        select ca.user_id, p.full_name, ca.correct_count, ca.total_count, ca.duration_seconds, ca.late, ca.submitted_at
        from public.challenge_attempts ca join public.profiles p on p.id = ca.user_id
        where ca.challenge_id = %s and ca.submitted_at is not null
        order by ca.late asc, ca.correct_count desc, ca.duration_seconds asc, ca.submitted_at asc
        """,
        (row["id"],),
    ).fetchall()
    mine = conn.execute(
        "select started_at, submitted_at from public.challenge_attempts where challenge_id = %s and user_id = %s",
        (row["id"], user_id),
    ).fetchone()
    now = datetime.now(timezone.utc)
    status = "new"
    remaining = row["time_limit_seconds"]
    if mine and mine["submitted_at"]:
        status = "submitted"
    elif mine:
        elapsed = (now - mine["started_at"]).total_seconds()
        remaining = max(0, int(row["time_limit_seconds"] - elapsed))
        status = "in-progress" if remaining > 0 else "time-up"
    return {
        "code": row["code"],
        "title": row["title"],
        "subject": row["subject"],
        "difficulty": row["difficulty"],
        "questionCount": row["question_count"],
        "timeLimitSeconds": row["time_limit_seconds"],
        "createdBy": (creator or {}).get("full_name") or "A GoldBook student",
        "isCreator": str(row["creator_id"]) == str(user_id),
        "createdAt": format_datetime(row["created_at"]),
        "expiresAt": format_datetime(row["expires_at"]),
        "expired": row["expires_at"] < now,
        "status": status,
        "remainingSeconds": remaining,
        "leaderboard": [
            {
                "rank": index + 1,
                "name": item["full_name"] or "GoldBook student",
                "you": str(item["user_id"]) == str(user_id),
                "correct": item["correct_count"],
                "total": item["total_count"],
                "durationSeconds": item["duration_seconds"],
                "late": item["late"],
            }
            for index, item in enumerate(board)
        ],
    }


def load_challenge(conn: Any, code: str) -> dict[str, Any] | None:
    code = str(code or "").strip().upper()
    if not code or len(code) > 20:
        return None
    row = conn.execute("select * from public.challenges where code = %s", (code,)).fetchone()
    return dict(row) if row else None


def finish_challenge(conn: Any, row: dict[str, Any], attempt: dict[str, Any], user_id: Any, answers: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Grade a challenge attempt, save it like any other activity and close the attempt.

    Shared by the website and the WhatsApp bot so both rank attempts the same way."""
    question_ids = list(row["question_ids"])
    grade = grade_rows(fetch_grade_rows(conn, question_ids), question_ids, answers)
    elapsed = int((datetime.now(timezone.utc) - attempt["started_at"]).total_seconds())
    late = elapsed > row["time_limit_seconds"] + CHALLENGE_GRACE_SECONDS
    duration = min(elapsed, row["time_limit_seconds"])
    result = conn.execute(
        """
        insert into public.assessment_results
          (user_id, assessment_type, title, correct_count, total_count, percentage, duration_seconds, metadata)
        values (%s, 'challenge', %s, %s, %s, %s, %s, %s::jsonb)
        returning id
        """,
        (user_id, f"Challenge: {row['title']}", grade["correct"], grade["total"], grade["percentage"], duration,
         json.dumps({"challengeCode": row["code"], "domainSummary": grade["domain_summary"]})),
    ).fetchone()
    with conn.cursor() as cur:
        cur.executemany(
            """
            insert into public.question_attempts (user_id, result_id, question_id, selected_answer, correct, activity_type)
            values (%s, %s, %s, %s, %s, 'challenge')
            """,
            [(user_id, result["id"], d["question_id"], d["submitted_answer"], d["correct"]) for d in grade["details"]],
        )
    conn.execute(
        """
        update public.challenge_attempts
        set submitted_at = now(), correct_count = %s, total_count = %s, duration_seconds = %s, late = %s, result_id = %s
        where id = %s
        """,
        (grade["correct"], grade["total"], duration, late, result["id"], attempt["id"]),
    )
    return grade, late


@app.route("/api/challenges", methods=["GET", "POST"])
@require_auth
def api_challenges():
    _, profile = load_current_user()
    user_id = profile["id"]
    if request.method == "GET":
        with connection() as conn:
            rows = conn.execute(
                """
                select distinct c.* from public.challenges c
                left join public.challenge_attempts ca on ca.challenge_id = c.id and ca.user_id = %s
                where c.creator_id = %s or ca.id is not null
                order by c.created_at desc limit 30
                """,
                (user_id, user_id),
            ).fetchall()
            return jsonify(challenges=[challenge_payload(conn, dict(row), user_id) for row in rows])

    body = json_body()
    subject = str(body.get("subject", "Mixed"))
    difficulty = str(body.get("difficulty", "Mixed"))
    count = safe_int(body.get("questionCount"), 10)
    minutes = safe_float(body.get("timeLimitMinutes"), 10)
    if subject not in CHALLENGE_SUBJECTS:
        raise ValueError("Subject must be English, Math or Mixed.")
    if difficulty not in CHALLENGE_DIFFICULTIES:
        raise ValueError("Difficulty must be Easy, Medium, Hard or Mixed.")
    if count is None or not 5 <= count <= 40:
        raise ValueError("Choose between 5 and 40 questions.")
    if minutes is None or not 1 <= minutes <= 120:
        raise ValueError("Choose a time limit between 1 and 120 minutes.")
    title = str(body.get("title") or "").strip()[:80] or f"{subject} challenge"

    tests = CHALLENGE_SUBJECTS[subject]
    conditions = ["test = any(%s)", "not hidden"]
    params: list[Any] = [tests]
    if difficulty != "Mixed":
        conditions.append("difficulty = %s")
        params.append(difficulty)
    where = " and ".join(conditions)
    with connection() as conn:
        rows = conn.execute(f"select question_id, test from public.questions where {where}", params).fetchall()
        pool = [dict(row) for row in rows]
        if len(pool) < count:
            raise ValueError(f"Only {len(pool)} questions match those settings. Choose fewer questions or another difficulty.")
        rng = secrets.SystemRandom()
        if subject == "Mixed":
            english = [row["question_id"] for row in pool if row["test"] == "Reading and Writing"]
            math = [row["question_id"] for row in pool if row["test"] == "Math"]
            half = count // 2
            take_math = min(len(math), count - half)
            take_english = count - take_math
            if take_english > len(english):
                raise ValueError("Not enough questions for a mixed challenge with those settings.")
            chosen = rng.sample(english, take_english) + rng.sample(math, take_math)
            rng.shuffle(chosen)
        else:
            chosen = rng.sample([row["question_id"] for row in pool], count)
        for _ in range(5):
            code = unique_code("CH")
            if not conn.execute("select 1 from public.challenges where code = %s", (code,)).fetchone():
                break
        row = conn.execute(
            """
            insert into public.challenges
              (code, creator_id, title, subject, difficulty, question_count, time_limit_seconds, question_ids)
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            returning *
            """,
            (code, user_id, title, subject, difficulty, count, int(round(minutes * 60)), chosen),
        ).fetchone()
        return jsonify(challenge=challenge_payload(conn, dict(row), user_id)), 201


@app.get("/api/challenges/<code>")
@require_auth
def api_challenge_detail(code: str):
    _, profile = load_current_user()
    with connection() as conn:
        row = load_challenge(conn, code)
        if row is None:
            return jsonify(error="No challenge has that code. Check it with the friend who sent it."), 404
        return jsonify(challenge=challenge_payload(conn, row, profile["id"]))


@app.post("/api/challenges/<code>/start")
@require_auth
def api_challenge_start(code: str):
    _, profile = load_current_user()
    user_id = profile["id"]
    with connection() as conn:
        row = load_challenge(conn, code)
        if row is None:
            return jsonify(error="No challenge has that code."), 404
        attempt = conn.execute(
            "select * from public.challenge_attempts where challenge_id = %s and user_id = %s",
            (row["id"], user_id),
        ).fetchone()
        if attempt and attempt["submitted_at"]:
            return jsonify(error="You have already taken this challenge. Check the leaderboard."), 409
        if attempt is None:
            if row["expires_at"] < datetime.now(timezone.utc):
                return jsonify(error="This challenge has expired. Ask your friend to set a new one."), 410
            attempt = conn.execute(
                "insert into public.challenge_attempts (challenge_id, user_id) values (%s, %s) returning *",
                (row["id"], user_id),
            ).fetchone()
        elapsed = (datetime.now(timezone.utc) - attempt["started_at"]).total_seconds()
        remaining = max(0, int(row["time_limit_seconds"] - elapsed))
        rows = conn.execute(
            f"select {QUESTION_PUBLIC_COLUMNS} from public.questions where question_id = any(%s)",
            (row["question_ids"],),
        ).fetchall()
        by_id = {r["question_id"]: public_question(dict(r)) for r in rows}
        questions = [by_id[qid] for qid in row["question_ids"] if qid in by_id]
        return jsonify(challenge=challenge_payload(conn, row, user_id), questions=questions, remainingSeconds=remaining)


@app.post("/api/challenges/<code>/submit")
@require_auth
def api_challenge_submit(code: str):
    _, profile = load_current_user()
    user_id = profile["id"]
    answers = json_body().get("answers")
    if not isinstance(answers, dict):
        raise ValueError("answers must be an object keyed by question_id")
    with connection() as conn:
        row = load_challenge(conn, code)
        if row is None:
            return jsonify(error="No challenge has that code."), 404
        attempt = conn.execute(
            "select * from public.challenge_attempts where challenge_id = %s and user_id = %s for update",
            (row["id"], user_id),
        ).fetchone()
        if attempt is None:
            return jsonify(error="Start the challenge before submitting."), 400
        if attempt["submitted_at"]:
            return jsonify(error="You have already submitted this challenge."), 409
        grade, late = finish_challenge(conn, row, attempt, user_id, answers)
        return jsonify(grade=grade, late=late, challenge=challenge_payload(conn, row, user_id))


# ---------------------------------------------------------------------------
# WhatsApp practice bot (see greenbook/whatsapp.py)
# ---------------------------------------------------------------------------
WHATSAPP_DISPLAY_NUMBER = re.sub(r"[^0-9]", "", os.environ.get("WHATSAPP_DISPLAY_NUMBER", ""))


@app.get("/api/whatsapp/webhook")
def api_whatsapp_verify():
    if (
        request.args.get("hub.mode") == "subscribe"
        and whatsapp.VERIFY_TOKEN
        and secrets.compare_digest(request.args.get("hub.verify_token", ""), whatsapp.VERIFY_TOKEN)
    ):
        return request.args.get("hub.challenge", ""), 200, {"Content-Type": "text/plain"}
    return "Verification failed", 403


@app.post("/api/whatsapp/webhook")
def api_whatsapp_webhook():
    raw = request.get_data()
    if not whatsapp.valid_signature(raw, request.headers.get("X-Hub-Signature-256")):
        return jsonify(error="Bad signature"), 403
    if not whatsapp.configured():
        return jsonify(ok=False, error="WhatsApp is not configured"), 200
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        return jsonify(ok=False), 200
    for message in whatsapp.incoming_messages(payload):
        if not message["id"] or not message["phone"]:
            continue
        try:
            with connection() as conn:
                fresh = conn.execute(
                    "insert into public.whatsapp_seen_messages (message_id) values (%s) on conflict do nothing returning message_id",
                    (message["id"],),
                ).fetchone()
                if not fresh:
                    continue
                reply = whatsapp.Bot(conn, finish_challenge).handle(message["phone"], message["name"], message["text"])
            whatsapp.send_text(message["phone"], reply)
        except Exception:  # one bad message must not stop the rest, or make Meta retry forever
            app.logger.exception("WhatsApp message failed")
    # Always 200: Meta retries anything else, which would repeat replies.
    return jsonify(ok=True), 200


@app.get("/api/cron/daily-question")
def api_cron_daily_question():
    """Called by Vercel Cron twice a day (see vercel.json). Vercel sends the CRON_SECRET as a bearer token."""
    secret = os.environ.get("CRON_SECRET", "")
    supplied = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not secret or not secrets.compare_digest(supplied, secret):
        return jsonify(error="Not allowed"), 401
    if not whatsapp.configured():
        return jsonify(ok=False, error="WhatsApp is not configured"), 200
    slot = request.args.get("slot", "morning")
    with connection() as conn:
        counts = whatsapp.run_daily(conn, slot, finish_challenge)
    app.logger.info("Daily WhatsApp %s: %s", slot, counts)
    return jsonify(ok=True, slot=slot, **counts)


@app.route("/api/whatsapp/link", methods=["GET", "POST", "DELETE"])
@require_auth
def api_whatsapp_link():
    _, profile = load_current_user()
    with connection() as conn:
        if request.method == "POST":
            code = whatsapp.new_link_code(conn, profile["id"])
            text = f"LINK {code}"
            wa = f"https://wa.me/{WHATSAPP_DISPLAY_NUMBER}?text={text.replace(' ', '%20')}" if WHATSAPP_DISPLAY_NUMBER else None
            return jsonify(code=code, expiresInMinutes=15, message=text, whatsappLink=wa,
                           number=f"+{WHATSAPP_DISPLAY_NUMBER}" if WHATSAPP_DISPLAY_NUMBER else None)
        if request.method == "DELETE":
            conn.execute("update public.whatsapp_users set user_id = null, linked_at = null where user_id = %s", (profile["id"],))
            return jsonify(ok=True)
        row = conn.execute(
            "select phone, linked_at, answered_count, correct_count from public.whatsapp_users where user_id = %s",
            (profile["id"],),
        ).fetchone()
    return jsonify(
        available=whatsapp.configured() and bool(WHATSAPP_DISPLAY_NUMBER),
        number=f"+{WHATSAPP_DISPLAY_NUMBER}" if WHATSAPP_DISPLAY_NUMBER else None,
        startLink=f"https://wa.me/{WHATSAPP_DISPLAY_NUMBER}?text=MENU" if WHATSAPP_DISPLAY_NUMBER else None,
        linked=bool(row),
        phone=("•••• " + row["phone"][-4:]) if row else None,
        linkedAt=format_datetime(row["linked_at"]) if row else None,
        answered=row["answered_count"] if row else 0,
        correct=row["correct_count"] if row else 0,
    )


# Local Flask development serves public files. Vercel serves public/ through its CDN.
@app.get("/<path:filename>")
def public_file(filename: str):
    target = (PUBLIC_DIR / filename).resolve()
    if PUBLIC_DIR not in target.parents or not target.is_file():
        return jsonify(error="File not found"), 404
    return send_from_directory(PUBLIC_DIR, filename)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")