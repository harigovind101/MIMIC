from datetime import datetime, timezone
from contextlib import asynccontextmanager
from pathlib import Path
import threading
import time
from typing import Optional
from uuid import uuid4

from fastapi import Depends, FastAPI, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from action_recognition import build_foley_prompt
from auth_routes import router as auth_router, require_auth_user
from db import GeneratedVideo, ProcessingHistory, Project, SessionLocal, UploadedVideo
from foleycrafter_service import (
    generate_foley,
    generate_foley_events,
    OUTPUT_ROOT,
    warmup_foleycrafter,
    shutdown_foleycrafter,
)
import pg_database as db
from project_routes import router as project_router, serialize_project
from studio_routes import router as studio_router
import studio_service as studio_svc
from temporal_event_detector import detect_temporal_events


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    # Pre-warm FoleyCrafter models in a background thread at server startup
    threading.Thread(target=warmup_foleycrafter, daemon=True).start()
    yield
    shutdown_foleycrafter()
    db.close_pool()


app = FastAPI(title="MIMIC API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(project_router)
app.include_router(studio_router)

UPLOAD_DIR = Path("uploads")
OUTPUT_DIR = Path("outputs")

UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
studio_svc.ensure_studio_dirs()

app.mount(
    "/generated",
    StaticFiles(directory=str(OUTPUT_ROOT)),
    name="generated"
)
app.mount(
    "/studio-audio",
    StaticFiles(directory=str(studio_svc.STUDIO_AUDIO_DIR)),
    name="studio-audio"
)
if studio_svc.SOUND_LIBRARY_DIR.exists():
    app.mount(
        "/sound-library",
        StaticFiles(directory=str(studio_svc.SOUND_LIBRARY_DIR)),
        name="sound-library"
    )

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi"}


@app.get("/")
def home():
    return {
        "message": "Welcome to MIMIC!",
        "status": "Backend is running successfully"
    }


@app.post("/upload")
async def upload_video(
    file: UploadFile = File(...),
    auth: dict = Depends(require_auth_user),
):
    user_id = int(auth["user"]["id"])
    original_name = Path(file.filename or "video.mp4").name
    extension = Path(original_name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only MP4, MOV and AVI videos are supported."
        )

    saved_name = f"{uuid4().hex}{extension}"
    saved_path = UPLOAD_DIR / saved_name

    with saved_path.open("wb") as buffer:
        while chunk := await file.read(1024 * 1024):
            buffer.write(chunk)

    await file.close()
    file_size = saved_path.stat().st_size

    with SessionLocal() as session:
        proj = Project(
            user_id=user_id,
            title=Path(original_name).stem or "Untitled Video",
            description="Uploaded video pending Foley generation",
            status="uploaded",
            theme="walking",
        )
        session.add(proj)
        session.flush()
        uploaded = UploadedVideo(
            user_id=user_id,
            project_id=proj.id,
            original_filename=original_name,
            stored_filename=saved_name,
            storage_path=str(saved_path.as_posix()),
            mime_type=file.content_type or "video/mp4",
            file_size_bytes=file_size,
        )
        session.add(uploaded)
        session.commit()
        uploaded_id = uploaded.id
        project_id = proj.id

    return {
        "message": "Video uploaded successfully!",
        "filename": saved_name,
        "uploaded_video_id": uploaded_id,
        "project_id": project_id,
    }


def _infer_theme(action: str) -> str:
    lower = (action or "").lower()
    if any(k in lower for k in ("ball", "kick", "soccer", "basketball")):
        return "soccer"
    if any(k in lower for k in ("car", "vehicle", "driv", "motor")):
        return "car"
    if "door" in lower:
        return "door"
    if any(k in lower for k in ("rain", "water")):
        return "rain"
    return "walking"


@app.post("/process/{filename}")
def process_video(
    filename: str,
    prompt: Optional[str] = Query(default=None),
    preserve_original_audio: bool = Query(default=True),
    auth: dict = Depends(require_auth_user),
):
    user_id = int(auth["user"]["id"])

    if Path(filename).name != filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename."
        )

    video_path = UPLOAD_DIR / filename

    if not video_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Uploaded video not found."
        )

    started_at = datetime.now(timezone.utc)
    with SessionLocal() as session:
        uploaded = session.execute(
            select(UploadedVideo).where(UploadedVideo.stored_filename == filename)
        ).scalar_one_or_none()
        if uploaded and uploaded.user_id != user_id:
            raise HTTPException(status_code=403, detail="This video belongs to another user account.")
        if not uploaded:
            proj = Project(user_id=user_id, title=Path(filename).stem, status="processing", theme="walking")
            session.add(proj)
            session.flush()
            uploaded = UploadedVideo(
                user_id=user_id,
                project_id=proj.id,
                original_filename=filename,
                stored_filename=filename,
                storage_path=str(video_path.as_posix()),
                mime_type="video/mp4",
                file_size_bytes=video_path.stat().st_size,
            )
            session.add(uploaded)
            session.flush()
        else:
            proj = session.get(Project, uploaded.project_id) if uploaded.project_id else None
            if not proj:
                proj = Project(user_id=user_id, title=Path(uploaded.original_filename).stem, status="processing", theme="walking")
                session.add(proj)
                session.flush()
                uploaded.project_id = proj.id
            else:
                proj.status = "processing"

        job = ProcessingHistory(
            user_id=user_id,
            project_id=proj.id,
            uploaded_video_id=uploaded.id,
            status="analyzing",
            started_at=started_at,
        )
        session.add(job)
        session.commit()
        proj_id = proj.id
        uploaded_id = uploaded.id
        job_id = job.id

    t_start = time.perf_counter()
    print("\nMIMIC is analysing the uploaded video & temporal timeline...")

    # 1. Stage 2+3+4 unified multi-signal analysis + temporal event detection
    timeline_res = detect_temporal_events(video_path, custom_prompt=prompt)

    if timeline_res is None:
        with SessionLocal() as session:
            job_row = session.get(ProcessingHistory, job_id)
            proj_row = session.get(Project, proj_id)
            if job_row:
                job_row.status = "failed"
                job_row.error_message = "Could not decode frames from this video."
                job_row.completed_at = datetime.now(timezone.utc)
            if proj_row:
                proj_row.status = "failed"
            session.commit()
        raise HTTPException(
            status_code=422,
            detail="Could not decode frames from this video."
        )

    analysis = timeline_res["analysis"]
    events = timeline_res["events"]
    action = analysis["action"]
    confidence = analysis["confidence"]
    event_mode = analysis["event_mode"]

    print(f"Detected action: {action} | events={len(events)} ({timeline_res['timeline_strategy']})")
    print(f"Confidence: {confidence * 100:.2f}% (mode: {event_mode})")

    # 2. Resolve top-level prompt summary (preserving user override when specified)
    if prompt and prompt.strip():
        final_prompt = prompt.strip()
        _, event_mode = build_foley_prompt(final_prompt, event_mode=event_mode)
    else:
        final_prompt = analysis["foley_prompt"]

    with SessionLocal() as session:
        job_row = session.get(ProcessingHistory, job_id)
        if job_row:
            job_row.status = "synthesizing"
            job_row.detected_action = action
            job_row.confidence = round(confidence * 100, 2)
            job_row.event_mode = event_mode
            job_row.foley_prompt = final_prompt
            session.commit()

    print(f"\nMIMIC is generating event-synced Foley audio with warm FoleyCrafter (prompt: {final_prompt})...")

    # 3. Generate Foley audio per event and assemble timestamp-synced output video
    generated_audio_url: Optional[str] = None
    event_timeline_out: list[dict] = events
    sync_metadata: dict = {}

    def _to_generated_url(path_like: Optional[str | Path]) -> Optional[str]:
        if not path_like:
            return None
        try:
            rel = Path(path_like).resolve().relative_to(OUTPUT_ROOT.resolve())
            return f"/generated/{rel.as_posix()}"
        except Exception:
            return None

    try:
        if events:
            foley_res = generate_foley_events(
                video_path,
                events=events,
                fallback_prompt=final_prompt,
                preserve_original_audio=preserve_original_audio,
            )
            generated_video = foley_res["output_video"]
            generated_audio_url = _to_generated_url(foley_res.get("generated_audio"))
            sync_metadata = foley_res.get("sync_metadata") or {}
            event_timeline_out = []
            for ev in foley_res.get("event_timeline") or []:
                ev_clean = dict(ev)
                audio_path = ev_clean.get("audio_ref")
                raw_audio_path = ev_clean.get("raw_audio_ref")
                ev_clean["audio_url"] = _to_generated_url(audio_path)
                ev_clean["raw_audio_url"] = _to_generated_url(raw_audio_path)
                ev_clean["audio_filename"] = Path(audio_path).name if audio_path else None
                ev_clean.pop("audio_ref", None)
                ev_clean.pop("raw_audio_ref", None)
                event_timeline_out.append(ev_clean)
        else:
            generated_video = generate_foley(
                video_path,
                final_prompt,
                event_mode=event_mode,
                action_hint=action,
            )

    except Exception as error:
        print(f"FoleyCrafter error: {error}")
        with SessionLocal() as session:
            job_row = session.get(ProcessingHistory, job_id)
            proj_row = session.get(Project, proj_id)
            if job_row:
                job_row.status = "failed"
                job_row.error_message = str(error)
                job_row.completed_at = datetime.now(timezone.utc)
            if proj_row:
                proj_row.status = "failed"
            session.commit()
        raise HTTPException(
            status_code=500,
            detail=f"FoleyCrafter generation failed: {error}"
        )

    # 4. Create the URL for the generated video
    relative_path = generated_video.resolve().relative_to(
        OUTPUT_ROOT.resolve()
    )

    output_url = f"/generated/{relative_path.as_posix()}"
    elapsed = round(time.perf_counter() - t_start, 2)
    confidence_pct = round(confidence * 100, 2)
    completed_at = datetime.now(timezone.utc)

    analysis_metadata = {
        "top_predictions": analysis.get("top_predictions", []),
        "detected_objects": analysis.get("detected_objects", []),
        "visual_context": analysis.get("visual_context", {}),
        "uncertainty": analysis.get("uncertainty", {}),
        "prompt_details": analysis.get("prompt_details", {}),
        "idle_gaps": timeline_res.get("idle_gaps", []),
        "has_multiple_events": timeline_res.get("has_multiple_events", False),
        "has_ambience_bed": timeline_res.get("has_ambience_bed", False),
        "timeline_strategy": timeline_res.get("timeline_strategy", ""),
        "generated_audio_url": generated_audio_url,
        "sync_metadata": sync_metadata,
        "vram_peak_mb": foley_res.get("vram_peak_mb") if events else None,
        "vram_free_mb": foley_res.get("vram_free_mb") if events else None,
        "generation_seconds": foley_res.get("generation_seconds") if events else None,
    }

    with SessionLocal() as session:
        proj_row = session.get(Project, proj_id)
        job_row = session.get(ProcessingHistory, job_id)
        uploaded_row = session.get(UploadedVideo, uploaded_id)
        if uploaded_row and sync_metadata.get("input_duration"):
            uploaded_row.duration_seconds = float(sync_metadata["input_duration"])
            if sync_metadata.get("input_fps"):
                uploaded_row.fps = float(sync_metadata["input_fps"])
        if proj_row:
            proj_row.status = "completed"
            proj_row.description = final_prompt
            proj_row.theme = _infer_theme(action)
        if job_row:
            job_row.status = "completed"
            job_row.detected_action = action
            job_row.confidence = confidence_pct
            job_row.event_mode = event_mode
            job_row.foley_prompt = final_prompt
            job_row.event_timeline_json = event_timeline_out
            job_row.analysis_metadata_json = analysis_metadata
            job_row.processing_seconds = elapsed
            job_row.completed_at = completed_at

        gen_row = GeneratedVideo(
            user_id=user_id,
            project_id=proj_id,
            uploaded_video_id=uploaded_id,
            processing_history_id=job_id,
            output_filename=f"{uuid4().hex}_{generated_video.name}",
            output_url=output_url,
            duration_seconds=sync_metadata.get("output_duration") or timeline_res.get("video_duration"),
            audio_sample_rate=48000,
            normalized=True,
            file_size_bytes=generated_video.stat().st_size if generated_video.exists() else None,
        )
        session.add(gen_row)
        session.flush()
        full_proj = (
            session.execute(
                select(Project)
                .where(Project.id == proj_id)
                .options(
                    selectinload(Project.uploaded_videos),
                    selectinload(Project.processing_history),
                    selectinload(Project.generated_videos),
                )
            )
            .scalar_one()
        )
        serialized_proj = serialize_project(full_proj)
        session.commit()

    print(f"\nMIMIC processing completed in {elapsed}s!")

    # 5. Return the result to the frontend (preserving all legacy keys + Stage 4 structured data)
    return {
        "message": "MIMIC processing completed successfully!",
        "action": action,
        "confidence": confidence_pct,
        "event_mode": event_mode,
        "foley_prompt": final_prompt,
        "output_video": output_url,
        "generated_audio": generated_audio_url,
        "processing_seconds": elapsed,
        "event_timeline": event_timeline_out,
        "idle_gaps": timeline_res.get("idle_gaps", []),
        "has_multiple_events": timeline_res.get("has_multiple_events", False),
        "timeline_strategy": timeline_res.get("timeline_strategy", ""),
        "top_predictions": analysis.get("top_predictions", []),
        "detected_objects": analysis.get("detected_objects", []),
        "visual_context": analysis.get("visual_context", {}),
        "uncertainty": analysis.get("uncertainty", {}),
        "prompt_details": analysis.get("prompt_details", {}),
        "sync_metadata": sync_metadata,
        "project": serialized_proj,
    }
