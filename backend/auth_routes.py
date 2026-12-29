"""
FastAPI authentication & account routes backed by PostgreSQL 18 and Google OAuth 2.0.
"""

import os
from pathlib import Path
import re
from typing import Optional

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse
import psycopg.errors
from pydantic import BaseModel
import requests
import truststore

import pg_database as db

# Inject Windows OS root trust store cleanly so HTTPS requests to oauth2.googleapis.com verify certs reliably.
truststore.inject_into_ssl()

ENV_PATH = Path(__file__).resolve().parent / ".env"
EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
GOOGLE_CLIENT_ID_REGEX = re.compile(r"^[0-9A-Za-z._-]+\.apps\.googleusercontent\.com$")

router = APIRouter(prefix="/auth", tags=["Authentication"])


class SignupPayload(BaseModel):
    name: str
    email: str
    password: str
    confirm_password: Optional[str] = None


class LoginPayload(BaseModel):
    email: str
    password: str
    remember_me: bool = True


class GoogleAuthPayload(BaseModel):
    credential: str
    remember_me: bool = True


class GoogleConfigPayload(BaseModel):
    client_id: str


class ProfileUpdatePayload(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    plan: Optional[str] = None


def _get_google_client_id() -> str:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    env_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    if env_id:
        return env_id
    return db.get_app_setting("google_client_id").strip()


def _save_google_client_id_env(client_id: str) -> None:
    lines = []
    if ENV_PATH.exists():
        lines = [
            line
            for line in ENV_PATH.read_text(encoding="utf-8").splitlines()
            if not line.startswith("GOOGLE_CLIENT_ID=")
        ]
    lines.append(f"GOOGLE_CLIENT_ID={client_id}")
    ENV_PATH.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    os.environ["GOOGLE_CLIENT_ID"] = client_id


def _extract_bearer(authorization: Optional[str]) -> str:
    if not authorization:
        return ""
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return ""


def _auth_error(status_code: int, field_errors: dict[str, str], message: str):
    return JSONResponse(
        status_code=status_code,
        content={"ok": False, "fieldErrors": field_errors, "error": message},
    )


def _require_db_ready():
    if not db.ensure_ready():
        info = db.get_connection_summary()
        raise HTTPException(
            status_code=503,
            detail=(
                "PostgreSQL database is not connected yet. "
                f"Add PGPASSWORD or DATABASE_URL in backend/.env ({info['error']})."
            ),
        )


def require_auth_user(authorization: Optional[str] = Header(default=None)) -> dict:
    """FastAPI dependency protecting API routes using PostgreSQL session tokens."""
    _require_db_ready()
    token = _extract_bearer(authorization)
    user = db.get_session_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Please log in.")
    return {"token": token, "user": user}


@router.get("/config")
def get_auth_config():
    stats = db.get_db_stats()
    client_id = _get_google_client_id()
    return {
        "database": "postgresql",
        "db_host": stats["host"],
        "db_port": stats["port"],
        "db_name": stats["dbname"],
        "db_ready": stats["ready"],
        "db_error": stats["error"],
        "google_enabled": bool(client_id),
        "google_client_id": client_id,
        "users_count": stats["users_count"],
    }


@router.post("/config/google")
def configure_google_oauth(payload: GoogleConfigPayload):
    if not db.ensure_ready():
        info = db.get_connection_summary()
        return _auth_error(503, {}, f"PostgreSQL is not connected yet: {info['error']}")

    client_id = payload.client_id.strip()
    if not GOOGLE_CLIENT_ID_REGEX.match(client_id):
        return _auth_error(
            400,
            {"google_client_id": "Enter a valid Google OAuth Client ID ending in .apps.googleusercontent.com."},
            "Invalid Google OAuth Client ID format.",
        )

    db.set_app_setting("google_client_id", client_id)
    _save_google_client_id_env(client_id)
    return {
        "ok": True,
        "google_enabled": True,
        "google_client_id": client_id,
    }


@router.post("/signup")
def signup(payload: SignupPayload):
    clean_name = payload.name.strip()
    clean_email = payload.email.strip().lower()
    raw_pass = payload.password or ""
    field_errors: dict[str, str] = {}

    if len(clean_name) < 2:
        field_errors["name"] = "Full name is required (at least 2 characters)."
    if not clean_email:
        field_errors["email"] = "Email address is required."
    elif not EMAIL_REGEX.match(clean_email):
        field_errors["email"] = "Enter a valid email address (e.g. name@example.com)."
    if not raw_pass:
        field_errors["password"] = "Password is required."
    elif len(raw_pass) < 6:
        field_errors["password"] = "Password must be at least 6 characters."
    if payload.confirm_password is not None:
        if not payload.confirm_password:
            field_errors["confirmPassword"] = "Please confirm your password."
        elif payload.confirm_password != raw_pass:
            field_errors["confirmPassword"] = "Passwords do not match."

    if field_errors:
        return _auth_error(400, field_errors, " ".join(field_errors.values()))

    if not db.ensure_ready():
        info = db.get_connection_summary()
        return _auth_error(
            503,
            {},
            f"PostgreSQL 18 is not connected yet. Set PGPASSWORD in backend/.env ({info['error']}).",
        )

    existing = db.get_user_by_email(clean_email)
    if existing:
        msg = "An account with this email already exists in PostgreSQL. Please login instead."
        db.record_auth_event(clean_email, "local", "signup_failed", False, existing["id"], "Duplicate email")
        return _auth_error(409, {"email": msg}, msg)

    try:
        user = db.create_local_user(clean_name, clean_email, raw_pass)
    except psycopg.errors.UniqueViolation:
        msg = "An account with this email already exists in PostgreSQL. Please login instead."
        return _auth_error(409, {"email": msg}, msg)

    token = db.create_session(user["id"], remember_me=True)
    db.record_auth_event(clean_email, "local", "signup", True, user["id"], "Account created in PostgreSQL")
    return {
        "ok": True,
        "token": token,
        "user": db.serialize_user(user),
    }


@router.post("/login")
def login(payload: LoginPayload):
    clean_email = payload.email.strip().lower()
    raw_pass = payload.password or ""
    field_errors: dict[str, str] = {}

    if not clean_email:
        field_errors["email"] = "Email address is required."
    elif not EMAIL_REGEX.match(clean_email):
        field_errors["email"] = "Enter a valid email address (e.g. name@example.com)."
    if not raw_pass:
        field_errors["password"] = "Password is required."
    elif len(raw_pass) < 6:
        field_errors["password"] = "Password must be at least 6 characters."

    if field_errors:
        return _auth_error(400, field_errors, " ".join(field_errors.values()))

    if not db.ensure_ready():
        info = db.get_connection_summary()
        return _auth_error(
            503,
            {},
            f"PostgreSQL 18 is not connected yet. Set PGPASSWORD in backend/.env ({info['error']}).",
        )

    user = db.get_user_by_email(clean_email)
    if not user:
        msg = "No account found with this email in PostgreSQL. Please sign up first."
        db.record_auth_event(clean_email, "local", "login_failed", False, None, "Email not registered")
        return _auth_error(401, {"email": msg}, msg)

    if not user.get("password_hash"):
        msg = "This account uses Google Sign-In. Click Google below to log in."
        db.record_auth_event(clean_email, "local", "login_failed", False, user["id"], "Google-only account")
        return _auth_error(400, {"email": msg}, msg)

    if not db.verify_password(raw_pass, user["password_hash"]):
        msg = "Incorrect password for this email address."
        db.record_auth_event(clean_email, "local", "login_failed", False, user["id"], "Incorrect password")
        return _auth_error(401, {"password": msg}, msg)

    db.touch_last_login(user["id"])
    refreshed = db.get_user_by_id(user["id"]) or user
    token = db.create_session(refreshed["id"], remember_me=payload.remember_me)
    db.record_auth_event(clean_email, "local", "login", True, refreshed["id"], "Password login verified in PostgreSQL")
    return {
        "ok": True,
        "token": token,
        "user": db.serialize_user(refreshed),
    }


@router.post("/google")
def google_login(payload: GoogleAuthPayload):
    if not db.ensure_ready():
        info = db.get_connection_summary()
        return _auth_error(503, {}, f"PostgreSQL is not connected yet: {info['error']}")

    client_id = _get_google_client_id()
    if not client_id:
        msg = "Google Client ID is not configured yet on the backend."
        return _auth_error(400, {"google": msg}, msg)

    credential = (payload.credential or "").strip()
    if not credential:
        msg = "Missing Google credential token."
        return _auth_error(400, {"google": msg}, msg)

    try:
        resp = requests.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": credential},
            timeout=8,
        )
    except requests.RequestException as exc:
        msg = f"Could not reach Google verification servers: {exc}"
        return _auth_error(502, {"google": msg}, msg)

    if resp.status_code != 200:
        msg = "Google ID token could not be verified or has expired."
        return _auth_error(401, {"google": msg}, msg)

    info = resp.json()
    aud = info.get("aud")
    sub = info.get("sub")
    email = (info.get("email") or "").strip().lower()
    email_verified = str(info.get("email_verified", "")).lower() == "true"

    if aud != client_id:
        msg = "Google token audience mismatch for this Client ID."
        return _auth_error(401, {"google": msg}, msg)
    if not sub or not email or not email_verified:
        msg = "Google account must have a verified email address."
        return _auth_error(401, {"google": msg}, msg)

    full_name = info.get("name") or email.split("@")[0]
    picture = info.get("picture") or ""

    user, is_new = db.upsert_google_user(sub, email, full_name, avatar_url=picture)
    token = db.create_session(user["id"], remember_me=payload.remember_me)
    db.record_auth_event(
        email,
        "google",
        "google_signup" if is_new else "google_login",
        True,
        user["id"],
        "Verified via Google OAuth tokeninfo (PostgreSQL)",
    )
    return {
        "ok": True,
        "is_new": is_new,
        "token": token,
        "user": db.serialize_user(user),
    }


@router.get("/me")
def get_me(auth: dict = Depends(require_auth_user)):
    user = auth["user"]
    return {
        "ok": True,
        "user": db.serialize_user(user),
        "recent_activity": db.get_recent_auth_events(user["id"], limit=5),
    }


@router.patch("/profile")
def update_profile(payload: ProfileUpdatePayload, auth: dict = Depends(require_auth_user)):
    user = auth["user"]
    if payload.email is not None and payload.email.strip():
        clean_email = payload.email.strip().lower()
        if not EMAIL_REGEX.match(clean_email):
            raise HTTPException(status_code=400, detail="Invalid email address format.")
    try:
        updated = db.update_user_profile_db(
            user["id"],
            name=payload.name,
            email=payload.email,
            plan=payload.plan,
        )
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="Email is already used by another account.")

    db.record_auth_event(
        updated["email"],
        updated["provider"],
        "profile_update",
        True,
        updated["id"],
        "Profile updated in PostgreSQL",
    )
    return {"ok": True, "user": db.serialize_user(updated)}


@router.post("/logout")
def logout(authorization: Optional[str] = Header(default=None)):
    if db.ensure_ready():
        token = _extract_bearer(authorization)
        user = db.get_session_user(token)
        if user:
            db.record_auth_event(user["email"], user["provider"], "logout", True, user["id"], "User logged out")
        db.revoke_session(token)
    return {"ok": True}
