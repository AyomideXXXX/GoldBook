from __future__ import annotations

import hashlib
import json
import threading
import time
from functools import wraps
from typing import Any, Callable, TypeVar
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import g, jsonify, request

from .config import SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL
from .db import connection

F = TypeVar("F", bound=Callable[..., Any])

# Supabase user verification is a remote request. A very short cache removes
# duplicate verification round-trips while a user moves between Greenbook pages
# or a page starts more than one API call. Backend role checks and RLS remain in
# place; this cache only remembers a recently verified access token.
_AUTH_CACHE_TTL_SECONDS = 30.0
_AUTH_CACHE_MAX = 256
_auth_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_auth_cache_lock = threading.Lock()


def _bearer_token() -> str | None:
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    token = header.split(" ", 1)[1].strip()
    return token or None


def _token_cache_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _cached_auth_user(token: str) -> dict[str, Any] | None:
    key = _token_cache_key(token)
    now = time.monotonic()
    with _auth_cache_lock:
        cached = _auth_cache.get(key)
        if not cached:
            return None
        expires_at, user = cached
        if expires_at <= now:
            _auth_cache.pop(key, None)
            return None
        return dict(user)


def _remember_auth_user(token: str, user: dict[str, Any]) -> None:
    key = _token_cache_key(token)
    now = time.monotonic()
    with _auth_cache_lock:
        if len(_auth_cache) >= _AUTH_CACHE_MAX:
            expired = [item_key for item_key, (expires_at, _) in _auth_cache.items() if expires_at <= now]
            for item_key in expired:
                _auth_cache.pop(item_key, None)
            if len(_auth_cache) >= _AUTH_CACHE_MAX:
                # Remove the entry closest to expiration to keep the cache bounded.
                oldest = min(_auth_cache, key=lambda item_key: _auth_cache[item_key][0])
                _auth_cache.pop(oldest, None)
        _auth_cache[key] = (now + _AUTH_CACHE_TTL_SECONDS, dict(user))


def _forget_auth_user(token: str) -> None:
    with _auth_cache_lock:
        _auth_cache.pop(_token_cache_key(token), None)


def _verify_with_supabase(token: str) -> dict[str, Any]:
    cached = _cached_auth_user(token)
    if cached is not None:
        return cached

    if not SUPABASE_URL or not SUPABASE_PUBLISHABLE_KEY:
        raise RuntimeError("Supabase Auth is not configured")
    req = Request(
        f"{SUPABASE_URL}/auth/v1/user",
        headers={
            "Authorization": f"Bearer {token}",
            "apikey": SUPABASE_PUBLISHABLE_KEY,
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urlopen(req, timeout=10) as response:
            user = json.loads(response.read().decode("utf-8"))
            _remember_auth_user(token, user)
            return user
    except HTTPError as error:
        if error.code in (401, 403):
            _forget_auth_user(token)
            raise PermissionError("Invalid or expired session") from error
        raise RuntimeError(f"Supabase Auth returned HTTP {error.code}") from error
    except URLError as error:
        raise RuntimeError("Unable to reach Supabase Auth") from error


def load_current_user() -> tuple[dict[str, Any], dict[str, Any]]:
    if hasattr(g, "auth_user") and hasattr(g, "profile"):
        return g.auth_user, g.profile
    token = _bearer_token()
    if not token:
        raise PermissionError("Authentication required")
    auth_user = _verify_with_supabase(token)
    user_id = auth_user.get("id")
    if not user_id:
        raise PermissionError("Invalid authenticated user")
    with connection() as conn:
        profile = conn.execute(
            "select * from public.profiles where id = %s",
            (user_id,),
        ).fetchone()
        if profile is None:
            name = (auth_user.get("user_metadata") or {}).get("full_name") or auth_user.get("email", "").split("@")[0]
            profile = conn.execute(
                """
                insert into public.profiles (id, email, full_name, role)
                values (%s, %s, %s, 'student')
                on conflict (id) do update set email = excluded.email
                returning *
                """,
                (user_id, auth_user.get("email"), name),
            ).fetchone()
    g.access_token = token
    g.auth_user = auth_user
    g.profile = dict(profile)
    return g.auth_user, g.profile


def require_auth(function: F) -> F:
    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any):
        try:
            load_current_user()
        except PermissionError as error:
            return jsonify(error=str(error)), 401
        except RuntimeError as error:
            return jsonify(error=str(error)), 503
        return function(*args, **kwargs)
    return wrapper  # type: ignore[return-value]


def require_roles(*roles: str):
    def decorator(function: F) -> F:
        @wraps(function)
        @require_auth
        def wrapper(*args: Any, **kwargs: Any):
            if g.profile.get("role") not in roles:
                return jsonify(error="You do not have permission to perform this action."), 403
            return function(*args, **kwargs)
        return wrapper  # type: ignore[return-value]
    return decorator


def profile_payload(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(profile["id"]),
        "email": profile.get("email"),
        "name": profile.get("full_name") or "Greenbook user",
        "role": profile.get("role", "student"),
        "schoolName": profile.get("school_name"),
        "graduationYear": profile.get("graduation_year"),
        "gpa": float(profile["gpa"]) if profile.get("gpa") is not None else None,
        "waecScores": profile.get("waec_scores") or {},
        "projectedEnglish": profile.get("projected_english"),
        "projectedMath": profile.get("projected_math"),
        "preferences": profile.get("preferences") or {},
        "createdAt": profile.get("created_at").isoformat() if profile.get("created_at") else None,
    }
