"""
SQLAlchemy database package for MIMIC.
"""

from db.models import (
    AppSetting,
    AuthLog,
    Base,
    ExportedVideo,
    GeneratedVideo,
    ProcessingHistory,
    Project,
    ProjectEditHistory,
    ProjectEditState,
    UploadedVideo,
    User,
    UserSession,
)
from db.session import (
    SessionLocal,
    close_engine,
    ensure_database_exists,
    get_connection_summary,
    get_database_url,
    get_db,
    get_engine,
    test_connection,
)

__all__ = [
    "AppSetting",
    "AuthLog",
    "Base",
    "ExportedVideo",
    "GeneratedVideo",
    "ProcessingHistory",
    "Project",
    "ProjectEditHistory",
    "ProjectEditState",
    "SessionLocal",
    "UploadedVideo",
    "User",
    "UserSession",
    "close_engine",
    "ensure_database_exists",
    "get_connection_summary",
    "get_database_url",
    "get_db",
    "get_engine",
    "test_connection",
]
