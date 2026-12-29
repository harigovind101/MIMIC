"""
SQLAlchemy 2.x PostgreSQL engine, connection pooling, and FastAPI session management.
Supports local PostgreSQL 18 (PG* env vars) and public cloud DATABASE_URL deployments.
"""

from collections.abc import Generator
import os
from pathlib import Path
import threading
from typing import Any, Optional
from urllib.parse import parse_qsl, urlparse

from dotenv import load_dotenv
import psycopg
from psycopg import sql as pg_sql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session, sessionmaker

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

_ENGINE_LOCK = threading.Lock()
_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker[Session]] = None
_last_error: str = ""


def _load_env() -> None:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)


def get_pg_settings() -> dict[str, Any]:
    _load_env()
    database_url = (os.getenv("DATABASE_URL") or "").strip()
    sslmode = (os.getenv("PGSSLMODE") or "prefer").strip()

    if database_url:
        parsed = urlparse(database_url)
        query_params = dict(parse_qsl(parsed.query))
        return {
            "database_url": database_url,
            "host": parsed.hostname or "127.0.0.1",
            "port": parsed.port or 5432,
            "user": parsed.username or "postgres",
            "password": parsed.password or "",
            "dbname": (parsed.path or "/mimic").lstrip("/") or "mimic",
            "sslmode": query_params.get("sslmode", sslmode),
        }

    port_raw = (os.getenv("PGPORT") or "5432").strip()
    return {
        "database_url": "",
        "host": (os.getenv("PGHOST") or "127.0.0.1").strip() or "127.0.0.1",
        "port": int(port_raw) if port_raw.isdigit() else 5432,
        "user": (os.getenv("PGUSER") or "postgres").strip() or "postgres",
        "password": (os.getenv("PGPASSWORD") or "").strip(),
        "dbname": (os.getenv("PGDATABASE") or "mimic").strip() or "mimic",
        "sslmode": sslmode,
    }


def get_database_url(include_database: bool = True) -> URL | str:
    """Build a PostgreSQL SQLAlchemy URL safely without leaking credentials in config files."""
    cfg = get_pg_settings()
    if cfg["database_url"]:
        raw = cfg["database_url"]
        if raw.startswith("postgres://"):
            raw = "postgresql+psycopg://" + raw[len("postgres://") :]
        elif raw.startswith("postgresql://"):
            raw = "postgresql+psycopg://" + raw[len("postgresql://") :]
        if not include_database:
            parsed = urlparse(raw)
            netloc = parsed.netloc
            query = f"?{parsed.query}" if parsed.query else ""
            return f"{parsed.scheme}://{netloc}/postgres{query}"
        return raw

    query = {}
    if cfg["sslmode"]:
        query["sslmode"] = cfg["sslmode"]

    return URL.create(
        drivername="postgresql+psycopg",
        username=cfg["user"],
        password=cfg["password"],
        host=cfg["host"],
        port=cfg["port"],
        database=cfg["dbname"] if include_database else "postgres",
        query=query,
    )


def get_connection_summary() -> dict[str, Any]:
    cfg = get_pg_settings()
    return {
        "host": cfg["host"],
        "port": cfg["port"],
        "dbname": cfg["dbname"],
        "user": cfg["user"],
        "sslmode": cfg["sslmode"],
        "has_credentials": bool(cfg["database_url"] or cfg["password"]),
        "ready": _engine is not None,
        "error": "" if _engine is not None else _last_error,
    }


def ensure_database_exists() -> None:
    """Create the target database safely if absent (non-destructive)."""
    cfg = get_pg_settings()
    if not (cfg["database_url"] or cfg["password"]):
        raise RuntimeError("Database credentials missing in backend/.env.")

    target_db = cfg["dbname"]
    try:
        with psycopg.connect(
            host=cfg["host"],
            port=cfg["port"],
            user=cfg["user"],
            password=cfg["password"],
            dbname=target_db,
            sslmode=cfg["sslmode"] or "prefer",
            connect_timeout=5,
        ) as conn:
            conn.execute("SELECT 1")
            return
    except psycopg.OperationalError as exc:
        if "does not exist" not in str(exc).lower():
            raise

    with psycopg.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        dbname="postgres",
        sslmode=cfg["sslmode"] or "prefer",
        autocommit=True,
        connect_timeout=5,
    ) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s",
            (target_db,),
        ).fetchone()
        if not exists:
            conn.execute(
                pg_sql.SQL("CREATE DATABASE {} WITH ENCODING 'UTF8'").format(
                    pg_sql.Identifier(target_db)
                )
            )


def _create_engine_instance() -> Engine:
    _load_env()
    pool_size = int(os.getenv("DB_POOL_SIZE", "5"))
    max_overflow = int(os.getenv("DB_MAX_OVERFLOW", "10"))
    pool_recycle = int(os.getenv("DB_POOL_RECYCLE", "1800"))
    timeout_ms = int(os.getenv("DB_STATEMENT_TIMEOUT_MS", "30000"))

    return create_engine(
        get_database_url(include_database=True),
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=pool_recycle,
        pool_timeout=15,
        connect_args={
            "connect_timeout": 5,
            "options": f"-c statement_timeout={timeout_ms} -c idle_in_transaction_session_timeout={timeout_ms}",
        },
        future=True,
    )


def get_engine() -> Optional[Engine]:
    global _engine, _session_factory, _last_error
    with _ENGINE_LOCK:
        if _engine is not None:
            return _engine

        cfg = get_pg_settings()
        if not (cfg["database_url"] or cfg["password"]):
            _last_error = "Set PGPASSWORD (or DATABASE_URL) in backend/.env to connect PostgreSQL 18."
            return None

        try:
            ensure_database_exists()
            eng = _create_engine_instance()
            with eng.connect() as conn:
                conn.execute(text("SELECT 1"))
            _engine = eng
            _session_factory = sessionmaker(
                bind=eng,
                autoflush=False,
                autocommit=False,
                expire_on_commit=False,
                class_=Session,
            )
            _last_error = ""
            return _engine
        except Exception as exc:
            _last_error = str(exc).strip() or "Could not connect to PostgreSQL."
            _engine = None
            _session_factory = None
            return None


def SessionLocal() -> Session:
    eng = get_engine()
    if eng is None or _session_factory is None:
        raise RuntimeError(_last_error or "PostgreSQL database is not connected.")
    return _session_factory()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a managed SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_connection() -> bool:
    eng = get_engine()
    if eng is None:
        return False
    with eng.connect() as conn:
        return conn.execute(text("SELECT 1")).scalar_one() == 1


def close_engine() -> None:
    global _engine, _session_factory
    with _ENGINE_LOCK:
        if _engine is not None:
            _engine.dispose()
            _engine = None
            _session_factory = None
