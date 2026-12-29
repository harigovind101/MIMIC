"""
MIMIC Edit Studio REST endpoints:
- Sound library catalog & custom audio uploads
- Real FFmpeg audio stem extraction & waveform peaks
- PostgreSQL edit state saving, history tracking, FFmpeg preview & multi-version export
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from auth_routes import require_auth_user
from db import (
    ExportedVideo,
    GeneratedVideo,
    ProcessingHistory,
    Project,
    ProjectEditHistory,
    ProjectEditState,
    SessionLocal,
    UploadedVideo,
)
from foleycrafter_service import OUTPUT_ROOT
import studio_service as svc

router = APIRouter(prefix="/studio", tags=["Edit Studio"])


class ResolveStudioPayload(BaseModel):
    project_id: Optional[int] = None
    title: str = "Untitled Foley Project"
    action: str = ""
    foley_prompt: str = ""
    output_video: Optional[str] = None
    theme: str = "walking"


class SaveEditStatePayload(BaseModel):
    title: Optional[str] = None
    tracks: list[dict[str, Any]]
    master_settings: dict[str, Any] = {}
    summary: str = "Saved Studio edit state"


class RenderStudioPayload(BaseModel):
    title: Optional[str] = None
    tracks: list[dict[str, Any]]
    master_settings: dict[str, Any] = {}


def _serialize_export(exp: ExportedVideo) -> dict[str, Any]:
    return {
        "id": exp.id,
        "project_id": exp.project_id,
        "version_number": exp.version_number,
        "output_filename": exp.output_filename,
        "output_url": exp.output_url,
        "duration_seconds": exp.duration_seconds,
        "file_size_bytes": exp.file_size_bytes,
        "render_seconds": exp.render_seconds,
        "created_at": exp.created_at.isoformat() if exp.created_at else None,
    }


def _load_owned_project(db, project_id: int, user_id: int) -> Project:
    proj = (
        db.execute(
            select(Project)
            .where(Project.id == project_id, Project.user_id == user_id)
            .options(
                selectinload(Project.uploaded_videos),
                selectinload(Project.processing_history),
                selectinload(Project.generated_videos),
                selectinload(Project.edit_state),
                selectinload(Project.edit_history),
                selectinload(Project.exported_videos),
            )
        )
        .scalar_one_or_none()
    )
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found in your account.")
    return proj


def _latest_item(items: list):
    if not items:
        return None
    return sorted(
        items,
        key=lambda x: x.created_at or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )[0]


def _resolve_project_media(proj: Project) -> dict[str, Any]:
    svc.ensure_studio_dirs()
    latest_up: Optional[UploadedVideo] = _latest_item(proj.uploaded_videos)
    latest_job: Optional[ProcessingHistory] = _latest_item(proj.processing_history)
    latest_gen: Optional[GeneratedVideo] = _latest_item(proj.generated_videos)

    source_video_path: Optional[Path] = None
    if latest_up and latest_up.storage_path:
        p = Path(latest_up.storage_path)
        if not p.is_absolute():
            p = (svc.BACKEND_DIR / p).resolve()
        if p.exists():
            source_video_path = p

    gen_video_path = svc.resolve_media_url_to_path(latest_gen.output_url if latest_gen else None)
    base_video_path = source_video_path or gen_video_path
    display_video_url = latest_gen.output_url if latest_gen else None

    video_meta = svc.probe_media(gen_video_path or base_video_path) if (gen_video_path or base_video_path) else {
        "duration": 8.0,
        "width": 1280,
        "height": 720,
        "fps": 30.0,
    }
    duration = float(video_meta.get("duration") or 8.0)
    if duration <= 0.1:
        duration = 8.0

    # Original video audio track (only if source upload actually contains an audio stream)
    orig_wav_url: Optional[str] = None
    orig_peaks: list[float] = []
    orig_dur = 0.0
    if source_video_path:
        orig_wav_path = svc.STEMS_ROOT / f"p{proj.id}" / "original.wav"
        if svc.extract_audio_wav(source_video_path, orig_wav_path):
            orig_wav_url = f"/generated/stems/p{proj.id}/original.wav"
            orig_peaks = svc.compute_waveform_peaks(orig_wav_path, bars=96)
            orig_dur = float(svc.probe_media(orig_wav_path).get("duration") or duration)

    # Generated Foley audio stem
    foley_wav_path = svc.find_foley_audio_stem(proj.id, gen_video_path)
    foley_wav_url: Optional[str] = None
    foley_peaks: list[float] = []
    foley_dur = duration
    foley_filename = ""
    if foley_wav_path and foley_wav_path.exists():
        try:
            rel = foley_wav_path.resolve().relative_to(OUTPUT_ROOT.resolve())
            foley_wav_url = f"/generated/{rel.as_posix()}"
        except ValueError:
            foley_wav_url = None
        if foley_wav_url:
            foley_peaks = svc.compute_waveform_peaks(foley_wav_path, bars=96)
            foley_dur = float(svc.probe_media(foley_wav_path).get("duration") or duration)
            foley_filename = foley_wav_path.name

    return {
        "latest_upload": latest_up,
        "latest_job": latest_job,
        "latest_gen": latest_gen,
        "source_video_path": source_video_path,
        "gen_video_path": gen_video_path,
        "base_video_path": base_video_path,
        "display_video_url": display_video_url,
        "duration": round(duration, 2),
        "width": video_meta.get("width"),
        "height": video_meta.get("height"),
        "fps": video_meta.get("fps"),
        "orig_wav_url": orig_wav_url,
        "orig_peaks": orig_peaks,
        "orig_dur": round(orig_dur, 2),
        "foley_wav_url": foley_wav_url,
        "foley_peaks": foley_peaks,
        "foley_dur": round(foley_dur, 2),
        "foley_filename": foley_filename,
    }


def _build_default_tracks(proj: Project, media: dict[str, Any]) -> list[dict[str, Any]]:
    latest_job = media.get("latest_job")
    action_text = (latest_job.detected_action if latest_job else "") or proj.description or "Action Detected"
    prompt_text = (latest_job.foley_prompt if latest_job else "") or proj.description or "AI-generated Foley audio"
    orig_clips = []
    if media["orig_wav_url"]:
        orig_clips.append(
            {
                "id": f"clip-orig-{proj.id}",
                "name": media["latest_upload"].original_filename if media["latest_upload"] else "original_audio.wav",
                "filename": "original.wav",
                "audioUrl": media["orig_wav_url"],
                "sourceDuration": media["orig_dur"] or media["duration"],
                "startTime": 0.0,
                "trimStart": 0.0,
                "trimEnd": media["orig_dur"] or media["duration"],
                "volume": 100,
                "fadeIn": False,
                "fadeOut": False,
                "fadeInDuration": 0.4,
                "fadeOutDuration": 0.4,
                "normalize": False,
                "muted": False,
                "peaks": media["orig_peaks"],
                "foleyPrompt": "Source camera audio",
                "detectedAction": "Original audio track",
                "color": "blue",
            }
        )

    foley_clips = []
    ambience_clips = []
    timeline_events = list(latest_job.event_timeline_json or []) if latest_job and isinstance(latest_job.event_timeline_json, list) else []

    if len(timeline_events) > 1:
        for ev_idx, ev in enumerate(timeline_events):
            if not ev.get("requires_generation", True):
                continue
            ev_url = ev.get("audio_url") or ev.get("raw_audio_url")
            ev_path = svc.resolve_media_url_to_path(ev_url)
            if not ev_path:
                continue
            ev_peaks = svc.compute_waveform_peaks(ev_path, bars=64)
            ev_src_dur = float(svc.probe_media(ev_path).get("duration") or ev.get("duration") or duration)
            ev_off = max(0.0, float(ev.get("audio_offset") or 0.0))
            ev_start = max(0.0, float(ev.get("start_time") or 0.0))
            ev_dur = max(0.1, float(ev.get("duration") or (float(ev.get("end_time") or duration) - ev_start)))
            ev_trim_end = min(ev_src_dur, ev_off + ev_dur)
            is_amb = ev.get("role") == "ambience"
            clip_item = {
                "id": f"clip-evt-{proj.id}-{ev_idx + 1}",
                "name": ev.get("audio_filename") or f"{ev.get('event_id', 'evt')}.wav",
                "filename": ev.get("audio_filename") or ev_path.name,
                "audioUrl": ev_url,
                "sourceDuration": round(ev_src_dur, 3),
                "startTime": round(ev_start, 3),
                "trimStart": round(ev_off, 3),
                "trimEnd": round(max(ev_off + 0.1, ev_trim_end), 3),
                "volume": int(round(min(1.0, float(ev.get("applied_gain") or ev.get("gain") or (0.55 if is_amb else 0.95))) * 100)),
                "fadeIn": False,
                "fadeOut": False,
                "fadeInDuration": 0.35 if is_amb else 0.15,
                "fadeOutDuration": 0.35 if is_amb else 0.15,
                "normalize": False,
                "muted": False,
                "peaks": ev_peaks,
                "foleyPrompt": ev.get("foley_prompt") or prompt_text,
                "detectedAction": ev.get("action") or action_text,
                "color": "emerald" if is_amb else "purple",
            }
            if is_amb:
                ambience_clips.append(clip_item)
            else:
                foley_clips.append(clip_item)

    if not foley_clips and not ambience_clips and media["foley_wav_url"]:
        foley_clips.append(
            {
                "id": f"clip-foley-{proj.id}",
                "name": media["foley_filename"] or "generated_foley.wav",
                "filename": media["foley_filename"] or "generated_foley.wav",
                "audioUrl": media["foley_wav_url"],
                "sourceDuration": media["foley_dur"] or media["duration"],
                "startTime": 0.0,
                "trimStart": 0.0,
                "trimEnd": media["foley_dur"] or media["duration"],
                "volume": 100,
                "fadeIn": False,
                "fadeOut": False,
                "fadeInDuration": 0.5,
                "fadeOutDuration": 0.5,
                "normalize": False,
                "muted": False,
                "peaks": media["foley_peaks"],
                "foleyPrompt": prompt_text,
                "detectedAction": action_text,
                "color": "purple",
            }
        )

    return [
        {
            "id": "track-original",
            "name": "Original Audio",
            "kind": "original",
            "color": "blue",
            "volume": 100,
            "muted": False,
            "visible": True,
            "locked": False,
            "emptyNote": "" if orig_clips else "Silent source video (no audio stream)",
            "clips": orig_clips,
        },
        {
            "id": "track-foley",
            "name": "Foley Audio",
            "kind": "foley",
            "color": "purple",
            "volume": 100,
            "muted": False,
            "visible": True,
            "locked": False,
            "emptyNote": "" if foley_clips else "No generated Foley stem found yet",
            "clips": foley_clips,
        },
        {
            "id": "track-ambience",
            "name": "Background Ambience",
            "kind": "ambience",
            "color": "emerald",
            "volume": 70,
            "muted": False,
            "visible": True,
            "locked": False,
            "emptyNote": "" if ambience_clips else "Drop or add ambience audio here",
            "clips": ambience_clips,
        },
        {
            "id": "track-sfx",
            "name": "Additional SFX",
            "kind": "sfx",
            "color": "amber",
            "volume": 85,
            "muted": False,
            "visible": True,
            "locked": False,
            "emptyNote": "Add sound effects from Sound Library ->",
            "clips": [],
        },
    ]


def _serialize_studio_payload(proj: Project, media: dict[str, Any]) -> dict[str, Any]:
    latest_job = media.get("latest_job")
    edit_state: Optional[ProjectEditState] = proj.edit_state
    tracks = (
        edit_state.tracks_json
        if edit_state and isinstance(edit_state.tracks_json, list) and edit_state.tracks_json
        else _build_default_tracks(proj, media)
    )
    master_settings = (
        edit_state.master_settings_json
        if edit_state and isinstance(edit_state.master_settings_json, dict)
        else {"masterVolume": 100, "playbackSpeed": 1, "zoom": 100}
    )

    exports = [
        _serialize_export(e)
        for e in sorted(
            proj.exported_videos or [],
            key=lambda x: x.version_number,
            reverse=True,
        )
    ]
    history = [
        {
            "id": h.id,
            "revision": h.revision,
            "summary": h.summary,
            "created_at": h.created_at.isoformat() if h.created_at else None,
        }
        for h in sorted(
            proj.edit_history or [],
            key=lambda x: x.revision,
            reverse=True,
        )[:15]
    ]

    return {
        "ok": True,
        "project": {
            "id": proj.id,
            "title": proj.title,
            "status": proj.status,
            "theme": proj.theme,
            "action": (latest_job.detected_action if latest_job else "") or proj.description or "Action Detected",
            "confidence": round(float(latest_job.confidence), 2)
            if latest_job and latest_job.confidence is not None
            else 90.0,
            "foley_prompt": (latest_job.foley_prompt if latest_job else "") or proj.description or "",
            "output_video": media["display_video_url"],
            "foley_audio_url": media["foley_wav_url"],
            "original_audio_url": media["orig_wav_url"],
            "duration": media["duration"],
            "width": media["width"],
            "height": media["height"],
            "fps": media["fps"],
            "has_real_video": bool(media["base_video_path"]),
        },
        "tracks": tracks,
        "master_settings": master_settings,
        "revision": edit_state.revision if edit_state else 1,
        "last_preview_url": edit_state.last_preview_url if edit_state else None,
        "updated_at": edit_state.updated_at.isoformat() if edit_state and edit_state.updated_at else None,
        "exports": exports,
        "edit_history": history,
    }


@router.get("/sound-library")
def get_sound_library(_auth: dict = Depends(require_auth_user)):
    return {"ok": True, "categories": svc.scan_sound_library()}


@router.get("/waveform")
def get_audio_waveform(
    url: str = Query(...),
    bars: int = Query(default=96, ge=16, le=240),
    _auth: dict = Depends(require_auth_user),
):
    path = svc.resolve_media_url_to_path(url)
    if not path:
        raise HTTPException(status_code=404, detail="Audio file not found.")
    info = svc.probe_media(path)
    peaks = svc.compute_waveform_peaks(path, bars=bars)
    return {
        "ok": True,
        "duration": round(float(info.get("duration") or 0.0), 2),
        "peaks": peaks,
    }


@router.post("/upload-audio")
async def upload_custom_audio(
    file: UploadFile = File(...),
    auth: dict = Depends(require_auth_user),
):
    svc.ensure_studio_dirs()
    user_id = int(auth["user"]["id"])
    original_name = Path(file.filename or "audio.wav").name
    ext = Path(original_name).suffix.lower()
    if ext not in svc.AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only WAV, MP3, OGG, FLAC, M4A, and AAC audio files are supported.",
        )

    user_dir = (svc.STUDIO_AUDIO_DIR / str(user_id)).resolve()
    user_dir.mkdir(parents=True, exist_ok=True)
    saved_name = f"{uuid4().hex}{ext}"
    dest_path = user_dir / saved_name

    with dest_path.open("wb") as buf:
        while chunk := await file.read(1024 * 1024):
            buf.write(chunk)
    await file.close()

    info = svc.probe_media(dest_path)
    dur = round(float(info.get("duration") or 0.0), 2)
    if not info.get("has_audio") or dur <= 0.05:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="Could not decode a valid audio stream from this file.")

    peaks = svc.compute_waveform_peaks(dest_path, bars=96)
    audio_url = f"/studio-audio/{user_id}/{saved_name}"
    return {
        "ok": True,
        "audio": {
            "id": f"custom-{uuid4().hex[:8]}",
            "name": Path(original_name).stem,
            "filename": original_name,
            "audio_url": audio_url,
            "duration": dur,
            "peaks": peaks,
        },
    }


@router.post("/projects/resolve")
def resolve_or_create_studio_project(
    payload: ResolveStudioPayload,
    auth: dict = Depends(require_auth_user),
):
    user_id = int(auth["user"]["id"])
    with SessionLocal() as db:
        proj: Optional[Project] = None
        if payload.project_id:
            proj = (
                db.execute(
                    select(Project)
                    .where(Project.id == payload.project_id, Project.user_id == user_id)
                    .options(
                        selectinload(Project.uploaded_videos),
                        selectinload(Project.processing_history),
                        selectinload(Project.generated_videos),
                        selectinload(Project.edit_state),
                        selectinload(Project.edit_history),
                        selectinload(Project.exported_videos),
                    )
                )
                .scalar_one_or_none()
            )
        if not proj and payload.output_video:
            gen_match = (
                db.execute(
                    select(GeneratedVideo)
                    .where(
                        GeneratedVideo.user_id == user_id,
                        GeneratedVideo.output_url == payload.output_video,
                    )
                )
                .scalar_one_or_none()
            )
            if gen_match and gen_match.project_id:
                proj = _load_owned_project(db, gen_match.project_id, user_id)

        if not proj:
            proj = Project(
                user_id=user_id,
                title=payload.title.strip() or "Untitled Foley Project",
                description=payload.foley_prompt or payload.action or "",
                status="completed",
                theme=payload.theme or "walking",
            )
            db.add(proj)
            db.flush()
            db.commit()
            proj = _load_owned_project(db, proj.id, user_id)

        media = _resolve_project_media(proj)
        return _serialize_studio_payload(proj, media)


@router.get("/projects/{project_id}")
def get_studio_project(project_id: int, auth: dict = Depends(require_auth_user)):
    user_id = int(auth["user"]["id"])
    with SessionLocal() as db:
        proj = _load_owned_project(db, project_id, user_id)
        media = _resolve_project_media(proj)
        return _serialize_studio_payload(proj, media)


@router.put("/projects/{project_id}/state")
def save_studio_project_state(
    project_id: int,
    payload: SaveEditStatePayload,
    auth: dict = Depends(require_auth_user),
):
    user_id = int(auth["user"]["id"])
    now_utc = datetime.now(timezone.utc)
    with SessionLocal() as db:
        proj = _load_owned_project(db, project_id, user_id)
        if payload.title is not None and payload.title.strip():
            proj.title = payload.title.strip()
            proj.updated_at = now_utc

        state = proj.edit_state
        if state is None:
            next_rev = 1
            state = ProjectEditState(
                project_id=proj.id,
                user_id=user_id,
                tracks_json=payload.tracks,
                master_settings_json=payload.master_settings,
                revision=next_rev,
            )
            db.add(state)
        else:
            next_rev = state.revision + 1
            state.tracks_json = payload.tracks
            state.master_settings_json = payload.master_settings
            state.revision = next_rev
            state.updated_at = now_utc

        db.add(
            ProjectEditHistory(
                project_id=proj.id,
                user_id=user_id,
                revision=next_rev,
                summary=payload.summary or "Saved Studio edit state",
                snapshot_json={
                    "title": proj.title,
                    "tracks": payload.tracks,
                    "master_settings": payload.master_settings,
                },
            )
        )
        db.commit()
        db.refresh(state)
        return {
            "ok": True,
            "revision": state.revision,
            "updated_at": state.updated_at.isoformat() if state.updated_at else now_utc.isoformat(),
        }


@router.post("/projects/{project_id}/preview")
def preview_studio_mix(
    project_id: int,
    payload: RenderStudioPayload,
    auth: dict = Depends(require_auth_user),
):
    user_id = int(auth["user"]["id"])
    with SessionLocal() as db:
        proj = _load_owned_project(db, project_id, user_id)
        media = _resolve_project_media(proj)
        base_video = media.get("base_video_path")
        if not base_video or not base_video.exists():
            raise HTTPException(
                status_code=400,
                detail="No generated or uploaded MP4 video file is linked to this project for FFmpeg preview rendering.",
            )

        preview_name = f"preview_p{proj.id}_{uuid4().hex[:8]}.mp4"
        preview_dir = svc.PREVIEWS_ROOT / str(user_id)
        preview_path = preview_dir / preview_name

        try:
            rendered = svc.mix_and_render_video(
                base_video_path=base_video,
                dest_video_path=preview_path,
                tracks=payload.tracks,
                master_settings=payload.master_settings,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"FFmpeg preview render failed: {exc}")

        preview_url = f"/generated/previews/{user_id}/{preview_name}"
        if proj.edit_state:
            proj.edit_state.last_preview_url = preview_url
            db.commit()

        return {
            "ok": True,
            "preview_url": preview_url,
            "duration_seconds": rendered["duration_seconds"],
            "render_seconds": rendered["render_seconds"],
        }


@router.post("/projects/{project_id}/export")
def export_studio_video(
    project_id: int,
    payload: RenderStudioPayload,
    auth: dict = Depends(require_auth_user),
):
    user_id = int(auth["user"]["id"])
    now_utc = datetime.now(timezone.utc)
    with SessionLocal() as db:
        proj = _load_owned_project(db, project_id, user_id)
        media = _resolve_project_media(proj)
        base_video = media.get("base_video_path")
        if not base_video or not base_video.exists():
            raise HTTPException(
                status_code=400,
                detail="No real video file exists on disk for this project. Upload and process a video first to export with FFmpeg.",
            )

        if payload.title is not None and payload.title.strip():
            proj.title = payload.title.strip()
            proj.updated_at = now_utc

        max_ver = db.execute(
            select(func.coalesce(func.max(ExportedVideo.version_number), 0)).where(
                ExportedVideo.project_id == proj.id
            )
        ).scalar_one()
        next_ver = int(max_ver) + 1
        export_filename = f"mimic_export_p{proj.id}_v{next_ver}_{uuid4().hex[:6]}.mp4"
        export_path = svc.EXPORTS_ROOT / str(user_id) / export_filename

        try:
            rendered = svc.mix_and_render_video(
                base_video_path=base_video,
                dest_video_path=export_path,
                tracks=payload.tracks,
                master_settings=payload.master_settings,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"FFmpeg export failed: {exc}")

        export_url = f"/generated/exports/{user_id}/{export_filename}"
        latest_gen = media.get("latest_gen")
        export_row = ExportedVideo(
            project_id=proj.id,
            user_id=user_id,
            source_generated_video_id=latest_gen.id if latest_gen else None,
            version_number=next_ver,
            output_filename=export_filename,
            output_path=str(export_path.as_posix()),
            output_url=export_url,
            settings_snapshot_json={
                "tracks": payload.tracks,
                "master_settings": payload.master_settings,
            },
            duration_seconds=rendered["duration_seconds"],
            file_size_bytes=rendered["file_size_bytes"],
            render_seconds=rendered["render_seconds"],
        )
        db.add(export_row)

        # Save latest edit state alongside export
        state = proj.edit_state
        if state is None:
            next_rev = 1
            db.add(
                ProjectEditState(
                    project_id=proj.id,
                    user_id=user_id,
                    tracks_json=payload.tracks,
                    master_settings_json=payload.master_settings,
                    revision=next_rev,
                    last_preview_url=export_url,
                )
            )
        else:
            next_rev = state.revision + 1
            state.tracks_json = payload.tracks
            state.master_settings_json = payload.master_settings
            state.revision = next_rev
            state.last_preview_url = export_url
            state.updated_at = now_utc

        db.add(
            ProjectEditHistory(
                project_id=proj.id,
                user_id=user_id,
                revision=next_rev,
                summary=f"Exported final video v{next_ver}",
                snapshot_json={
                    "title": proj.title,
                    "export_url": export_url,
                    "tracks": payload.tracks,
                    "master_settings": payload.master_settings,
                },
            )
        )
        db.commit()
        db.refresh(export_row)
        return {"ok": True, "export": _serialize_export(export_row)}


@router.get("/projects/{project_id}/exports")
def list_project_exports(project_id: int, auth: dict = Depends(require_auth_user)):
    user_id = int(auth["user"]["id"])
    with SessionLocal() as db:
        proj = _load_owned_project(db, project_id, user_id)
        rows = sorted(proj.exported_videos or [], key=lambda x: x.version_number, reverse=True)
        return {"ok": True, "exports": [_serialize_export(r) for r in rows]}
