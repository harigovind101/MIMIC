# MIMIC
AI-Powered Automatic Foley Sound Generation System: video-to-sound-effect generation with temporal synchronization

## Overview

MIMIC is a full-stack web application that analyses uploaded videos, detects actions and temporal events, dynamically generates context-aware Foley prompts, synthesizes synchronized sound effects with **FoleyCrafter**, mixes audio tracks with **FFmpeg**, and lets users review, fine-tune, and export projects in a multitrack **Edit Studio**.

### Architecture & Tech Stack

- **Frontend (`frontend/`)**: React 19, Vite 8, React Router 7
- **Backend (`backend/`)**: FastAPI, SQLAlchemy, Alembic, PostgreSQL 18
- **AI / Media Pipeline**:
  - Multi-window **R3D-18** action recognition + **YOLOv8n** object detection & tracking (`backend/action_recognition.py`, `backend/detect_objects.py`)
  - Context-aware dynamic Foley prompt generation (`backend/foley_prompt_generator.py`)
  - Temporal event detection & multi-event segmentation (`backend/temporal_event_detector.py`)
  - **FoleyCrafter** conditioning & inference worker (`backend/foleycrafter_service.py`, `backend/foley_worker.py`)
  - Timestamp-based FFmpeg audio synchronization, mixing & limiting (`backend/audio_sync_service.py`, `backend/studio_service.py`)
- **Sound Library (`backend/sound_library/`)**: 23 local Foley audio assets across footsteps, doors, vehicles, and objects used by the Edit Studio

### Key Pages

- Landing page, Login / Sign Up (email/password + optional Google Sign-In)
- Dashboard & Projects library (per-user accounts & PostgreSQL persistence)
- Video Upload & Processing view (live backend status updates & original-audio preservation toggle)
- Result page (processed video preview, detected action/confidence, event timeline, Foley prompts, waveform)
- Edit Studio (multitrack audio timeline, clip positioning/trimming/volume/fades, sound library preview & add, FFmpeg export)

## Local Setup

### Prerequisites

- Python 3.10+ (with a CUDA-capable GPU recommended for FoleyCrafter; tuned for 6 GB VRAM)
- Node.js 18+ and npm
- PostgreSQL 18
- FFmpeg available on `PATH`

### 1. Database & Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\activate
# Install your PyTorch (CUDA), FastAPI, SQLAlchemy, Alembic, psycopg, OpenCV, Ultralytics, and audio dependencies
copy .env.example .env
# Edit backend/.env with your PostgreSQL credentials (and optional GOOGLE_CLIENT_ID)
alembic upgrade head
uvicorn main:app --host 127.0.0.1 --port 8000
```

Alembic migrations included in `backend/alembic/versions/`:
1. `0ab8cc39d743_initial_mimic_postgresql_schema.py`
2. `3f73389d364c_allow_pro_studio_plan.py`
3. `46577b4090eb_add_studio_edit_states_and_exports.py`
4. `55f6bc30383a_add_stage4_event_timeline_metadata.py`

### 2. Frontend

```powershell
cd frontend
npm install
npm run dev
```

The Vite dev server runs at `http://localhost:5173`.

### 3. FoleyCrafter (External Upstream Repository)

The full upstream `open-mmlab/FoleyCrafter` clone is excluded from this repository (size + nested `.git`). To reproduce the local low-VRAM (RTX 3050 6 GB) setup:

```powershell
git clone https://github.com/open-mmlab/FoleyCrafter.git
cd FoleyCrafter
git checkout b4526d1586aaf044140b359295504452297f8c13
git apply ..\foleycrafter_inference.patch
```

The patch ([`foleycrafter_inference.patch`](foleycrafter_inference.patch)) enables model CPU offloading for the vocoder, timestamp detector, diffusion pipeline, and IP-Adapter image encoder, and fixes MoviePy output duration clamping and file handle cleanup. Update the local `IP-Adapter` path inside `FoleyCrafter/inference.py` if your model weights live in a different directory.

## Excluded from Version Control

See [`.gitignore`](.gitignore) for the complete list. Intentionally excluded items include:

- Environment & secret files (`backend/.env`, `frontend/.env.local`, `*.local`)
- Virtual environments & packages (`backend/venv/`, `frontend/node_modules/`, `frontend/dist/`)
- Model weights (`*.pt`, `*.pth`, `*.pth.tar`, `*.ckpt`, `*.safetensors`)
- Runtime media artifacts (`backend/uploads/`, `backend/outputs/`, `backend/detected_frames/`, `backend/extracted_frames/`, `backend/mimic_*.mp4`)
- Nested upstream `FoleyCrafter/` clone (see patch instructions above)

## License

MIT — see [`LICENSE`](LICENSE).
