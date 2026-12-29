"""
PostgreSQL 18 data access helpers for MIMIC backed by SQLAlchemy 2.x Engine & ORM.
Schema lifecycle is managed by Alembic (`backend/alembic/`).
"""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any, Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db.models import AppSetting, AuthLog, User, UserSession
from db.session import (
    SessionLocal,
    close_engine,
    get_connection_summary as _session_summary,
    get_engine,
    test_connection,
)


def get_connection_summary() -> dict[str, Any]:
    return _session_summary()


def init_db() -> bool:
    """Verify PostgreSQL connectivity and warm the SQLAlchemy engine pool."""
    return test_connection()


def ensure_ready() -> bool:
    return get_engine() is not None


def close_pool() -> None:
    close_engine()


def hash_password(password: str, salt_hex: Optional[str] = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    _, salt_hex, _ = parts
    try:
        candidate = hash_password(password, salt_hex=salt_hex)
    except ValueError:
        return False
    return hmac.compare_digest(candidate, stored_hash)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _user_to_dict(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "password_hash": user.password_hash,
        "provider": user.provider,
        "google_sub": user.google_sub,
        "avatar_url": user.avatar_url,
        "plan": user.plan,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
        "last_login_at": user.last_login_at,
    }


def serialize_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "provider": row["provider"],
        "avatar_url": row.get("avatar_url") or "",
        "plan": row.get("plan") or "Free",
        "created_at": row["created_at"].isoformat() if hasattr(row["created_at"], "isoformat") else row["created_at"],
        "last_login_at": (
            row["last_login_at"].isoformat()
            if hasattr(row.get("last_login_at"), "isoformat")
            else row.get("last_login_at")
        ),
    }


def get_user_by_email(email: str) -> Optional[dict[str, Any]]:
    clean = email.strip().lower()
    with SessionLocal() as db:
        user = db.execute(select(User).where(func.lower(User.email) == clean)).scalar_one_or_none()
        return _user_to_dict(user) if user else None


def get_user_by_id(user_id: int) -> Optional[dict[str, Any]]:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        return _user_to_dict(user) if user else None


def create_local_user(name: str, email: str, password: str) -> dict[str, Any]:
    clean_name = name.strip()
    clean_email = email.strip().lower()
    pw_hash = hash_password(password)
    with SessionLocal() as db:
        user = User(
            name=clean_name,
            email=clean_email,
            password_hash=pw_hash,
            provider="local",
            plan="Free",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return _user_to_dict(user)


def upsert_google_user(
    google_sub: str,
    email: str,
    name: str,
    avatar_url: str = "",
) -> tuple[dict[str, Any], bool]:
    clean_email = email.strip().lower()
    clean_name = (name or clean_email.split("@")[0]).strip()
    now_utc = datetime.now(timezone.utc)
    with SessionLocal() as db:
        existing = db.execute(
            select(User).where((User.google_sub == google_sub) | (func.lower(User.email) == clean_email))
        ).scalar_one_or_none()
        if existing:
            if not existing.google_sub:
                existing.google_sub = google_sub
            if avatar_url:
                existing.avatar_url = avatar_url
            if not existing.name:
                existing.name = clean_name
            existing.last_login_at = now_utc
            existing.updated_at = now_utc
            db.commit()
            db.refresh(existing)
            return _user_to_dict(existing), False

        user = User(
            name=clean_name,
            email=clean_email,
            password_hash="",
            provider="google",
            google_sub=google_sub,
            avatar_url=avatar_url,
            plan="Free",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return _user_to_dict(user), True


def touch_last_login(user_id: int) -> None:
    now_utc = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.execute(
            update(User)
            .where(User.id == user_id)
            .values(last_login_at=now_utc, updated_at=now_utc)
        )
        db.commit()


def create_session(user_id: int, remember_me: bool = True) -> str:
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    now_utc = datetime.now(timezone.utc)
    lifetime = timedelta(days=30) if remember_me else timedelta(hours=24)
    expires_at = now_utc + lifetime
    with SessionLocal() as db:
        db.execute(delete(UserSession).where(UserSession.expires_at <= now_utc))
        db.add(
            UserSession(
                user_id=user_id,
                token_hash=token_hash,
                remember_me=remember_me,
                expires_at=expires_at,
            )
        )
        db.commit()
    return raw_token


def get_session_user(raw_token: str) -> Optional[dict[str, Any]]:
    if not raw_token:
        return None
    token_hash = _hash_token(raw_token)
    now_utc = datetime.now(timezone.utc)
    with SessionLocal() as db:
        user = db.execute(
            select(User)
            .join(UserSession, User.id == UserSession.user_id)
            .where(UserSession.token_hash == token_hash, UserSession.expires_at > now_utc)
        ).scalar_one_or_none()
        return _user_to_dict(user) if user else None


def revoke_session(raw_token: str) -> None:
    if not raw_token:
        return
    token_hash = _hash_token(raw_token)
    with SessionLocal() as db:
        db.execute(delete(UserSession).where(UserSession.token_hash == token_hash))
        db.commit()


def record_auth_event(
    email: str,
    provider: str,
    event_type: str,
    success: bool,
    user_id: Optional[int] = None,
    detail: str = "",
) -> None:
    status = "success" if success else "failed"
    with SessionLocal() as db:
        db.add(
            AuthLog(
                user_id=user_id,
                email=email.strip().lower(),
                provider=provider,
                event_type=event_type,
                status=status,
                detail=detail,
            )
        )
        db.commit()


def get_recent_auth_events(user_id: int, limit: int = 5) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.execute(
            select(AuthLog)
            .where(AuthLog.user_id == user_id)
            .order_by(AuthLog.created_at.desc())
            .limit(limit)
        ).scalars().all()
    return [
        {
            "id": row.id,
            "email": row.email,
            "provider": row.provider,
            "event_type": row.event_type,
            "status": row.status,
            "detail": row.detail,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def update_user_profile_db(
    user_id: int,
    name: Optional[str] = None,
    email: Optional[str] = None,
    plan: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if not user:
            return None
        if name is not None and name.strip():
            user.name = name.strip()
        if email is not None and email.strip():
            user.email = email.strip().lower()
        if plan is not None and plan.strip():
            user.plan = plan.strip()
        user.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(user)
        return _user_to_dict(user)


def get_app_setting(key: str) -> str:
    if not ensure_ready():
        return ""
    with SessionLocal() as db:
        setting = db.get(AppSetting, key)
        return setting.value if setting else ""


def set_app_setting(key: str, value: str) -> None:
    now_utc = datetime.now(timezone.utc)
    with SessionLocal() as db:
        stmt = (
            pg_insert(AppSetting)
            .values(key=key, value=value, updated_at=now_utc)
            .on_conflict_do_update(
                index_elements=[AppSetting.key],
                set_={"value": value, "updated_at": now_utc},
            )
        )
        db.execute(stmt)
        db.commit()


def get_db_stats() -> dict[str, Any]:
    if not ensure_ready():
        return {**get_connection_summary(), "users_count": 0}
    try:
        with SessionLocal() as db:
            cnt = db.execute(select(func.count(User.id))).scalar_one()
        return {**get_connection_summary(), "users_count": int(cnt)}
    except Exception:
        return {**get_connection_summary(), "users_count": 0}
