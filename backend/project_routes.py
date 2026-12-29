"""
Per-user PostgreSQL project & video history routes for MIMIC.
Every query and mutation is strictly scoped to the authenticated user's ID.
"""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from auth_routes import require_auth_user
from db import GeneratedVideo, ProcessingHistory, Project, SessionLocal, UploadedVideo

router = APIRouter(prefix="/projects", tags=["Projects"])


class CreateProjectPayload(BaseModel):
    title: str
    description: str = ""
    status: str = "completed"
    theme: str = "walking"
    action: str = ""
    confidence: Optional[float] = None
    foley_prompt: str = ""
    output_video: Optional[str] = None


def _format_relative_time(dt: Optional[datetime]) -> str:
    if not dt:
        return "Just now"
    now = datetime.now(timezone.utc)
    target = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    seconds = max(0, int((now - target).total_seconds()))
    if seconds < 60:
        return "Just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hr ago"
    days = hours // 24
    if days == 1:
        return "Yesterday"
    return f"{days} days ago"


def serialize_project(project: Project) -> dict:
    latest_job: Optional[ProcessingHistory] = (
        sorted(project.processing_history, key=lambda j: j.created_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)[0]
        if project.processing_history
        else None
    )
    latest_gen: Optional[GeneratedVideo] = (
        sorted(project.generated_videos, key=lambda g: g.created_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)[0]
        if project.generated_videos
        else None
    )
    latest_upload: Optional[UploadedVideo] = (
        sorted(project.uploaded_videos, key=lambda u: u.created_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)[0]
        if project.uploaded_videos
        else None
    )

    duration_sec = (
        (latest_gen.duration_seconds if latest_gen else None)
        or (latest_upload.duration_seconds if latest_upload else None)
    )
    if duration_sec is not None:
        mins = int(duration_sec) // 60
        secs = int(round(duration_sec)) % 60
        duration_label = f"{mins}:{secs:02d}"
    else:
        duration_label = "0:08"

    action_text = (latest_job.detected_action if latest_job else "") or project.description or "Custom Foley Audio"
    prompt_text = (latest_job.foley_prompt if latest_job else "") or project.description or ""
    confidence_val = (
        round(float(latest_job.confidence), 2)
        if latest_job and latest_job.confidence is not None
        else 90.0
    )

    return {
        "id": project.id,
        "user_id": project.user_id,
        "title": project.title,
        "description": project.description,
        "status": project.status,
        "theme": project.theme or "walking",
        "action": action_text,
        "confidence": confidence_val,
        "event_mode": latest_job.event_mode if latest_job else "discrete",
        "foley_prompt": prompt_text,
        "event_timeline": list(latest_job.event_timeline_json or []) if latest_job else [],
        "analysis_metadata": dict(latest_job.analysis_metadata_json or {}) if latest_job else {},
        "output_video": latest_gen.output_url if latest_gen else None,
        "processing_seconds": latest_job.processing_seconds if latest_job else None,
        "duration": duration_label,
        "timeAgo": _format_relative_time(project.created_at),
        "created_at": project.created_at.isoformat() if project.created_at else None,
    }


@router.get("")
def list_user_projects(auth: dict = Depends(require_auth_user)):
    user_id = int(auth["user"]["id"])
    with SessionLocal() as db:
        rows = (
            db.execute(
                select(Project)
                .where(Project.user_id == user_id)
                .options(
                    selectinload(Project.uploaded_videos),
                    selectinload(Project.processing_history),
                    selectinload(Project.generated_videos),
                )
                .order_by(Project.created_at.desc(), Project.id.desc())
            )
            .scalars()
            .all()
        )
        return {"ok": True, "projects": [serialize_project(p) for p in rows]}


@router.post("")
def create_user_project(payload: CreateProjectPayload, auth: dict = Depends(require_auth_user)):
    user_id = int(auth["user"]["id"])
    allowed_status = {"draft", "uploaded", "processing", "completed", "failed"}
    status_val = payload.status if payload.status in allowed_status else "completed"

    with SessionLocal() as db:
        proj = Project(
            user_id=user_id,
            title=payload.title.strip() or "Untitled Project",
            description=payload.foley_prompt or payload.action or payload.description,
            status=status_val,
            theme=payload.theme or "walking",
        )
        db.add(proj)
        db.flush()

        # Re-query with relationships populated cleanly
        created = (
            db.execute(
                select(Project)
                .where(Project.id == proj.id)
                .options(
                    selectinload(Project.uploaded_videos),
                    selectinload(Project.processing_history),
                    selectinload(Project.generated_videos),
                )
            )
            .scalar_one()
        )
        db.commit()
        return {"ok": True, "project": serialize_project(created)}


@router.post("/seed-samples")
def seed_sample_projects(auth: dict = Depends(require_auth_user)):
    user_id = int(auth["user"]["id"])
    samples = [
        ("Walking Video", "Walking on Pavement", 94.2, "A person walking steadily on a paved road, realistic footsteps and natural shoe impacts.", "walking"),
        ("Car Drive", "Driving Sedan", 91.6, "Smooth car engine hum on asphalt street with subtle tire roll and wind.", "car"),
        ("Door Open", "Opening Wooden Door", 89.4, "Wooden door latch click followed by soft hinge creak indoors.", "door"),
        ("Rain Scene", "Rainfall Street", 96.1, "Steady rainfall on pavement with atmospheric water droplets.", "rain"),
        ("Soccer Kick", "Kicking Soccer Ball", 88.58, "Soccer ball kick on grass with crisp turf impact.", "soccer"),
    ]
    created_items = []
    with SessionLocal() as db:
        for title, action, conf, prompt, theme in samples:
            proj = Project(
                user_id=user_id,
                title=title,
                description=prompt,
                status="completed",
                theme=theme,
            )
            db.add(proj)
            db.flush()
            vid = UploadedVideo(
                user_id=user_id,
                project_id=proj.id,
                original_filename=f"{title.lower().replace(' ', '_')}.mp4",
                stored_filename=f"sample_{user_id}_{proj.id}.mp4",
                storage_path=f"samples/{title.lower().replace(' ', '_')}.mp4",
                mime_type="video/mp4",
                file_size_bytes=0,
                duration_seconds=8.0,
            )
            db.add(vid)
            db.flush()
            job = ProcessingHistory(
                user_id=user_id,
                project_id=proj.id,
                uploaded_video_id=vid.id,
                status="completed",
                detected_action=action,
                confidence=conf,
                event_mode="discrete" if theme in ("soccer", "door") else "continuous",
                foley_prompt=prompt,
                processing_seconds=2.4,
            )
            db.add(job)
        db.commit()

        rows = (
            db.execute(
                select(Project)
                .where(Project.user_id == user_id)
                .options(
                    selectinload(Project.uploaded_videos),
                    selectinload(Project.processing_history),
                    selectinload(Project.generated_videos),
                )
                .order_by(Project.created_at.desc(), Project.id.desc())
            )
            .scalars()
            .all()
        )
        created_items = [serialize_project(p) for p in rows]
    return {"ok": True, "projects": created_items}


@router.delete("/{project_id}")
def delete_user_project(project_id: int, auth: dict = Depends(require_auth_user)):
    user_id = int(auth["user"]["id"])
    with SessionLocal() as db:
        proj = db.execute(
            select(Project).where(Project.id == project_id, Project.user_id == user_id)
        ).scalar_one_or_none()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found in your account.")
        db.delete(proj)
        db.commit()
    return {"ok": True}
