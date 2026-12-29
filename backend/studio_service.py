"""
FFmpeg media probing, waveform extraction, sound library scanning,
and multitrack audio mixing/export service for the MIMIC Edit Studio.
"""

import json
from pathlib import Path
import subprocess
import threading
import time
from typing import Any, Optional

import numpy as np
import soundfile as sf

from foleycrafter_service import OUTPUT_ROOT

BACKEND_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = (BACKEND_DIR / "uploads").resolve()
STUDIO_AUDIO_DIR = (UPLOAD_DIR / "studio_audio").resolve()
SOUND_LIBRARY_DIR = (BACKEND_DIR / "sound_library").resolve()

STEMS_ROOT = (OUTPUT_ROOT / "stems").resolve()
PREVIEWS_ROOT = (OUTPUT_ROOT / "previews").resolve()
EXPORTS_ROOT = (OUTPUT_ROOT / "exports").resolve()

AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac"}

SOUND_CATEGORIES: list[tuple[str, str]] = [
    ("Footsteps", "footsteps"),
    ("Doors", "doors"),
    ("Nature", "nature"),
    ("Weather", "weather"),
    ("Vehicles", "vehicles"),
    ("Cloth and movement", "cloth_movement"),
    ("Object interactions", "objects"),
    ("Background ambience", "ambience"),
]

_WAVEFORM_CACHE: dict[tuple[str, int, int], list[float]] = {}
_PROBE_CACHE: dict[tuple[str, int], dict[str, Any]] = {}
_CACHE_LOCK = threading.Lock()


def ensure_studio_dirs() -> None:
    STUDIO_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    STEMS_ROOT.mkdir(parents=True, exist_ok=True)
    PREVIEWS_ROOT.mkdir(parents=True, exist_ok=True)
    EXPORTS_ROOT.mkdir(parents=True, exist_ok=True)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def resolve_media_url_to_path(url_or_path: Optional[str]) -> Optional[Path]:
    """Safely map an app media URL (/generated/..., /sound-library/..., /studio-audio/...) to disk."""
    if not url_or_path:
        return None
    raw = url_or_path.strip().split("?", 1)[0]
    if raw.startswith("http://") or raw.startswith("https://"):
        # Strip host prefix if a full local API URL was passed
        for prefix in ("/generated/", "/sound-library/", "/studio-audio/"):
            idx = raw.find(prefix)
            if idx != -1:
                raw = raw[idx:]
                break

    candidate: Optional[Path] = None
    if raw.startswith("/generated/"):
        rel = raw[len("/generated/") :]
        p = (OUTPUT_ROOT / rel).resolve()
        if _is_within(p, OUTPUT_ROOT):
            candidate = p
    elif raw.startswith("/sound-library/"):
        rel = raw[len("/sound-library/") :]
        p = (SOUND_LIBRARY_DIR / rel).resolve()
        if _is_within(p, SOUND_LIBRARY_DIR):
            candidate = p
    elif raw.startswith("/studio-audio/"):
        rel = raw[len("/studio-audio/") :]
        p = (STUDIO_AUDIO_DIR / rel).resolve()
        if _is_within(p, STUDIO_AUDIO_DIR):
            candidate = p
    else:
        p = Path(raw)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        else:
            p = p.resolve()
        if any(_is_within(p, root) for root in (OUTPUT_ROOT, UPLOAD_DIR, SOUND_LIBRARY_DIR)):
            candidate = p

    if candidate and candidate.exists() and candidate.is_file():
        return candidate
    return None


def probe_media(path: Path) -> dict[str, Any]:
    path = path.resolve()
    if not path.exists():
        return {
            "duration": 0.0,
            "has_video": False,
            "has_audio": False,
            "width": None,
            "height": None,
            "fps": None,
            "video_codec": None,
            "audio_codec": None,
        }

    mtime = path.stat().st_mtime_ns
    cache_key = (str(path), mtime)
    with _CACHE_LOCK:
        cached = _PROBE_CACHE.get(cache_key)
    if cached is not None:
        return dict(cached)

    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    info: dict[str, Any] = {
        "duration": 0.0,
        "has_video": False,
        "has_audio": False,
        "width": None,
        "height": None,
        "fps": None,
        "video_codec": None,
        "audio_codec": None,
    }
    if proc.returncode == 0 and proc.stdout:
        try:
            data = json.loads(proc.stdout)
            fmt = data.get("format") or {}
            if fmt.get("duration"):
                info["duration"] = round(float(fmt["duration"]), 3)
            for stream in data.get("streams") or []:
                stype = stream.get("codec_type")
                if stype == "video" and not info["has_video"]:
                    info["has_video"] = True
                    info["width"] = stream.get("width")
                    info["height"] = stream.get("height")
                    info["video_codec"] = stream.get("codec_name")
                    r_fps = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or ""
                    if "/" in r_fps:
                        num, den = r_fps.split("/", 1)
                        if float(den) > 0:
                            info["fps"] = round(float(num) / float(den), 2)
                    if not info["duration"] and stream.get("duration"):
                        info["duration"] = round(float(stream["duration"]), 3)
                elif stype == "audio" and not info["has_audio"]:
                    info["has_audio"] = True
                    info["audio_codec"] = stream.get("codec_name")
                    if not info["duration"] and stream.get("duration"):
                        info["duration"] = round(float(stream["duration"]), 3)
        except Exception:
            pass

    if info["duration"] == 0.0 and path.suffix.lower() in {".wav", ".flac", ".ogg"}:
        try:
            sf_info = sf.info(str(path))
            info["duration"] = round(float(sf_info.duration), 3)
            info["has_audio"] = True
        except Exception:
            pass

    with _CACHE_LOCK:
        _PROBE_CACHE[cache_key] = dict(info)
    return info


def _decode_audio_mono_16k(path: Path) -> np.ndarray:
    if path.suffix.lower() in {".wav", ".flac", ".ogg"}:
        try:
            samples, _sr = sf.read(str(path), dtype="float32", always_2d=True)
            return np.mean(samples, axis=1)
        except Exception:
            pass

    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(proc.stdout, dtype=np.float32)


def compute_waveform_peaks(path: Path, bars: int = 96) -> list[float]:
    """Compute real normalized amplitude envelope peaks from an audio file."""
    path = path.resolve()
    if not path.exists():
        return [0.08] * bars

    mtime = path.stat().st_mtime_ns
    cache_key = (str(path), mtime, bars)
    with _CACHE_LOCK:
        cached = _WAVEFORM_CACHE.get(cache_key)
    if cached is not None:
        return list(cached)

    mono = _decode_audio_mono_16k(path)
    if mono.size == 0:
        return [0.06] * bars

    mono = np.abs(np.nan_to_num(mono, nan=0.0, posinf=0.0, neginf=0.0))
    edges = np.linspace(0, mono.size, bars + 1, dtype=int)
    raw_levels = np.zeros(bars, dtype=np.float32)

    for idx in range(bars):
        lo, hi = int(edges[idx]), int(edges[idx + 1])
        if hi <= lo:
            hi = min(mono.size, lo + 1)
        bucket = mono[lo:hi]
        if bucket.size:
            rms = float(np.sqrt(np.mean(bucket * bucket)))
            peak = float(np.max(bucket))
            raw_levels[idx] = 0.55 * rms + 0.45 * peak

    global_max = float(np.max(raw_levels)) if raw_levels.size else 0.0
    if global_max > 1e-5:
        norm = np.clip(raw_levels / global_max, 0.04, 1.0)
    else:
        norm = np.full(bars, 0.04, dtype=np.float32)

    peaks = [round(float(v), 3) for v in norm]
    with _CACHE_LOCK:
        _WAVEFORM_CACHE[cache_key] = list(peaks)
    return peaks


def extract_audio_wav(source_video: Path, dest_wav: Path) -> bool:
    """Extract clean 48kHz stereo WAV from a video stream if it contains audio."""
    if dest_wav.exists() and dest_wav.stat().st_mtime_ns >= source_video.stat().st_mtime_ns:
        return True
    info = probe_media(source_video)
    if not info.get("has_audio"):
        return False

    dest_wav.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(source_video),
            "-vn",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest_wav),
        ],
        capture_output=True,
        check=False,
    )
    return proc.returncode == 0 and dest_wav.exists()


def find_foley_audio_stem(
    project_id: int,
    generated_video_path: Optional[Path],
) -> Optional[Path]:
    """Locate FoleyCrafter's raw .wav alongside the generated video, or extract from output video."""
    if generated_video_path and generated_video_path.exists():
        # FoleyCrafter writes <job_id>/video/mimic_<job_id>.mp4 alongside <job_id>/audio/mimic_<job_id>.wav
        candidate_wav = generated_video_path.parent.parent / "audio" / f"{generated_video_path.stem}.wav"
        if candidate_wav.exists() and _is_within(candidate_wav, OUTPUT_ROOT):
            return candidate_wav

        audio_dir = generated_video_path.parent.parent / "audio"
        if audio_dir.exists() and _is_within(audio_dir, OUTPUT_ROOT):
            wavs = sorted(audio_dir.glob("*.wav"))
            if wavs:
                return wavs[0]

        extracted = STEMS_ROOT / f"p{project_id}" / "foley.wav"
        if extract_audio_wav(generated_video_path, extracted):
            return extracted
    return None


def scan_sound_library() -> list[dict[str, Any]]:
    """Scan backend/sound_library across all 8 Studio categories returning real metadata & waveforms."""
    categories_out: list[dict[str, Any]] = []
    for display_name, folder_name in SOUND_CATEGORIES:
        folder = (SOUND_LIBRARY_DIR / folder_name).resolve()
        items: list[dict[str, Any]] = []
        if folder.exists() and folder.is_dir():
            for fpath in sorted(folder.iterdir()):
                if not fpath.is_file() or fpath.suffix.lower() not in AUDIO_EXTENSIONS:
                    continue
                rel = fpath.relative_to(SOUND_LIBRARY_DIR).as_posix()
                info = probe_media(fpath)
                clean_label = (
                    fpath.stem.replace("-", " ").replace("_", " ").strip()
                )
                items.append(
                    {
                        "id": f"lib:{rel}",
                        "name": clean_label,
                        "filename": fpath.name,
                        "category": display_name,
                        "duration": round(float(info.get("duration") or 0.0), 2),
                        "audio_url": f"/sound-library/{rel}",
                        "peaks": compute_waveform_peaks(fpath, bars=40),
                    }
                )

        categories_out.append(
            {
                "name": display_name,
                "folder": folder_name,
                "assets_available": len(items) > 0,
                "note": "" if items else f"No audio assets in backend/sound_library/{folder_name} yet.",
                "items": items,
            }
        )
    return categories_out


def _measure_clip_peak(path: Path, trim_start: float, trim_end: float) -> float:
    mono = _decode_audio_mono_16k(path)
    if mono.size == 0:
        return 0.0
    s0 = max(0, min(mono.size, int(trim_start * 16000)))
    s1 = max(s0 + 1, min(mono.size, int(trim_end * 16000)))
    seg = mono[s0:s1]
    if seg.size == 0:
        return 0.0
    return float(np.max(np.abs(seg)))


def mix_and_render_video(
    base_video_path: Path,
    dest_video_path: Path,
    tracks: list[dict[str, Any]],
    master_settings: dict[str, Any],
) -> dict[str, Any]:
    """
    Use FFmpeg filter_complex to trim, fade, normalize, delay, adjust gain,
    and mix all active Studio audio tracks with the video stream cleanly.
    """
    t0 = time.perf_counter()
    if not base_video_path.exists():
        raise FileNotFoundError(f"Base video file not found: {base_video_path}")

    video_info = probe_media(base_video_path)
    video_duration = float(video_info.get("duration") or 8.0)
    if video_duration <= 0.1:
        video_duration = 8.0

    master_vol = max(0.0, min(1.5, float(master_settings.get("masterVolume", 100)) / 100.0))

    audible_clips: list[dict[str, Any]] = []
    for track in tracks or []:
        if track.get("visible", True) is False or track.get("muted", False):
            continue
        track_vol = max(0.0, min(1.5, float(track.get("volume", 100)) / 100.0))
        if track_vol <= 0.0:
            continue

        for clip in track.get("clips") or []:
            if clip.get("muted", False):
                continue
            clip_vol = max(0.0, min(1.5, float(clip.get("volume", 100)) / 100.0))
            if clip_vol <= 0.0:
                continue

            src_path = resolve_media_url_to_path(clip.get("audioUrl") or clip.get("audio_url"))
            if not src_path:
                continue

            src_info = probe_media(src_path)
            if not src_info.get("has_audio"):
                continue
            src_dur = float(src_info.get("duration") or 0.0)
            if src_dur <= 0.05:
                continue

            trim_start = max(0.0, min(src_dur - 0.05, float(clip.get("trimStart", 0.0))))
            raw_end = clip.get("trimEnd")
            trim_end = src_dur if raw_end is None else min(src_dur, float(raw_end))
            trim_end = max(trim_start + 0.05, trim_end)
            clip_dur = trim_end - trim_start

            start_time = max(0.0, float(clip.get("startTime", 0.0)))
            if start_time >= video_duration:
                continue

            gain = master_vol * track_vol * clip_vol
            if clip.get("normalize", False):
                peak = _measure_clip_peak(src_path, trim_start, trim_end)
                if peak > 0.005:
                    gain *= min(4.0, 0.85 / peak)

            fade_in = bool(clip.get("fadeIn", False))
            fade_out = bool(clip.get("fadeOut", False))
            fade_in_dur = float(clip.get("fadeInDuration", 0.5)) if fade_in else 0.0
            fade_out_dur = float(clip.get("fadeOutDuration", 0.5)) if fade_out else 0.0
            fade_in_dur = min(fade_in_dur, clip_dur * 0.4) if fade_in else 0.0
            fade_out_dur = min(fade_out_dur, clip_dur * 0.4) if fade_out else 0.0

            audible_clips.append(
                {
                    "path": src_path,
                    "trim_start": trim_start,
                    "trim_end": trim_end,
                    "clip_dur": clip_dur,
                    "start_time": start_time,
                    "gain": gain,
                    "fade_in_dur": fade_in_dur,
                    "fade_out_dur": fade_out_dur,
                }
            )

    dest_video_path.parent.mkdir(parents=True, exist_ok=True)

    cmd: list[str] = ["ffmpeg", "-y", "-v", "error", "-i", str(base_video_path)]
    filter_parts: list[str] = []
    mix_labels: list[str] = []

    for idx, item in enumerate(audible_clips, start=1):
        cmd.extend(["-i", str(item["path"])])
        chain = [
            f"[{idx}:a]atrim=start={item['trim_start']:.3f}:end={item['trim_end']:.3f}",
            "asetpts=PTS-STARTPTS",
            "aresample=48000",
            "aformat=sample_fmts=fltp:channel_layouts=stereo",
        ]
        if item["fade_in_dur"] > 0.02:
            chain.append(f"afade=t=in:st=0:d={item['fade_in_dur']:.3f}")
        if item["fade_out_dur"] > 0.02:
            fade_out_st = max(0.0, item["clip_dur"] - item["fade_out_dur"])
            chain.append(f"afade=t=out:st={fade_out_st:.3f}:d={item['fade_out_dur']:.3f}")
        chain.append(f"volume={item['gain']:.4f}")
        delay_ms = int(round(item["start_time"] * 1000.0))
        if delay_ms > 0:
            chain.append(f"adelay={delay_ms}|{delay_ms}")
        chain.append(f"apad=whole_dur={video_duration:.3f}")
        chain.append(f"atrim=0:{video_duration:.3f}")
        out_label = f"[s{idx}]"
        filter_parts.append(",".join(chain) + out_label)
        mix_labels.append(out_label)

    if not mix_labels:
        filter_parts.append(f"anullsrc=r=48000:cl=stereo:d={video_duration:.3f}[aout]")
    elif len(mix_labels) == 1:
        filter_parts.append(f"{mix_labels[0]}alimiter=limit=0.95[aout]")
    else:
        joined = "".join(mix_labels)
        filter_parts.append(
            f"{joined}amix=inputs={len(mix_labels)}:duration=longest:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]"
        )

    filter_complex = ";".join(filter_parts)
    can_copy_video = (
        base_video_path.suffix.lower() in {".mp4", ".mov"}
        and (video_info.get("video_codec") or "").lower() in {"h264", "hevc", "avc1"}
    )

    video_codec_args = (
        ["-c:v", "copy"]
        if can_copy_video
        else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    )

    full_cmd = (
        cmd
        + [
            "-filter_complex",
            filter_complex,
            "-map",
            "0:v:0",
            "-map",
            "[aout]",
        ]
        + video_codec_args
        + [
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-shortest",
            "-movflags",
            "+faststart",
            str(dest_video_path),
        ]
    )

    proc = subprocess.run(full_cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 and can_copy_video:
        # Retry safely with libx264 re-encode if container stream copy rejected audio muxing
        retry_cmd = (
            cmd
            + [
                "-filter_complex",
                filter_complex,
                "-map",
                "0:v:0",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-shortest",
                "-movflags",
                "+faststart",
                str(dest_video_path),
            ]
        )
        proc = subprocess.run(retry_cmd, capture_output=True, text=True, check=False)

    if proc.returncode != 0 or not dest_video_path.exists():
        err_msg = (proc.stderr or "FFmpeg mix failed.").strip()
        raise RuntimeError(err_msg)

    out_info = probe_media(dest_video_path)
    return {
        "output_path": dest_video_path,
        "duration_seconds": float(out_info.get("duration") or video_duration),
        "file_size_bytes": dest_video_path.stat().st_size,
        "render_seconds": round(time.perf_counter() - t0, 2),
    }
