"""Lightweight local user authentication and session history store."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import secrets
from pathlib import Path
from typing import Any

DEFAULT_USERS_PATH = Path(__file__).resolve().parent.parent / "data" / "users.json"

DEMO_ACCOUNTS: list[dict[str, str]] = [
    {
        "name": "Alex Rivera",
        "email": "demo@cadence.ai",
        "password": "Cadence2026!",
        "role": "Backend Engineer",
        "exp": "Mid-level (3-5 yrs)",
        "skills": "Python, FastAPI, PostgreSQL, Docker, Kubernetes, IBM Cloud, REST & gRPC",
    },
    {
        "name": "Rohan",
        "email": "rohan@cadence.ai",
        "password": "Interview!26",
        "role": "Software Engineer",
        "exp": "Mid-level (3-5 yrs)",
        "skills": "Python, Java, C++, JavaScript, TypeScript, SQL, React, Node.js, AWS, Docker, System Design, DSA",
    },
]


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return salt.hex(), digest.hex()


def _verify_password(password: str, salt_hex: str, expected_hex: str) -> bool:
    """Verify a plaintext password against stored PBKDF2 salt and digest."""
    _, candidate_hex = _hash_password(password, salt_hex=salt_hex)
    return hmac.compare_digest(candidate_hex, expected_hex)


def _utc_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _load_store(store_path: Path | None = None) -> dict[str, Any]:
    """Load the JSON user store, seeding demo accounts on first initialization."""
    path = store_path or DEFAULT_USERS_PATH
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("users"), dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass

    users: dict[str, dict[str, Any]] = {}
    for demo in DEMO_ACCOUNTS:
        salt_hex, hash_hex = _hash_password(demo["password"])
        email_key = demo["email"].lower()
        users[email_key] = {
            "name": demo["name"],
            "email": email_key,
            "username": email_key.split("@")[0],
            "salt": salt_hex,
            "password_hash": hash_hex,
            "role": demo["role"],
            "exp": demo["exp"],
            "skills": demo["skills"],
            "created_at": _utc_iso(),
            "sessions": [],
        }

    store = {"users": users}
    _save_store(store, path)
    return store


def _save_store(store: dict[str, Any], store_path: Path | None = None) -> None:
    path = store_path or DEFAULT_USERS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, indent=2), encoding="utf-8")


def _sanitize_user(user: dict[str, Any]) -> dict[str, Any]:
    """Return user profile dictionary without sensitive hash fields."""
    return {
        "name": user.get("name", ""),
        "email": user.get("email", ""),
        "username": user.get("username", ""),
        "role": user.get("role", ""),
        "exp": user.get("exp", ""),
        "skills": user.get("skills", ""),
        "created_at": user.get("created_at", ""),
        "sessions": list(user.get("sessions", [])),
    }


def authenticate_user(
    identifier: str,
    password: str,
    store_path: Path | None = None,
) -> tuple[bool, dict[str, Any] | None, str]:
    """Authenticate a user by email or username and password."""
    clean_id = identifier.strip().lower()
    if not clean_id or not password:
        return False, None, "Enter both your email/username and password."

    store = _load_store(store_path)
    users = store["users"]

    matched_user: dict[str, Any] | None = users.get(clean_id)
    if matched_user is None:
        for user in users.values():
            if str(user.get("username", "")).lower() == clean_id:
                matched_user = user
                break

    if matched_user is None:
        return False, None, "No account found for that email or username."

    if not _verify_password(password, matched_user["salt"], matched_user["password_hash"]):
        return False, None, "Incorrect password. Please check your credentials."

    return True, _sanitize_user(matched_user), f"Welcome back, {matched_user['name']}."


def register_user(
    name: str,
    email: str,
    password: str,
    role: str = "Software Engineer",
    exp: str = "Mid-level (3-5 yrs)",
    skills: str = "",
    store_path: Path | None = None,
) -> tuple[bool, dict[str, Any] | None, str]:
    """Register a new candidate account with salted PBKDF2 password storage."""
    clean_name = name.strip()
    clean_email = email.strip().lower()
    if not clean_name:
        return False, None, "Full name is required."
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        return False, None, "Please enter a valid email address."
    if len(password) < 6:
        return False, None, "Password must be at least 6 characters long."

    store = _load_store(store_path)
    users = store["users"]
    if clean_email in users:
        return False, None, "An account with this email already exists. Try signing in."

    salt_hex, hash_hex = _hash_password(password)
    username = clean_email.split("@")[0]
    record = {
        "name": clean_name,
        "email": clean_email,
        "username": username,
        "salt": salt_hex,
        "password_hash": hash_hex,
        "role": role.strip() or "Software Engineer",
        "exp": exp.strip() or "Mid-level (3-5 yrs)",
        "skills": skills.strip(),
        "created_at": _utc_iso(),
        "sessions": [],
    }
    users[clean_email] = record
    _save_store(store, store_path)
    return True, _sanitize_user(record), f"Account created for {clean_name}."


def record_user_session(
    email: str,
    mode: str,
    role: str,
    score: float | None,
    summary: str,
    store_path: Path | None = None,
) -> None:
    """Append a completed Prep Plan or Mock Interview summary to the user's history."""
    clean_email = email.strip().lower()
    if not clean_email:
        return
    store = _load_store(store_path)
    user = store["users"].get(clean_email)
    if not user:
        return

    sessions = user.setdefault("sessions", [])
    sessions.insert(
        0,
        {
            "timestamp": _utc_iso(),
            "mode": mode,
            "role": role,
            "score": round(float(score), 1) if score is not None else None,
            "summary": summary[:160],
        },
    )
    user["sessions"] = sessions[:15]
    _save_store(store, store_path)


def get_user_history(email: str, store_path: Path | None = None) -> list[dict[str, Any]]:
    """Fetch recent training sessions for a signed-in user."""
    clean_email = email.strip().lower()
    if not clean_email:
        return []
    store = _load_store(store_path)
    user = store["users"].get(clean_email)
    return list(user.get("sessions", [])) if user else []
