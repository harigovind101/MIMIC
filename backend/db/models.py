"""
SQLAlchemy ORM models for MIMIC (PostgreSQL 18).
Covers users, auth sessions, auth audit logs, settings, projects,
uploaded video metadata, processing history, and generated video outputs.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Text,
    desc,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("provider IN ('local', 'google')", name="provider_allowed"),
        CheckConstraint("plan IN ('Free', 'Pro', 'Studio', 'Pro Studio')", name="plan_allowed"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    provider: Mapped[str] = mapped_column(Text, nullable=False, server_default="local")
    google_sub: Mapped[Optional[str]] = mapped_column(Text, nullable=True, unique=True)
    avatar_url: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    plan: Mapped[str] = mapped_column(Text, nullable=False, server_default="Free")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    last_login_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    auth_logs: Mapped[list["AuthLog"]] = relationship(back_populates="user")
    projects: Mapped[list["Project"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    uploaded_videos: Mapped[list["UploadedVideo"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    processing_history: Mapped[list["ProcessingHistory"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    generated_videos: Mapped[list["GeneratedVideo"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class UserSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        Index("sessions_user_id_idx", "user_id"),
        Index("sessions_expires_at_idx", "expires_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    remember_me: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    user: Mapped["User"] = relationship(back_populates="sessions")


class AuthLog(Base):
    __tablename__ = "auth_logs"
    __table_args__ = (
        CheckConstraint("status IN ('success', 'failed')", name="status_allowed"),
        Index("auth_logs_user_id_created_at_idx", "user_id", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    email: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False, server_default="local")
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="success")
    detail: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[Optional["User"]] = relationship(back_populates="auth_logs")


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'uploaded', 'processing', 'completed', 'failed')",
            name="project_status_allowed",
        ),
        Index("projects_user_id_created_at_idx", "user_id", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    theme: Mapped[str] = mapped_column(Text, nullable=False, server_default="walking")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="projects")
    uploaded_videos: Mapped[list["UploadedVideo"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    processing_history: Mapped[list["ProcessingHistory"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    generated_videos: Mapped[list["GeneratedVideo"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    edit_state: Mapped[Optional["ProjectEditState"]] = relationship(
        back_populates="project", uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )
    edit_history: Mapped[list["ProjectEditHistory"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    exported_videos: Mapped[list["ExportedVideo"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )


class UploadedVideo(Base):
    __tablename__ = "uploaded_videos"
    __table_args__ = (
        CheckConstraint("file_size_bytes >= 0", name="uploaded_video_size_nonnegative"),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="uploaded_video_duration_nonnegative",
        ),
        Index("uploaded_videos_user_id_idx", "user_id"),
        Index("uploaded_videos_project_id_idx", "project_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    stored_filename: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="video/mp4")
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="uploaded_videos")
    project: Mapped[Optional["Project"]] = relationship(back_populates="uploaded_videos")
    processing_history: Mapped[list["ProcessingHistory"]] = relationship(
        back_populates="uploaded_video", cascade="all, delete-orphan", passive_deletes=True
    )
    generated_videos: Mapped[list["GeneratedVideo"]] = relationship(
        back_populates="uploaded_video", cascade="all, delete-orphan", passive_deletes=True
    )


class ProcessingHistory(Base):
    __tablename__ = "processing_history"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'analyzing', 'synthesizing', 'completed', 'failed')",
            name="processing_status_allowed",
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 100)",
            name="confidence_range",
        ),
        CheckConstraint(
            "processing_seconds IS NULL OR processing_seconds >= 0",
            name="processing_seconds_nonnegative",
        ),
        Index("processing_history_user_id_idx", "user_id"),
        Index("processing_history_project_id_idx", "project_id"),
        Index("processing_history_uploaded_video_id_idx", "uploaded_video_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    uploaded_video_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("uploaded_videos.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    detected_action: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    event_mode: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    foley_prompt: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    event_timeline_json: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    analysis_metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    processing_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="processing_history")
    project: Mapped[Optional["Project"]] = relationship(back_populates="processing_history")
    uploaded_video: Mapped["UploadedVideo"] = relationship(back_populates="processing_history")
    generated_videos: Mapped[list["GeneratedVideo"]] = relationship(back_populates="processing_job")


class GeneratedVideo(Base):
    __tablename__ = "generated_videos"
    __table_args__ = (
        CheckConstraint("audio_sample_rate > 0", name="sample_rate_positive"),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="generated_video_duration_nonnegative",
        ),
        CheckConstraint(
            "file_size_bytes IS NULL OR file_size_bytes >= 0",
            name="generated_video_size_nonnegative",
        ),
        Index("generated_videos_user_id_idx", "user_id"),
        Index("generated_videos_project_id_idx", "project_id"),
        Index("generated_videos_uploaded_video_id_idx", "uploaded_video_id"),
        Index("generated_videos_processing_history_id_idx", "processing_history_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    uploaded_video_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("uploaded_videos.id", ondelete="CASCADE"), nullable=False
    )
    processing_history_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("processing_history.id", ondelete="SET NULL"), nullable=True
    )
    output_filename: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    output_url: Mapped[str] = mapped_column(Text, nullable=False)
    audio_sample_rate: Mapped[int] = mapped_column(Integer, nullable=False, server_default="48000")
    normalized: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    file_size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="generated_videos")
    project: Mapped[Optional["Project"]] = relationship(back_populates="generated_videos")
    uploaded_video: Mapped["UploadedVideo"] = relationship(back_populates="generated_videos")
    processing_job: Mapped[Optional["ProcessingHistory"]] = relationship(back_populates="generated_videos")


class ProjectEditState(Base):
    __tablename__ = "project_edit_states"
    __table_args__ = (
        CheckConstraint("revision >= 1", name="edit_state_revision_positive"),
        Index("project_edit_states_user_id_idx", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    project_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    tracks_json: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    master_settings_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    last_preview_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="edit_state")


class ProjectEditHistory(Base):
    __tablename__ = "project_edit_history"
    __table_args__ = (
        Index("project_edit_history_project_id_idx", "project_id", desc("created_at")),
        Index("project_edit_history_user_id_idx", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    project_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    snapshot_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="edit_history")


class ExportedVideo(Base):
    __tablename__ = "exported_videos"
    __table_args__ = (
        CheckConstraint("version_number >= 1", name="export_version_positive"),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="exported_video_duration_nonnegative",
        ),
        CheckConstraint(
            "file_size_bytes IS NULL OR file_size_bytes >= 0",
            name="exported_video_size_nonnegative",
        ),
        Index("exported_videos_project_id_idx", "project_id", desc("created_at")),
        Index("exported_videos_user_id_idx", "user_id"),
        Index("exported_videos_source_gen_idx", "source_generated_video_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    project_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_generated_video_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey("generated_videos.id", ondelete="SET NULL"), nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    output_filename: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    output_path: Mapped[str] = mapped_column(Text, nullable=False)
    output_url: Mapped[str] = mapped_column(Text, nullable=False)
    settings_snapshot_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    file_size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    render_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="exported_videos")
