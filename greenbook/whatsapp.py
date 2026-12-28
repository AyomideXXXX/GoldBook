"""GoldBook WhatsApp practice bot.

Students text the GoldBook number to practise SAT questions or take a friend's
challenge without a laptop. Every incoming message gets exactly one reply: the
verdict, a short explanation and the next question travel together, which keeps
data use low for students and keeps message charges low for GoldBook.

The conversation state for each phone lives in public.whatsapp_users.state, so the
bot works on serverless hosting where nothing stays in memory between requests.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "").strip()
ACCESS_TOKEN = os.environ.get("WHATSAPP_TOKEN", "").strip()
PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
APP_SECRET = os.environ.get("WHATSAPP_APP_SECRET", "").strip()
GRAPH_VERSION = os.environ.get("WHATSAPP_GRAPH_VERSION", "v23.0").strip()
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")
# Approved template used to start a conversation when a student's 24-hour window is closed.
DAILY_TEMPLATE = os.environ.get("WHATSAPP_DAILY_TEMPLATE", "").strip()
DAILY_TEMPLATE_LANG = os.environ.get("WHATSAPP_DAILY_TEMPLATE_LANG", "en").strip()
DAILY_LIMIT_PER_RUN = int(os.environ.get("WHATSAPP_DAILY_LIMIT", "300") or 300)

MAX_MESSAGE = 3900          # WhatsApp allows 4096 characters; keep a margin
MAX_RATIONALE = 700
SUBJECTS = {"english": "Reading and Writing", "reading": "Reading and Writing", "math": "Math", "maths": "Math"}
LEVELS = {"easy": "Easy", "medium": "Medium", "hard": "Hard"}
CHALLENGE_CODE = re.compile(r"\bCH-[A-Z0-9]{7}\b")


def configured() -> bool:
    return bool(VERIFY_TOKEN and ACCESS_TOKEN and PHONE_NUMBER_ID)


def valid_signature(raw_body: bytes, header: str | None) -> bool:
    """Check Meta's X-Hub-Signature-256 header. Skipped only if no app secret is set."""
    if not APP_SECRET:
        return True
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(APP_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])


def send_text(phone: str, body: str) -> None:
    _send({
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "text",
        "text": {"body": body[:4096], "preview_url": False},
    })


def send_template(phone: str, name: str, language: str = "en") -> None:
    _send({
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "template",
        "template": {"name": name, "language": {"code": language}},
    })


def _send(message: dict[str, Any]) -> None:
    payload = json.dumps(message).encode()
    req = Request(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages",
        data=payload,
        headers={"Authorization": f"Bearer {ACCESS_TOKEN}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=10) as response:
            response.read()
    except HTTPError as error:
        raise RuntimeError(f"WhatsApp send failed: HTTP {error.code} {error.read()[:300]!r}") from error
    except URLError as error:
        raise RuntimeError("WhatsApp send failed: network error") from error


def incoming_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Pull (id, phone, name, text) out of Meta's webhook payload."""
    found = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name", "") for c in value.get("contacts") or []}
            for message in value.get("messages") or []:
                kind = message.get("type")
                if kind == "text":
                    text = (message.get("text") or {}).get("body", "")
                elif kind == "button":
                    text = (message.get("button") or {}).get("text", "")
                elif kind == "interactive":
                    inter = message.get("interactive") or {}
                    text = (inter.get("button_reply") or inter.get("list_reply") or {}).get("title", "")
                else:
                    text = ""
                found.append({
                    "id": message.get("id", ""),
                    "phone": message.get("from", ""),
                    "name": names.get(message.get("from"), ""),
                    "text": text,
                    "kind": kind or "",
                })
    return found


# ---------------------------------------------------------------------------
# Text formatting
# ---------------------------------------------------------------------------
MENU = (
    "*GoldBook on WhatsApp*\n"
    "Practise SAT questions with no laptop and very little data.\n\n"
    "*PRACTICE* – mixed questions\n"
    "*PRACTICE MATH HARD* – pick subject (english, math) and level (easy, medium, hard)\n"
    "*REVIEW* – questions you got wrong before (linked accounts)\n"
    "*CH-XXXXXXX* – send a friend's challenge code to take it\n"
    "*SCORE* – your totals\n"
    "*DAILY ON* – get an English question every morning and evening (*DAILY MATH* or *DAILY MIXED* to change, *DAILY OFF* to stop)\n"
    "*LINK 123456* – connect your GoldBook account (get the code on your Profile page)\n"
    "*STOP* – end what you're doing\n\n"
    "Answer each question with A, B, C or D."
)


def section_label(test: str) -> str:
    return "English" if test == "Reading and Writing" else "Math"


def clip(text: str, limit: int) -> str:
    text = re.sub(r"\s+\n", "\n", str(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def table_text(fig: dict[str, Any]) -> str:
    """A small table as text lines, e.g. 'Canada – 1995: 0.73 · 2020: 0.59'."""
    cols = fig.get("columns") or []
    lines = [f"*{fig.get('title', 'Table')}*"]
    for row in fig.get("rows") or []:
        rest = " · ".join(f"{c}: {v}" for c, v in zip(cols[1:], row[1:]))
        lines.append(f"• {row[0]} – {rest}" if rest else f"• {row[0]}")
    if fig.get("note"):
        lines.append(fig["note"])
    return "\n".join(lines)


def format_question(q: dict[str, Any], header: str, room: int = MAX_MESSAGE) -> str:
    choices = "\n".join(f"*{letter})* {clip(q[f'choice_{letter.lower()}'], 400)}" for letter in "ABCD")
    meta = f"{section_label(q['test'])} · {q['domain']} · {q['difficulty']}"
    tail = f"*{clip(q['prompt'], 600)}*\n\n{choices}\n\nReply A, B, C or D · SKIP · STOP"
    fig = q.get("figure") or {}
    table = clip(table_text(fig), 1500) if fig.get("type") == "table" else ""
    passage = clip(q.get("passage") or "", max(0, room - len(header) - len(meta) - len(tail) - len(table) - 20))
    parts = [f"*{header}* · {meta}"]
    if table:
        parts.append(table)
    elif fig:
        parts.append("_This question has a graph or diagram. Open it on the GoldBook website to see it, or reply SKIP._")
    if passage:
        parts.append(passage)
    parts.append(tail)
    return "\n\n".join(parts)


def feedback(q: dict[str, Any], chosen: str) -> str:
    if chosen == q["correct_answer"]:
        verdict = "Correct."
    else:
        verdict = f"Not quite. You chose {chosen}; the answer is *{q['correct_answer']}*."
    why = clip(q.get("rationale") or "", MAX_RATIONALE)
    return f"{verdict}\n{why}" if why else verdict


def mmss(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


# ---------------------------------------------------------------------------
# Conversation handling
# ---------------------------------------------------------------------------
class Bot:
    """One instance per incoming message. `finish_challenge` is injected from app.py."""

    def __init__(self, conn: Any, finish_challenge: Callable[..., tuple[dict[str, Any], bool]]):
        self.conn = conn
        self.finish_challenge = finish_challenge

    # ----- storage helpers -----
    def load_user(self, phone: str, name: str) -> dict[str, Any]:
        row = self.conn.execute(
            """
            insert into public.whatsapp_users (phone, display_name, last_inbound_at) values (%s, %s, now())
            on conflict (phone) do update set display_name = coalesce(nullif(excluded.display_name, ''), whatsapp_users.display_name),
              last_inbound_at = now()
            returning *
            """,
            (phone, name or None),
        ).fetchone()
        return dict(row)

    def save_state(self, phone: str, state: dict[str, Any]) -> None:
        self.conn.execute(
            "update public.whatsapp_users set state = %s::jsonb, updated_at = now() where phone = %s",
            (json.dumps(state), phone),
        )

    def question(self, question_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("select * from public.questions where question_id = %s", (question_id,)).fetchone()
        return dict(row) if row else None

    def pick_question(self, state: dict[str, Any], user_id: Any) -> dict[str, Any] | None:
        # Graphs and shapes can't be shown in a text message, so the bot skips those questions.
        conditions = ["not hidden", "(figure is null or figure->>'type' = 'table')"]
        params: list[Any] = []
        if state.get("test"):
            conditions.append("test = %s")
            params.append(state["test"])
        if state.get("difficulty"):
            conditions.append("difficulty = %s")
            params.append(state["difficulty"])
        seen = state.get("seen", [])[-60:]
        if seen:
            conditions.append("not (question_id = any(%s))")
            params.append(seen)
        if state.get("mode") == "review" and user_id:
            conditions.append(
                """question_id in (
                     select question_id from (
                       select distinct on (question_id) question_id, correct
                       from public.question_attempts
                       where user_id = %s and selected_answer is not null
                       order by question_id, attempted_at desc
                     ) latest where not correct)"""
            )
            params.append(user_id)
        where = ("where " + " and ".join(conditions)) if conditions else ""
        row = self.conn.execute(f"select * from public.questions {where} order by random() limit 1", params).fetchone()
        return dict(row) if row else None

    def record_attempt(self, user: dict[str, Any], q: dict[str, Any], chosen: str) -> bool:
        correct = chosen == q["correct_answer"]
        self.conn.execute(
            "update public.whatsapp_users set answered_count = answered_count + 1, correct_count = correct_count + %s where phone = %s",
            (int(correct), user["phone"]),
        )
        if user.get("user_id"):
            self.conn.execute(
                """
                insert into public.question_attempts (user_id, question_id, selected_answer, correct, activity_type)
                values (%s, %s, %s, %s, 'whatsapp')
                """,
                (user["user_id"], q["question_id"], chosen, correct),
            )
        return correct

    # ----- entry point -----
    def handle(self, phone: str, name: str, text: str) -> str:
        user = self.load_user(phone, name)
        state = dict(user.get("state") or {})
        message = (text or "").strip()
        upper = message.upper()
        words = upper.split()
        first = words[0] if words else ""

        if not message:
            return "I can only read text messages. Send *MENU* to see what I can do."

        if state.get("mode") == "challenge":
            return self.challenge_turn(user, state, upper)

        if first == "DAILY" or upper in {"STOP DAILY", "DAILY STOP"}:
            return self.daily_setting(user, words)
        if state.get("pending_daily") and first in {"GO", "YES", "OK", "READY", "START", "Y"}:
            return self.serve_daily(user, state.get("slot") or "morning")
        if state.get("mode") == "daily":
            letter = upper.strip(" .)").replace("OPTION ", "")
            if letter in {"A", "B", "C", "D"}:
                return self.daily_answer(user, state, letter)
            if first == "SKIP":
                return self.daily_answer(user, state, None)

        if first in {"HI", "HELLO", "HEY", "MENU", "HELP", "START"}:
            self.save_state(phone, {})
            greeting = f"Hi {user['display_name']}! " if user.get("display_name") else "Hi! "
            return greeting + MENU
        if first == "LINK":
            return self.link(user, words[1] if len(words) > 1 else "")
        if first == "UNLINK":
            self.conn.execute("update public.whatsapp_users set user_id = null, linked_at = null where phone = %s", (phone,))
            return "This number is no longer linked to a GoldBook account. Practice still works."
        if first == "SCORE":
            return self.score(user)
        if first == "STOP":
            return self.stop(user, state)
        code = CHALLENGE_CODE.search(upper)
        if code or first == "CHALLENGE":
            return self.start_challenge(user, code.group(0) if code else "")
        if first in {"PRACTICE", "P", "REVIEW", "QUIZ", "GO"}:
            return self.start_practice(user, words)
        if state.get("mode") in {"practice", "review"}:
            if first == "SKIP":
                return self.practice_answer(user, state, None)
            letter = upper.strip(" .)").replace("OPTION ", "")
            if letter in {"A", "B", "C", "D"}:
                return self.practice_answer(user, state, letter)
            return "Reply with A, B, C or D, or send *SKIP* or *STOP*."
        return "Send *PRACTICE* to start, or *MENU* for everything I can do."

    # ----- daily questions -----
    def daily_setting(self, user: dict[str, Any], words: list[str]) -> str:
        option = words[1] if len(words) > 1 else "ON"
        if words[0] == "STOP" or option in {"OFF", "STOP", "NO"}:
            self.conn.execute("update public.whatsapp_users set daily_opt_in = false where phone = %s", (user["phone"],))
            return "Daily questions are off. Send *DAILY ON* any time to start them again."
        subject = {"ENGLISH": "Reading and Writing", "READING": "Reading and Writing", "MATH": "Math", "MATHS": "Math", "MIXED": "Mixed"}.get(option)
        if option not in {"ON", "START", "YES"} and subject is None:
            return "Send *DAILY ON*, *DAILY MATH*, *DAILY ENGLISH*, *DAILY MIXED* or *DAILY OFF*."
        if subject:
            self.conn.execute("update public.whatsapp_users set daily_opt_in = true, daily_subject = %s where phone = %s", (subject, user["phone"]))
        else:
            self.conn.execute("update public.whatsapp_users set daily_opt_in = true where phone = %s", (user["phone"],))
            subject = user.get("daily_subject") or "Reading and Writing"
        label = {"Reading and Writing": "English", "Math": "Math", "Mixed": "mixed"}[subject]
        return (f"Daily questions are on: one {label} question every morning and one every evening. "
                "Reply to each with A, B, C or D. Send *DAILY OFF* to stop.")

    def serve_daily(self, user: dict[str, Any], slot: str) -> str:
        subject = user.get("daily_subject") or "Reading and Writing"
        state = {"mode": "daily", "slot": slot, "seen": []}
        if subject != "Mixed":
            state["test"] = subject
        q = self.pick_question(state, user.get("user_id"))
        if q is None:
            self.save_state(user["phone"], {})
            return "No question is available right now. Send *PRACTICE* to try others."
        state["current"] = q["question_id"]
        self.save_state(user["phone"], state)
        number = "1 of 2" if slot == "morning" else "2 of 2"
        return format_question(q, f"Question of the day ({number})")

    def daily_answer(self, user: dict[str, Any], state: dict[str, Any], chosen: str | None) -> str:
        q = self.question(state.get("current", ""))
        self.save_state(user["phone"], {})
        if q is None:
            return "Send *PRACTICE* for more questions."
        if chosen:
            self.record_attempt(user, q, chosen)
            top = feedback(q, chosen)
        else:
            top = f"Skipped. The answer was *{q['correct_answer']}*."
        later = "Your next question comes this evening." if state.get("slot") == "morning" else "That's today's two. See you tomorrow morning."
        return f"{top}\n\n{later} Send *PRACTICE* if you want more now."

    # ----- linking -----
    def link(self, user: dict[str, Any], code: str) -> str:
        if not code.isdigit() or len(code) != 6:
            return "Send *LINK* and the 6-digit code from your GoldBook Profile page, for example LINK 482913."
        row = self.conn.execute(
            "delete from public.whatsapp_link_codes where code = %s and expires_at > now() returning user_id",
            (code,),
        ).fetchone()
        if not row:
            return "That code is wrong or has expired. Make a new one on your GoldBook Profile page (codes last 15 minutes)."
        self.conn.execute("update public.whatsapp_users set user_id = null where user_id = %s and phone <> %s", (row["user_id"], user["phone"]))
        self.conn.execute(
            "update public.whatsapp_users set user_id = %s, linked_at = now() where phone = %s",
            (row["user_id"], user["phone"]),
        )
        profile = self.conn.execute("select full_name from public.profiles where id = %s", (row["user_id"],)).fetchone()
        who = (profile or {}).get("full_name") or "your account"
        return f"Linked to {who}. Your answers now count in your Revisitor, and you can take challenges here. Send *PRACTICE* to start."

    # ----- practice -----
    def start_practice(self, user: dict[str, Any], words: list[str]) -> str:
        review = words[0] == "REVIEW"
        if words[0] == "GO":
            words = ["PRACTICE"]
        if review and not user.get("user_id"):
            return "Review uses the questions you've missed on GoldBook, so link your account first: send *LINK* and the code from your Profile page."
        state: dict[str, Any] = {"mode": "review" if review else "practice", "n": 0, "right": 0, "q": 1, "seen": []}
        for word in words[1:]:
            low = word.lower()
            if low in SUBJECTS:
                state["test"] = SUBJECTS[low]
            elif low in LEVELS:
                state["difficulty"] = LEVELS[low]
        q = self.pick_question(state, user.get("user_id"))
        if q is None:
            return "You have no missed questions to review. Nice work! Send *PRACTICE* for new ones." if review else "No questions match that. Try *PRACTICE MATH* or *PRACTICE ENGLISH EASY*."
        state["current"] = q["question_id"]
        state["seen"].append(q["question_id"])
        self.save_state(user["phone"], state)
        label = "Review" if review else "Practice"
        return format_question(q, f"{label} Q1")

    def practice_answer(self, user: dict[str, Any], state: dict[str, Any], chosen: str | None) -> str:
        q = self.question(state.get("current", ""))
        if q is None:
            self.save_state(user["phone"], {})
            return "Something went wrong with that question. Send *PRACTICE* to start again."
        if chosen:
            correct = self.record_attempt(user, q, chosen)
            state["n"] = state.get("n", 0) + 1
            state["right"] = state.get("right", 0) + int(correct)
            top = feedback(q, chosen)
        else:
            top = f"Skipped. The answer was *{q['correct_answer']}*."
        nxt = self.pick_question(state, user.get("user_id"))
        if nxt is None:
            self.save_state(user["phone"], {})
            return f"{top}\n\nThat's every question in this set. You got {state.get('right', 0)} of {state.get('n', 0)}. Send *PRACTICE* to go again."
        state["current"] = nxt["question_id"]
        state["q"] = state.get("q", 1) + 1
        state["seen"] = (state.get("seen", []) + [nxt["question_id"]])[-60:]
        self.save_state(user["phone"], state)
        tally = f"Score so far: {state.get('right', 0)}/{state.get('n', 0)}"
        label = "Review" if state.get("mode") == "review" else "Practice"
        head = f"{top}\n\n{tally}\n\n"
        return head + format_question(nxt, f"{label} Q{state['q']}", MAX_MESSAGE - len(head))

    def stop(self, user: dict[str, Any], state: dict[str, Any]) -> str:
        self.save_state(user["phone"], {})
        if state.get("mode") in {"practice", "review"} and state.get("n"):
            return f"Stopped. This session: {state.get('right', 0)} of {state['n']} correct. Send *PRACTICE* any time."
        return "Stopped. Send *PRACTICE* any time, or *MENU* for options."

    def score(self, user: dict[str, Any]) -> str:
        answered, right = user.get("answered_count", 0), user.get("correct_count", 0)
        pct = f" ({round(100 * right / answered)}%)" if answered else ""
        linked = "Linked to your GoldBook account." if user.get("user_id") else "Not linked yet: send *LINK* and the code from your Profile page to save progress to your account."
        return f"On WhatsApp you've answered {answered} questions and got {right} right{pct}.\n{linked}"

    # ----- challenges -----
    def start_challenge(self, user: dict[str, Any], code: str) -> str:
        if not code:
            return "Send the challenge code your friend gave you, for example CH-7KX2M9Q."
        if not user.get("user_id"):
            return "Challenges need your name on the leaderboard, so link your GoldBook account first: send *LINK* and the code from your Profile page."
        row = self.conn.execute("select * from public.challenges where code = %s", (code,)).fetchone()
        if not row:
            return f"No challenge has the code {code}. Check it with the friend who sent it."
        row = dict(row)
        attempt = self.conn.execute(
            "select * from public.challenge_attempts where challenge_id = %s and user_id = %s",
            (row["id"], user["user_id"]),
        ).fetchone()
        if attempt and attempt["submitted_at"]:
            return self.leaderboard_text(row, user["user_id"], "You've already taken this challenge.")
        if attempt is None:
            if row["expires_at"] < datetime.now(timezone.utc):
                return "This challenge has expired. Ask your friend to set a new one."
            attempt = self.conn.execute(
                "insert into public.challenge_attempts (challenge_id, user_id) values (%s, %s) returning *",
                (row["id"], user["user_id"]),
            ).fetchone()
        state = {"mode": "challenge", "code": code, "i": 0, "answers": {}}
        self.save_state(user["phone"], state)
        remaining = row["time_limit_seconds"] - (datetime.now(timezone.utc) - attempt["started_at"]).total_seconds()
        intro = (f"*{row['title']}*: {row['question_count']} questions, {mmss(row['time_limit_seconds'])} on the clock. "
                 "The clock is running. Answers count only when you reply.\n\n")
        q = self.question(row["question_ids"][0])
        return intro + format_question(q, f"{code} · 1/{row['question_count']} · {mmss(remaining)} left", MAX_MESSAGE - len(intro))

    def challenge_turn(self, user: dict[str, Any], state: dict[str, Any], upper: str) -> str:
        row = self.conn.execute("select * from public.challenges where code = %s", (state.get("code"),)).fetchone()
        if not row or not user.get("user_id"):
            self.save_state(user["phone"], {})
            return "That challenge is no longer available. Send *MENU* for options."
        row = dict(row)
        attempt = self.conn.execute(
            "select * from public.challenge_attempts where challenge_id = %s and user_id = %s for update",
            (row["id"], user["user_id"]),
        ).fetchone()
        if attempt is None or attempt["submitted_at"]:
            self.save_state(user["phone"], {})
            return self.leaderboard_text(row, user["user_id"], "This challenge is already finished.")
        answers = dict(state.get("answers") or {})
        ids = list(row["question_ids"])
        i = int(state.get("i", 0))
        remaining = row["time_limit_seconds"] - (datetime.now(timezone.utc) - attempt["started_at"]).total_seconds()

        if remaining <= 0:
            return self.finish(user, row, attempt, answers, "Time's up.")
        first = upper.split()[0] if upper.split() else ""
        if first == "STOP":
            return self.finish(user, row, attempt, answers, "Submitted early.")
        letter = upper.strip(" .)")
        if letter in {"A", "B", "C", "D"} or first == "SKIP":
            if letter in {"A", "B", "C", "D"}:
                answers[ids[i]] = letter
            i += 1
        else:
            return f"Reply A, B, C or D (or SKIP). Send STOP to submit now. {mmss(remaining)} left."
        if i >= len(ids):
            return self.finish(user, row, attempt, answers, "All done.")
        state.update({"i": i, "answers": answers})
        self.save_state(user["phone"], state)
        return format_question(self.question(ids[i]), f"{row['code']} · {i + 1}/{len(ids)} · {mmss(remaining)} left")

    def finish(self, user: dict[str, Any], row: dict[str, Any], attempt: dict[str, Any], answers: dict[str, Any], why: str) -> str:
        grade, late = self.finish_challenge(self.conn, row, attempt, user["user_id"], answers)
        self.save_state(user["phone"], {})
        missed = [d for d in grade["details"] if not d["correct"]]
        review = ""
        if missed:
            review = "\n\nAnswers you missed: " + ", ".join(
                f"Q{grade['details'].index(d) + 1} → {d['correct_answer']}" for d in missed[:20]
            )
        return self.leaderboard_text(row, user["user_id"], f"{why} You scored *{grade['correct']}/{grade['total']}*.{' (late)' if late else ''}{review}")

    def leaderboard_text(self, row: dict[str, Any], user_id: Any, top: str) -> str:
        board = self.conn.execute(
            """
            select ca.user_id, p.full_name, ca.correct_count, ca.total_count, ca.duration_seconds, ca.late
            from public.challenge_attempts ca join public.profiles p on p.id = ca.user_id
            where ca.challenge_id = %s and ca.submitted_at is not null
            order by ca.late asc, ca.correct_count desc, ca.duration_seconds asc, ca.submitted_at asc
            limit 10
            """,
            (row["id"],),
        ).fetchall()
        lines = [
            f"{n}. {b['full_name'] or 'GoldBook student'}{' (you)' if str(b['user_id']) == str(user_id) else ''}: "
            f"{b['correct_count']}/{b['total_count']} in {mmss(b['duration_seconds'] or 0)}{' · late' if b['late'] else ''}"
            for n, b in enumerate(board, start=1)
        ]
        link = f"\n\nFull review: {SITE_URL}/challenge.html?code={row['code']}" if SITE_URL else ""
        return f"{top}\n\n*Leaderboard: {row['title']}*\n" + ("\n".join(lines) or "Nobody has finished yet.") + link


def window_open(user: dict[str, Any]) -> bool:
    """True if the student wrote to GoldBook in the last 23.5 hours (WhatsApp's free reply window)."""
    last = user.get("last_inbound_at")
    return bool(last) and (datetime.now(timezone.utc) - last).total_seconds() < 23.5 * 3600


def run_daily(conn: Any, slot: str, finish_challenge: Callable[..., Any]) -> dict[str, int]:
    """Send the morning or evening daily question to every student who opted in.

    Inside the 24-hour window the question itself is sent (an ordinary message).
    Outside it, the morning run sends the approved template asking the student to reply GO;
    the evening run skips them, so a student is never sent more than one paid message a day."""
    if slot not in {"morning", "evening"}:
        raise ValueError("slot must be morning or evening")
    today = datetime.now(timezone.utc).date().isoformat()
    tag = f"{today}-{slot}"
    users = conn.execute(
        """
        select * from public.whatsapp_users
        where daily_opt_in and coalesce(last_daily_slot, '') <> %s
        order by last_inbound_at desc nulls last
        limit %s
        """,
        (tag, DAILY_LIMIT_PER_RUN),
    ).fetchall()
    counts = {"questions": 0, "invitations": 0, "skipped": 0, "failed": 0}
    bot = Bot(conn, finish_challenge)
    for row in users:
        user = dict(row)
        state = user.get("state") or {}
        if state.get("mode") == "challenge":
            counts["skipped"] += 1
            continue
        try:
            if window_open(user):
                send_text(user["phone"], bot.serve_daily(user, slot))
                counts["questions"] += 1
            elif slot == "morning" and DAILY_TEMPLATE:
                send_template(user["phone"], DAILY_TEMPLATE, DAILY_TEMPLATE_LANG)
                bot.save_state(user["phone"], {"pending_daily": True, "slot": "morning"})
                counts["invitations"] += 1
            else:
                counts["skipped"] += 1
                continue
            conn.execute("update public.whatsapp_users set last_daily_slot = %s where phone = %s", (tag, user["phone"]))
            conn.commit()
        except Exception:
            conn.rollback()
            counts["failed"] += 1
    return counts


def new_link_code(conn: Any, user_id: Any) -> str:
    conn.execute("delete from public.whatsapp_link_codes where user_id = %s or expires_at < now()", (user_id,))
    for _ in range(10):
        code = f"{secrets.randbelow(1_000_000):06d}"
        if not conn.execute("select 1 from public.whatsapp_link_codes where code = %s", (code,)).fetchone():
            conn.execute("insert into public.whatsapp_link_codes (code, user_id) values (%s, %s)", (code, user_id))
            return code
    raise RuntimeError("Could not create a link code. Try again.")
