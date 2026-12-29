import atexit
import json
from pathlib import Path
import queue
import shutil
import subprocess
import threading
from typing import Any
import uuid

from audio_sync_service import assemble_synced_video

# FoleyCrafter locations
FOLEYCRAFTER_PYTHON = Path(
    r"D:\miniconda\envs\foleycrafter\python.exe"
)

FOLEYCRAFTER_REPO = Path(
    r"C:\Users\LENOVO\MIMIC\FoleyCrafter"
)

WORKER_SCRIPT = Path(__file__).resolve().parent / "foley_worker.py"
OUTPUT_ROOT = Path(r"D:\MIMIC_Models\MIMIC_Output")


class _WarmWorkerManager:
    """Maintains a single warm FoleyCrafter worker process across requests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None

    def _ensure_started(self) -> subprocess.Popen:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc

        if not FOLEYCRAFTER_PYTHON.exists():
            raise FileNotFoundError("FoleyCrafter Python environment not found.")
        if not FOLEYCRAFTER_REPO.exists():
            raise FileNotFoundError("FoleyCrafter repository not found.")
        if not WORKER_SCRIPT.exists():
            raise FileNotFoundError(f"Worker script not found: {WORKER_SCRIPT}")

        proc = subprocess.Popen(
            [str(FOLEYCRAFTER_PYTHON), "-u", str(WORKER_SCRIPT)],
            cwd=str(FOLEYCRAFTER_REPO),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        # Wait for the {"ready": true} handshake from the warm worker
        ready_line = proc.stdout.readline() if proc.stdout else ""
        if not ready_line:
            proc.kill()
            raise RuntimeError("FoleyCrafter worker exited before becoming ready.")

        ready_payload = json.loads(ready_line)
        if not ready_payload.get("ready"):
            proc.kill()
            raise RuntimeError("FoleyCrafter worker failed startup handshake.")

        self._proc = proc
        return proc

    def warmup(self) -> None:
        with self._lock:
            self._ensure_started()

    def _communicate(self, payload: dict[str, Any], timeout_sec: float = 240.0) -> dict[str, Any]:
        with self._lock:
            proc = self._ensure_started()
            assert proc.stdin is not None and proc.stdout is not None

            request_payload = json.dumps(payload)
            out_q: queue.Queue = queue.Queue(maxsize=1)

            def _reader():
                try:
                    line = proc.stdout.readline()  # type: ignore[union-attr]
                    out_q.put((True, line))
                except Exception as exc:
                    out_q.put((False, exc))

            try:
                proc.stdin.write(request_payload + "\n")
                proc.stdin.flush()
            except Exception:
                self._proc = None
                raise

            reader_t = threading.Thread(target=_reader, daemon=True)
            reader_t.start()
            try:
                ok_read, data = out_q.get(timeout=timeout_sec)
            except queue.Empty as exc:
                try:
                    proc.kill()
                except Exception:
                    pass
                self._proc = None
                raise TimeoutError(f"FoleyCrafter worker timed out after {timeout_sec:.0f}s.") from exc

            if not ok_read:
                self._proc = None
                raise data  # type: ignore[misc]

            response_line = str(data or "").strip()
            if not response_line:
                self._proc = None
                raise RuntimeError("FoleyCrafter worker terminated unexpectedly.")

            result = json.loads(response_line)
            if not result.get("ok"):
                err_msg = str(result.get("error") or "FoleyCrafter generation failed.")
                if "out of memory" in err_msg.lower() or "cuda error" in err_msg.lower():
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    self._proc = None
                raise RuntimeError(err_msg)
            return result

    def run_job(
        self,
        video_path: Path,
        output_dir: Path,
        prompt: str,
        event_mode: str = "discrete",
        action_hint: str = "",
    ) -> Path:
        result = self._communicate(
            {
                "video_path": str(video_path),
                "output_dir": str(output_dir),
                "prompt": prompt,
                "nprompt": "music, speech, singing",
                "steps": 20,
                "seed": 42,
                "event_mode": event_mode,
                "action_hint": action_hint,
            },
            timeout_sec=240.0,
        )
        out_path = Path(result["output_video"])
        if not out_path.exists():
            raise FileNotFoundError("FoleyCrafter finished but generated video was not found.")
        return out_path

    def run_multi_event_job(
        self,
        video_path: Path,
        output_dir: Path,
        events: list[dict[str, Any]],
        fallback_prompt: str = "",
        steps: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "cmd": "multi_event",
            "video_path": str(video_path),
            "output_dir": str(output_dir),
            "events": events,
            "prompt": fallback_prompt,
            "seed": 42,
        }
        if steps is not None:
            payload["steps"] = int(steps)
        return self._communicate(payload, timeout_sec=360.0)


    def shutdown(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=5)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None


_worker = _WarmWorkerManager()
atexit.register(_worker.shutdown)


def warmup_foleycrafter() -> None:
    """Pre-load the warm FoleyCrafter worker in memory."""
    try:
        _worker.warmup()
    except Exception as exc:
        print(f"FoleyCrafter warmup warning: {exc}")


def shutdown_foleycrafter() -> None:
    """Cleanly stop the warm worker on server shutdown."""
    _worker.shutdown()


def generate_foley(
    video_path: Path,
    prompt: str,
    event_mode: str = "discrete",
    action_hint: str = "",
) -> Path:
    """
    Generate Foley audio for a video using the warm FoleyCrafter worker.
    Returns the path of the generated video.
    """
    video_path = Path(video_path).resolve()

    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    job_id = uuid.uuid4().hex
    input_dir = FOLEYCRAFTER_REPO / "mimic_inputs" / job_id
    output_dir = OUTPUT_ROOT / job_id

    input_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    input_video = input_dir / f"mimic_{job_id}{video_path.suffix.lower() or '.mp4'}"
    shutil.copy2(video_path, input_video)

    try:
        return _worker.run_job(
            input_video,
            output_dir,
            prompt,
            event_mode=event_mode,
            action_hint=action_hint,
        )
    finally:
        shutil.rmtree(input_dir, ignore_errors=True)


def generate_foley_events(
    video_path: Path,
    events: list[dict[str, Any]],
    fallback_prompt: str = "",
    preserve_original_audio: bool = True,
    steps: int | None = None,
) -> dict[str, Any]:
    """
    Generate event-specific Foley stems via the single warm FoleyCrafter worker,
    then assemble timestamp-aligned audio & mux losslessly via FFmpeg.
    """
    video_path = Path(video_path).resolve()
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")
    if video_path.stat().st_size == 0:
        raise ValueError(f"Video file is empty: {video_path}")

    job_id = uuid.uuid4().hex
    input_dir = FOLEYCRAFTER_REPO / "mimic_inputs" / job_id
    output_dir = OUTPUT_ROOT / job_id

    input_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    stem = f"mimic_{job_id}"
    input_video = input_dir / f"{stem}{video_path.suffix.lower() or '.mp4'}"
    shutil.copy2(video_path, input_video)

    try:
        worker_res = _worker.run_multi_event_job(
            video_path=input_video,
            output_dir=output_dir,
            events=events,
            fallback_prompt=fallback_prompt,
            steps=steps,
        )
        sync_res = assemble_synced_video(
            video_path=input_video,
            output_dir=output_dir,
            stem=stem,
            events=worker_res["events"],
            preserve_original_audio=preserve_original_audio,
        )
        return {
            "output_video": sync_res["output_video_path"],
            "generated_audio": sync_res["mixed_audio_path"],
            "event_timeline": sync_res["event_timeline"],
            "sync_metadata": sync_res["sync_metadata"],
            "generation_seconds": worker_res.get("generation_seconds"),
            "vram_free_mb": worker_res.get("vram_free_mb"),
            "vram_peak_mb": worker_res.get("vram_peak_mb"),
        }
    finally:
        shutil.rmtree(input_dir, ignore_errors=True)
