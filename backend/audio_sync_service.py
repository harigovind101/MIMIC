"""
Stage 4 Timestamp-Accurate Audio Synchronization & Multi-Event Mixer for MIMIC.

Uses FFprobe + FFmpeg to:
1. Measure original video FPS, resolution, duration, video codec, and whether
   the original audio stream contains meaningful sound (vs dead silence).
2. Assemble multiple discrete & continuous Foley event stems onto an exact
   timeline using `atrim`, `asetpts`, `aresample=48000`, `afade`, `volume`,
   `adelay`, and `amix=normalize=0` + `alimiter=limit=0.95`.
3. Optionally preserve and balance original video audio without clipping.
4. Mux final audio + original video stream (`-c:v copy` for H.264) while
   preserving exact duration and validating output audio/video telemetry.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf


FFMPEG_BIN = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE_BIN = shutil.which("ffprobe") or "ffprobe"
TARGET_SAMPLE_RATE = 48000


def _parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d > 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return float(rate_str)
    except ValueError:
        return 0.0


def _detect_volume_db(media_path: Path, is_video_audio: bool = False) -> tuple[float | None, float | None]:
    """Run FFmpeg `volumedetect` filter to measure real mean & max dBFS."""
    cmd = [FFMPEG_BIN, "-hide_banner", "-nostats", "-i", str(media_path)]
    if is_video_audio:
        cmd += ["-vn"]
    cmd += ["-af", "volumedetect", "-f", "null", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=35)
    except Exception:
        return None, None

    stderr = proc.stderr or ""
    mean_m = re.search(r"mean_volume:\s*(-?[\d\.]+|-inf)\s*dB", stderr)
    max_m = re.search(r"max_volume:\s*(-?[\d\.]+|-inf)\s*dB", stderr)

    def _to_float(m: re.Match | None) -> float | None:
        if not m:
            return None
        val = m.group(1)
        if val == "-inf":
            return -91.0
        try:
            return float(val)
        except ValueError:
            return None

    return _to_float(mean_m), _to_float(max_m)


def probe_video_and_audio(video_path: Path | str) -> dict[str, Any]:
    """Probe video stream geometry, FPS, duration, and original audio content."""
    video_path = Path(video_path)
    cmd = [
        FFPROBE_BIN,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=25)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {video_path}: {proc.stderr.strip()}")

    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream:
        raise RuntimeError(f"No video stream found in {video_path}")

    fmt_dur = float(fmt.get("duration") or 0.0)
    v_dur = float(v_stream.get("duration") or 0.0)
    duration = max(0.1, v_dur if v_dur > 0 else fmt_dur)

    fps = _parse_fps(v_stream.get("avg_frame_rate")) or _parse_fps(v_stream.get("r_frame_rate")) or 30.0
    width = int(v_stream.get("width") or 0)
    height = int(v_stream.get("height") or 0)
    v_codec = str(v_stream.get("codec_name") or "").lower()

    has_audio = a_stream is not None
    orig_mean_db: float | None = None
    orig_max_db: float | None = None
    orig_meaningful = False
    if has_audio:
        orig_mean_db, orig_max_db = _detect_volume_db(video_path, is_video_audio=True)
        orig_meaningful = orig_max_db is not None and orig_max_db > -48.0

    return {
        "duration": round(duration, 4),
        "fps": round(fps, 3),
        "width": width,
        "height": height,
        "video_codec": v_codec,
        "has_audio_stream": has_audio,
        "orig_audio_codec": str(a_stream.get("codec_name") or "") if a_stream else None,
        "orig_sample_rate": int(a_stream.get("sample_rate") or 0) if a_stream else None,
        "orig_mean_volume_db": orig_mean_db,
        "orig_max_volume_db": orig_max_db,
        "orig_audio_meaningful": orig_meaningful,
    }


def compute_waveform_peaks(arr: np.ndarray, bars: int = 72) -> list[float]:
    """Extract normalized display waveform bars (0.05..1.0) directly from PCM audio."""
    if arr.size == 0 or bars <= 0:
        return []
    mono = np.mean(np.abs(arr), axis=1) if arr.ndim > 1 else np.abs(arr)
    chunks = np.array_split(mono, bars)
    raw = np.array([float(np.max(c)) if c.size else 0.0 for c in chunks], dtype=np.float32)
    peak_max = float(np.max(raw)) if raw.size else 0.0
    if peak_max <= 1e-5:
        return [0.05 for _ in range(bars)]
    norm = raw / peak_max
    return [round(float(max(0.05, min(1.0, v))), 3) for v in norm]


def measure_audio_file(audio_path: Path | str) -> dict[str, Any]:
    """Validate readability, duration, peak amplitude, RMS, and silence status of an audio file."""
    p = Path(audio_path)
    if not p.exists() or p.stat().st_size == 0:
        return {
            "valid": False,
            "duration": 0.0,
            "sample_rate": 0,
            "channels": 0,
            "peak_amp": 0.0,
            "rms_amp": 0.0,
            "max_volume_db": -91.0,
            "mean_volume_db": -91.0,
            "is_silent": True,
            "error": "missing_or_empty_file",
        }
    try:
        arr, sr = sf.read(str(p), always_2d=False, dtype="float32")
    except Exception as exc:
        return {
            "valid": False,
            "duration": 0.0,
            "sample_rate": 0,
            "channels": 0,
            "peak_amp": 0.0,
            "rms_amp": 0.0,
            "max_volume_db": -91.0,
            "mean_volume_db": -91.0,
            "is_silent": True,
            "error": str(exc),
        }

    if arr.size == 0 or sr <= 0:
        return {
            "valid": False,
            "duration": 0.0,
            "sample_rate": int(sr),
            "channels": 0,
            "peak_amp": 0.0,
            "rms_amp": 0.0,
            "max_volume_db": -91.0,
            "mean_volume_db": -91.0,
            "is_silent": True,
            "error": "empty_samples",
        }

    n_samples = arr.shape[0]
    channels = 1 if arr.ndim == 1 else int(arr.shape[1])
    dur = float(n_samples) / float(sr)
    peak = float(np.max(np.abs(arr)))
    rms = float(np.sqrt(np.mean(np.square(arr))))
    max_db = round(20.0 * float(np.log10(max(peak, 1e-5))), 2)
    mean_db = round(20.0 * float(np.log10(max(rms, 1e-5))), 2)
    crest_db = round(max_db - mean_db, 2)
    mono = np.mean(arr, axis=1) if arr.ndim > 1 else arr
    clip_pct = round(100.0 * float(np.mean(np.abs(mono) >= 0.99)), 3)
    is_silent = peak < 0.0025 or max_db <= -52.0
    excessively_loud = clip_pct > 2.0 or max_db > -0.1
    quality_ok = (not is_silent) and (not excessively_loud)

    return {
        "valid": True,
        "duration": round(dur, 4),
        "sample_rate": int(sr),
        "channels": channels,
        "peak_amp": round(peak, 4),
        "rms_amp": round(rms, 4),
        "max_volume_db": max_db,
        "mean_volume_db": mean_db,
        "crest_db": crest_db,
        "clip_pct": clip_pct,
        "is_silent": is_silent,
        "excessively_loud": excessively_loud,
        "quality_ok": quality_ok,
        "peaks": compute_waveform_peaks(arr, bars=72),
        "error": None,
    }


def assemble_synced_video(
    video_path: Path | str,
    output_dir: Path | str,
    stem: str,
    events: list[dict[str, Any]],
    preserve_original_audio: bool = True,
) -> dict[str, Any]:
    """
    Synchronize generated event audio stems + optional original video audio using FFmpeg,
    then mux losslessly (`-c:v copy` for H.264) preserving exact video timing and quality.
    """
    video_path = Path(video_path)
    output_dir = Path(output_dir)
    audio_dir = output_dir / "audio"
    video_dir = output_dir / "video"
    audio_dir.mkdir(parents=True, exist_ok=True)
    video_dir.mkdir(parents=True, exist_ok=True)

    probe = probe_video_and_audio(video_path)
    video_dur = float(probe["duration"])

    mixed_wav_path = audio_dir / f"{stem}.wav"
    out_mp4_path = video_dir / f"{stem}.mp4"

    include_original = bool(preserve_original_audio and probe["has_audio_stream"] and probe["orig_audio_meaningful"])

    # Collect valid audio inputs cleanly without creating duplicate FFmpeg inputs for reused WAVs
    unique_files: list[Path] = []
    file_to_input_idx: dict[str, int] = {}
    file_stats: dict[str, dict[str, Any]] = {}

    prepared_events: list[dict[str, Any]] = []
    for evt in events:
        evt_copy = dict(evt)
        if not evt_copy.get("requires_generation", True):
            evt_copy["sync_status"] = evt_copy.get("sync_status") or "skipped_low_confidence_uncertain"
            prepared_events.append(evt_copy)
            continue
        ref = evt_copy.get("audio_ref")
        if not ref:
            evt_copy["sync_status"] = "skipped_no_audio"
            prepared_events.append(evt_copy)
            continue

        ref_path = Path(ref)
        ref_key = str(ref_path.resolve())
        if ref_key not in file_stats:
            stats = measure_audio_file(ref_path)
            file_stats[ref_key] = stats
            if stats["valid"]:
                file_to_input_idx[ref_key] = 1 + len(unique_files)
                unique_files.append(ref_path)
        else:
            stats = file_stats[ref_key]

        if not stats["valid"]:
            evt_copy["sync_status"] = f"skipped_invalid_audio:{stats['error']}"
            prepared_events.append(evt_copy)
            continue

        s_t = max(0.0, min(video_dur - 0.05, float(evt_copy.get("start_time", 0.0))))
        e_t = max(s_t + 0.05, min(video_dur, float(evt_copy.get("end_time", video_dur))))
        target_dur = max(0.08, e_t - s_t)
        offset = max(0.0, float(evt_copy.get("audio_offset", 0.0)))
        avail_dur = max(0.0, float(stats["duration"]) - offset)
        if avail_dur < 0.06:
            offset = 0.0
            avail_dur = float(stats["duration"])

        trim_dur = min(target_dur, avail_dur)
        if trim_dur < 0.06:
            evt_copy["sync_status"] = "skipped_too_short"
            prepared_events.append(evt_copy)
            continue

        evt_copy["_input_idx"] = file_to_input_idx[ref_key]
        evt_copy["_offset"] = offset
        evt_copy["_trim_dur"] = trim_dur
        evt_copy["_place_start"] = s_t
        evt_copy["_place_end"] = s_t + trim_dur
        evt_copy["audio_metrics"] = stats
        prepared_events.append(evt_copy)

    active_inputs = [e for e in prepared_events if "_input_idx" in e]
    # Balance gains cleanly when ambience + foreground + original audio overlap
    has_amb = any(e.get("role") == "ambience" for e in active_inputs)
    has_fg = any(e.get("role") != "ambience" for e in active_inputs)

    filter_parts: list[str] = [
        f"anullsrc=channel_layout=stereo:sample_rate={TARGET_SAMPLE_RATE},atrim=0:{video_dur:.4f},asetpts=PTS-STARTPTS[base]"
    ]
    mix_labels: list[str] = ["[base]"]

    # Safely split FFmpeg input streams referenced by >1 reused events
    input_use_counts: dict[int, int] = {}
    for evt in active_inputs:
        in_idx = evt["_input_idx"]
        input_use_counts[in_idx] = input_use_counts.get(in_idx, 0) + 1
    input_split_cursors: dict[int, int] = {}
    for in_idx, cnt in sorted(input_use_counts.items()):
        if cnt > 1:
            split_lbls = "".join(f"[in{in_idx}s{k}]" for k in range(cnt))
            filter_parts.append(f"[{in_idx}:a]asplit={cnt}{split_lbls}")
            input_split_cursors[in_idx] = 0

    if include_original:
        orig_gain = 0.65 if active_inputs else 1.0
        filter_parts.append(
            f"[0:a]aresample={TARGET_SAMPLE_RATE}:async=1,aformat=channel_layouts=stereo,"
            f"atrim=0:{video_dur:.4f},asetpts=PTS-STARTPTS,volume={orig_gain:.3f}[orig]"
        )
        mix_labels.append("[orig]")

    for idx, evt in enumerate(active_inputs):
        in_idx = evt["_input_idx"]
        if in_idx in input_split_cursors:
            k = input_split_cursors[in_idx]
            input_split_cursors[in_idx] = k + 1
            src_pad = f"[in{in_idx}s{k}]"
        else:
            src_pad = f"[{in_idx}:a]"
        off = evt["_offset"]
        tdur = evt["_trim_dur"]
        place_t = evt["_place_start"]
        delay_ms = int(round(place_t * 1000.0))

        raw_gain = float(evt.get("gain", 0.90))
        if has_amb and has_fg and evt.get("role") == "ambience":
            gain = min(raw_gain, 0.40)
        elif evt.get("role") == "ambience":
            gain = min(raw_gain, 0.78)
        else:
            gain = raw_gain

        if include_original:
            gain *= 0.85

        # Safe anti-click fades within segment boundaries
        is_cont = evt.get("event_mode") == "continuous" or evt.get("role") == "ambience"
        fade_in = min(tdur * 0.25, 0.25 if is_cont else 0.035)
        fade_out = min(tdur * 0.35, 0.35 if is_cont else 0.14)
        fade_out_st = max(0.0, tdur - fade_out)

        chain = (
            f"{src_pad}aresample={TARGET_SAMPLE_RATE}:async=1,aformat=channel_layouts=stereo,"
            f"atrim=start={off:.4f}:end={off + tdur:.4f},asetpts=PTS-STARTPTS,"
            f"volume={gain:.3f},"
            f"afade=t=in:st=0:d={fade_in:.4f},"
            f"afade=t=out:st={fade_out_st:.4f}:d={fade_out:.4f}"
        )
        if delay_ms > 0:
            chain += f",adelay={delay_ms}|{delay_ms}"
        lbl = f"[ev{idx}]"
        chain += lbl
        filter_parts.append(chain)
        mix_labels.append(lbl)
        evt["sync_status"] = "synced"
        evt["applied_gain"] = round(gain, 3)

    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
        f"atrim=0:{video_dur:.4f},asetpts=PTS-STARTPTS,"
        f"alimiter=limit=0.92:attack=1.5:release=40:level=disabled[aout]"
    )
    filter_complex = ";".join(filter_parts)

    mix_cmd = [FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_path)]
    for fpath in unique_files:
        mix_cmd += ["-i", str(fpath)]
    mix_cmd += [
        "-filter_complex",
        filter_complex,
        "-map",
        "[aout]",
        "-c:a",
        "pcm_s16le",
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "-ac",
        "2",
        str(mixed_wav_path),
    ]
    mix_proc = subprocess.run(mix_cmd, capture_output=True, text=True, errors="replace", timeout=90)
    if mix_proc.returncode != 0 or not mixed_wav_path.exists():
        raise RuntimeError(f"FFmpeg audio assembly failed: {mix_proc.stderr.strip()}")

    mixed_stats = measure_audio_file(mixed_wav_path)

    # Preserve original H.264 stream losslessly with exact timing
    v_copy_ok = probe["video_codec"] in ("h264", "avc1")
    mux_cmd = [
        FFMPEG_BIN,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-i",
        str(mixed_wav_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy" if v_copy_ok else "libx264",
    ]
    if not v_copy_ok:
        mux_cmd += ["-pix_fmt", "yuv420p", "-crf", "18", "-preset", "fast"]
    mux_cmd += [
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        "-shortest",
        str(out_mp4_path),
    ]
    mux_proc = subprocess.run(mux_cmd, capture_output=True, text=True, errors="replace", timeout=90)
    if mux_proc.returncode != 0 or not out_mp4_path.exists():
        raise RuntimeError(f"FFmpeg video muxing failed: {mux_proc.stderr.strip()}")

    out_probe = probe_video_and_audio(out_mp4_path)
    dur_delta_ms = round((float(out_probe["duration"]) - video_dur) * 1000.0, 2)

    cleaned_events: list[dict[str, Any]] = []
    for e in prepared_events:
        cleaned = {k: v for k, v in e.items() if not k.startswith("_")}
        cleaned_events.append(cleaned)

    sync_metadata = {
        "input_duration": round(video_dur, 4),
        "output_duration": round(float(out_probe["duration"]), 4),
        "duration_delta_ms": dur_delta_ms,
        "input_fps": probe["fps"],
        "output_fps": out_probe["fps"],
        "fps_preserved": abs(float(out_probe["fps"]) - float(probe["fps"])) < 0.05,
        "resolution": f"{out_probe['width']}x{out_probe['height']}",
        "video_codec_copied": v_copy_ok,
        "original_audio_detected": probe["has_audio_stream"],
        "original_audio_meaningful": probe["orig_audio_meaningful"],
        "original_audio_max_db": probe["orig_max_volume_db"],
        "original_audio_preserved": include_original,
        "mixed_audio_stats": mixed_stats,
        "output_has_audio": out_probe["has_audio_stream"],
        "output_max_volume_db": out_probe["orig_max_volume_db"],
        "output_mean_volume_db": out_probe["orig_mean_volume_db"],
        "quality_validation_passed": bool(mixed_stats.get("quality_ok", False)),
        "events_synced": sum(1 for e in cleaned_events if e.get("sync_status") == "synced"),
        "events_total": len(cleaned_events),
    }

    return {
        "output_video_path": out_mp4_path,
        "mixed_audio_path": mixed_wav_path,
        "event_timeline": cleaned_events,
        "sync_metadata": sync_metadata,
    }
