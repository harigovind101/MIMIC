
from pathlib import Path
from uuid import uuid4
import subprocess

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from action_recognition import recognize_action
from action_foley import select_action_foley

app = FastAPI(title="MIMIC API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path("uploads")
OUTPUT_DIR = Path("outputs")

UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

app.mount("/outputs", StaticFiles(directory="outputs"), name="outputs")

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi"}


@app.get("/")
def home():
    return {
        "message": "Welcome to MIMIC!",
        "status": "Backend is running successfully"
    }


@app.post("/upload")
async def upload_video(file: UploadFile = File(...)):

    extension = Path(file.filename or "").suffix.lower()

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

    return {
        "message": "Video uploaded successfully!",
        "filename": saved_name
    }


@app.post("/process/{filename}")
def process_video(filename: str):

    if Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")

    video_path = UPLOAD_DIR / filename

    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Uploaded video not found.")

    print("\nMIMIC is analysing the uploaded video...")

    # 1. Recognise the action
    result = recognize_action(video_path)

    if result is None:
        raise HTTPException(
            status_code=422,
            detail="Could not recognise an action in this video."
        )

    action, confidence = result

    print(f"Detected action: {action}")
    print(f"Confidence: {confidence * 100:.2f}%")

    if confidence < 0.50:
        raise HTTPException(
            status_code=422,
            detail="Action confidence is too low to select Foley."
        )

    # 2. Select matching Foley sound
    selected_sound = select_action_foley(action)

    if selected_sound is None:
        raise HTTPException(
            status_code=422,
            detail=f"No Foley sound available for: {action}"
        )

    # 3. Check whether the original video has audio
    probe = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=index",
            "-of", "csv=p=0",
            str(video_path)
        ],
        capture_output=True,
        text=True
    )

    has_original_audio = bool(probe.stdout.strip())

    # 4. Create output video
    output_name = f"mimic_{uuid4().hex}.mp4"
    output_path = OUTPUT_DIR / output_name

    if has_original_audio:
        audio_filter = (
            "[0:a:0]volume=1.0[original];"
            "[1:a:0]volume=0.7[foley];"
            "[original][foley]"
            "amix=inputs=2:duration=first:dropout_transition=2[mix]"
        )
        audio_map = "[mix]"
    else:
        audio_filter = "[1:a:0]volume=0.7[foley]"
        audio_map = "[foley]"

    command = [
        "ffmpeg",
        "-y",
        "-i", str(video_path),
        "-i", str(selected_sound),
        "-filter_complex", audio_filter,
        "-map", "0:v:0",
        "-map", audio_map,
        "-c:v", "copy",
        "-c:a", "aac",
        "-movflags", "+faststart",
        str(output_path)
    ]

    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as error:
        print(error.stderr)
        raise HTTPException(
            status_code=500,
            detail="FFmpeg could not create the final video."
        )

    print("\nMIMIC processing completed!")

    # 5. Return the result to the frontend
    return {
        "message": "MIMIC processing completed successfully!",
        "action": action,
        "confidence": round(confidence * 100, 2),
        "selected_sound": Path(selected_sound).name,
        "output_video": f"/outputs/{output_name}"
    }
