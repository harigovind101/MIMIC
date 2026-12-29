"""
Persistent warm worker running in the FoleyCrafter conda environment.
Keeps Auffusion UNet, ControlNet, Text Encoder, VAE, HiFi-GAN Vocoder, CLIP Vision,
and VideoOnsetNet ready while managing 6GB VRAM cleanly, decoding frames sequentially
without seek jitter, detecting physical impacts/cadence, and aligning audio 1:1.
"""

import json
import os.path as osp
import subprocess
import sys
import time
import traceback
from pathlib import Path

FOLEYCRAFTER_ROOT = Path(__file__).resolve().parent.parent / "FoleyCrafter"
if str(FOLEYCRAFTER_ROOT) not in sys.path:
    sys.path.insert(0, str(FOLEYCRAFTER_ROOT))

import cv2
import numpy as np
import soundfile as sf
import torch
import torchvision
from diffusers import DDIMScheduler
from transformers import CLIPImageProcessor, CLIPVisionModelWithProjection

from foleycrafter.models.onset import torch_utils
from foleycrafter.models.time_detector.model import VideoOnsetNet
from foleycrafter.pipelines.auffusion_pipeline import Generator, denormalize_spectrogram
from foleycrafter.utils.util import build_foleycrafter

MODEL_CHECKPOINTS = Path(r"D:\MIMIC_Models\checkpoints")
PRETRAIN_MODEL = Path(r"D:\MIMIC_Models\auffusion")
IP_ADAPTER_ROOT = Path(r"D:\MIMIC_Models\IP-Adapter")

VISION_TRANSFORM = torchvision.transforms.Compose(
    [
        torchvision.transforms.Resize((128, 128)),
        torchvision.transforms.CenterCrop((112, 112)),
        torchvision.transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ]
)


def log(msg: str) -> None:
    print(f"[foley_worker] {msg}", file=sys.stderr, flush=True)


def load_models():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32

    log(f"Loading FoleyCrafter models on {device} ({dtype})...")

    pipe = build_foleycrafter(str(PRETRAIN_MODEL))
    temporal_ckpt = torch.load(
        osp.join(str(MODEL_CHECKPOINTS), "temporal_adapter.ckpt"),
        map_location="cpu",
        mmap=True,
        weights_only=True,
    )
    if "state_dict" in temporal_ckpt:
        temporal_ckpt = temporal_ckpt["state_dict"]
    state_dict = {
        (k[len("module.") :] if k.startswith("module.") else k): v
        for k, v in temporal_ckpt.items()
    }
    pipe.controlnet.load_state_dict(state_dict, strict=False)

    pipe.load_ip_adapter(
        osp.join(str(MODEL_CHECKPOINTS), "semantic"),
        subfolder="",
        weight_name="semantic_adapter.bin",
        image_encoder_folder=None,
    )
    pipe.set_ip_adapter_scale(1.0)
    pipe.scheduler = DDIMScheduler.from_config(pipe.scheduler.config)
    pipe.to(device, dtype=dtype)
    if device == "cuda":
        # Keep VAE in float32 to prevent fp16 decode overflow
        pipe.vae.to(dtype=torch.float32)
    pipe.set_progress_bar_config(disable=True)

    # Keep vocoder, time_detector, and image_encoder in CPU RAM at rest so 6GB GPUs
    # keep >2 GB headroom during diffusion; image_encoder swaps to CUDA briefly when encoding.
    vocoder = Generator.from_pretrained(str(MODEL_CHECKPOINTS), subfolder="vocoder").to("cpu").eval()

    time_detector = VideoOnsetNet(False)
    time_detector, _ = torch_utils.load_model(
        osp.join(str(MODEL_CHECKPOINTS), "timestamp_detector.pth.tar"),
        time_detector,
        device="cpu",
        strict=True,
    )
    time_detector = time_detector.to("cpu").eval()

    image_processor = CLIPImageProcessor()
    image_encoder = CLIPVisionModelWithProjection.from_pretrained(
        str(IP_ADAPTER_ROOT), subfolder="models/image_encoder"
    ).to("cpu", dtype=dtype).eval()

    if device == "cuda":
        torch.cuda.empty_cache()
        free_mb = torch.cuda.mem_get_info()[0] // (1024 * 1024)
        log(f"Models warm and ready (CUDA headroom: {free_mb} MiB).")
    else:
        log("Models warm and ready (CPU).")

    return {
        "device": device,
        "dtype": dtype,
        "pipe": pipe,
        "vocoder": vocoder,
        "time_detector": time_detector,
        "image_processor": image_processor,
        "image_encoder": image_encoder,
    }


def load_video_timeline(video_path: str, target_fps: float = 15.0):
    """
    Decode video sequentially in a single pass tracking frame timestamps cleanly
    (immune to H.264 B-frame seeking drift), returning compact 224x224 RGB frames
    at ~15fps alongside exact timestamps (seconds) and true total duration.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {video_path}")

    nominal_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if nominal_fps <= 1.0 or nominal_fps > 240.0:
        nominal_fps = 30.0

    raw_frames = []
    raw_times = []
    idx = 0
    last_pts = -1.0

    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        pts_ms = float(cap.get(cv2.CAP_PROP_POS_MSEC))
        pts = pts_ms / 1000.0 if pts_ms >= 0.0 else (idx / nominal_fps)
        # Ensure monotonic fallback if container reports 0/duplicate PTS
        if idx > 0 and pts <= last_pts + 1e-4:
            pts = idx / nominal_fps
        last_pts = pts
        raw_frames.append(cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), (224, 224)))
        raw_times.append(pts)
        idx += 1

    cap.release()
    if not raw_frames:
        raise RuntimeError("Video contains no readable frames.")

    total_duration = max(0.5, idx / nominal_fps, raw_times[-1] + (1.0 / nominal_fps))
    n_target = max(6, int(round(total_duration * target_fps)))
    target_times = np.linspace(0.0, total_duration - (0.5 / nominal_fps), n_target)

    raw_times_arr = np.array(raw_times, dtype=np.float64)
    sampled_indices = np.searchsorted(raw_times_arr, target_times, side="right") - 1
    sampled_indices = np.clip(sampled_indices, 0, len(raw_frames) - 1)

    timeline_frames = np.stack([raw_frames[int(i)] for i in sampled_indices])
    timeline_times = target_times
    return timeline_frames, timeline_times, float(total_duration)


def slice_window_frames(
    timeline_frames: np.ndarray,
    timeline_times: np.ndarray,
    t_start: float,
    t_end: float,
):
    """Extract chunk frames within [t_start, t_end] capped to 150 frames for FoleyCrafter."""
    mask = (timeline_times >= t_start - 1e-4) & (timeline_times <= t_end + 1e-4)
    idxs = np.where(mask)[0]
    if len(idxs) < 4:
        center = 0.5 * (t_start + t_end)
        nearest = int(np.argmin(np.abs(timeline_times - center)))
        lo = max(0, nearest - 4)
        hi = min(len(timeline_frames), lo + 8)
        idxs = np.arange(lo, hi)

    if len(idxs) > 150:
        idxs = idxs[np.linspace(0, len(idxs) - 1, 150, dtype=int)]

    frames = timeline_frames[idxs]
    local_times = timeline_times[idxs] - t_start
    chunk_dur = max(0.5, float(t_end - t_start))
    return frames, local_times, chunk_dur


def probe_video_codec(video_path: str) -> str:
    try:
        res = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "default=nw=1:nk=1",
                video_path,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return res.stdout.strip().lower()
    except Exception:
        return ""


def mux_audio_video(video_path: str, wav_path: str, output_mp4: str, final_duration: float):
    codec = probe_video_codec(video_path)
    video_args = (
        ["-c:v", "copy"]
        if codec == "h264"
        else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p"]
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        video_path,
        "-i",
        wav_path,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-t",
        f"{final_duration:.3f}",
        *video_args,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        output_mp4,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg mux failed: {res.stderr[-400:]}")


def _local_peaks(signal: np.ndarray, min_val: float, min_dist: int, min_prom: float = 0.0) -> list[int]:
    """Return sorted local maxima indices satisfying height, prominence, and spacing."""
    n = len(signal)
    if n < 3:
        return []

    candidates = []
    for i in range(1, n - 1):
        val = float(signal[i])
        if val < min_val:
            continue
        if val >= float(signal[i - 1]) and val >= float(signal[i + 1]) and (
            val > float(signal[i - 1]) or val > float(signal[i + 1])
        ):
            left_min = float(np.min(signal[max(0, i - 4) : i]))
            right_min = float(np.min(signal[i + 1 : min(n, i + 5)]))
            prom = val - max(left_min, right_min)
            if prom >= min_prom:
                candidates.append((val, i))

    # Greedy NMS by peak strength
    candidates.sort(key=lambda x: -x[0])
    chosen = []
    for _val, idx in candidates:
        if all(abs(idx - c) >= min_dist for c in chosen):
            chosen.append(idx)
    chosen.sort()
    return chosen


def detect_chunk_events(
    frames: np.ndarray,
    local_times: np.ndarray,
    preds: np.ndarray,
    event_mode: str,
    action_hint: str,
):
    """
    Combine VideoOnsetNet with foreground bounce physics / lower-frame footstep cadence
    to produce precise visual event timestamps, relative physical intensities, and stillness gates.
    """
    n = len(frames)
    grays = np.array(
        [cv2.cvtColor(cv2.resize(f, (112, 112)), cv2.COLOR_RGB2GRAY) for f in frames],
        dtype=np.float32,
    )

    diffs = np.zeros(n, dtype=np.float32)
    bot_diffs = np.zeros(n, dtype=np.float32)
    if n > 1:
        delta = np.abs(grays[1:] - grays[:-1])
        diffs[1:] = np.mean(delta, axis=(1, 2))
        bot_diffs[1:] = np.mean(delta[:, 56:, :], axis=(1, 2))
        diffs[0] = diffs[1]
        bot_diffs[0] = bot_diffs[1]

    still_floor = 0.14
    max_diff = float(diffs.max()) if n else 0.0
    mean_diff = float(diffs.mean()) if n else 0.0
    active_motion = diffs >= still_floor

    if max_diff < still_floor:
        return [], [], np.zeros(n, dtype=bool), diffs

    if event_mode == "continuous":
        active = (diffs >= still_floor) | ((preds >= 0.42) & (diffs >= 0.08))
        event_times = local_times[active].tolist()
        strengths = [1.0] * len(event_times)
        return event_times, strengths, active, diffs

    # 1. Track localized foreground object trajectory (exact bottom extremum for bounces/drops)
    bounce_idxs: list[int] = []
    bounce_strengths: list[float] = []
    if mean_diff < 8.0:  # Stable or semi-stable background
        bg = np.median(grays, axis=0)
        fg_masks = np.abs(grays - bg) > 16.0
        fg_ratios = np.mean(fg_masks, axis=(1, 2))
        y_grid = np.arange(112, dtype=np.float32)[:, None]

        cy = np.full(n, np.nan, dtype=np.float32)
        for i in range(n):
            if 0.001 < fg_ratios[i] < 0.35:
                weights = fg_masks[i].astype(np.float32)
                cy[i] = float(np.sum(weights * y_grid) / max(1.0, np.sum(weights)))

        vy = np.zeros(n, dtype=np.float32)
        for i in range(1, n):
            if not np.isnan(cy[i]) and not np.isnan(cy[i - 1]):
                vy[i] = cy[i] - cy[i - 1]

        for i in range(2, n - 1):
            if not active_motion[i] or np.isnan(cy[i]) or np.isnan(cy[i - 1]) or np.isnan(cy[i + 1]):
                continue
            # Require frame i to be the actual lowest point (bottom contact extremum)
            at_bottom = cy[i] >= cy[i - 1] - 0.15 and cy[i] >= cy[i + 1] - 0.15
            down_before = vy[i] > 0.55 or vy[i - 1] > 0.55
            rebound_after = vy[i + 1] < -0.25 or (i + 2 < n and not np.isnan(cy[i + 2]) and (cy[i + 2] - cy[i]) < -0.3)
            arrest_after = abs(vy[i + 1]) < 0.30 and float(np.mean(diffs[max(0, i + 1) : min(n, i + 4)])) < 0.22
            if at_bottom and down_before and (rebound_after or arrest_after):
                if not bounce_idxs or (i - bounce_idxs[-1]) >= 3:
                    impact_speed = max(float(vy[i]), float(vy[i - 1]), float(diffs[max(0, i - 1)] * 3.0))
                    bounce_idxs.append(i)
                    bounce_strengths.append(impact_speed)

    # 2. Pick exact event frames + relative physical strength
    if bounce_idxs:
        chosen = bounce_idxs
        max_b = max(bounce_strengths) if bounce_strengths else 1.0
        strengths = [max(0.22, min(1.0, s / max(1e-4, max_b))) for s in bounce_strengths]
    else:
        action_l = (action_hint or "").lower()
        is_walking = any(k in action_l for k in ("walk", "jog", "run", "march", "footstep"))
        avg_dt = float(local_times[-1] - local_times[0]) / max(1, n - 1)

        if is_walking:
            min_step_sec = 0.20 if "run" in action_l else 0.34
            min_dist = max(2, int(round(min_step_sec / max(0.03, avg_dt))))
            bot_norm = bot_diffs / max(float(np.percentile(bot_diffs, 95)), 1.0)
            score = 0.55 * preds + 0.45 * bot_norm
            chosen = _local_peaks(score, min_val=0.34, min_dist=min_dist, min_prom=0.018)
            if len(chosen) < max(2, int((local_times[-1] - local_times[0]) * 1.15)):
                bot_peaks = _local_peaks(bot_norm, min_val=0.34, min_dist=min_dist, min_prom=0.012)
                merged = sorted(set(chosen + bot_peaks))
                filtered = []
                for idx in merged:
                    if active_motion[idx] and (not filtered or idx - filtered[-1] >= min_dist):
                        filtered.append(idx)
                chosen = filtered
            chosen = [i for i in chosen if active_motion[i]]
            ref = max(float(np.percentile(bot_diffs, 90)), 1.0)
            strengths = [max(0.65, min(1.0, float(bot_diffs[i]) / ref)) for i in chosen]
        else:
            gated_preds = np.where(active_motion, preds, 0.0)
            chosen = _local_peaks(gated_preds, min_val=0.40, min_dist=3, min_prom=0.04)
            if not chosen:
                motion_norm = diffs / max(float(np.percentile(diffs, 95)), 1.0)
                chosen = _local_peaks(motion_norm, min_val=0.45, min_dist=4, min_prom=0.05)
            chosen = [i for i in chosen if active_motion[i]]
            ref = max(float(np.percentile(diffs, 95)), 1.0)
            strengths = [max(0.45, min(1.0, float(diffs[i]) / ref)) for i in chosen]

    active_mask = np.zeros(n, dtype=bool)
    for i in chosen:
        active_mask[i] = True
    event_times = [float(local_times[i]) for i in chosen]
    return event_times, strengths, active_mask, diffs


def sync_and_balance_discrete_audio(
    audio: np.ndarray,
    event_times: list[float],
    strengths: list[float],
    sample_rate: int = 16000,
    attack_sec: float = 0.014,
    decay_sec: float = 0.48,
    floor: float = 0.015,
) -> np.ndarray:
    """
    1. Measure generated acoustic transient energy around each physical visual event.
    2. Recover any dropped impacts cleanly using the strongest genuine FoleyCrafter hit
       from the same clip, scaled to each hit's physical strength (no silent missed bounces!).
    3. Apply smooth pre-contact and motionless-tail envelope gating so sound only plays
       precisely in sync with visual events.
    """
    n = len(audio)
    if n == 0:
        return audio
    if not event_times:
        return audio * floor

    pairs = sorted(zip(event_times, strengths), key=lambda p: p[0])
    sorted_events = [p[0] for p in pairs]
    sorted_strengths = [p[1] for p in pairs]

    # Inspect raw transient energy within [t - 0.10s .. t + 0.25s] around each visual event
    attack_samp = max(16, int(round(attack_sec * sample_rate)))
    decay_samp = max(attack_samp + 1, int(round(decay_sec * sample_rate)))
    win_pre = int(round(0.08 * sample_rate))
    win_post = int(round(0.28 * sample_rate))

    donor_snippet = None
    donor_peak = 0.0
    event_rms = []

    for idx_ev, t_ev in enumerate(sorted_events):
        c = int(round(t_ev * sample_rate))
        s = max(0, c - win_pre)
        e = min(n, c + win_post)
        seg = audio[s:e]
        rms = float(np.sqrt(np.mean(seg**2))) if len(seg) else 0.0
        event_rms.append(rms)

        # Anchor donor peak inside its sharpest 220ms impact window
        if rms > donor_peak and len(seg) >= int(0.12 * sample_rate):
            donor_peak = rms
            # Center donor snippet on its local amplitude maximum
            env_local = np.abs(seg)
            pk_idx = int(np.argmax(env_local))
            snip_start = max(0, pk_idx - int(0.015 * sample_rate))
            snip_end = min(len(seg), snip_start + int(0.26 * sample_rate))
            snip = seg[snip_start:snip_end].copy()
            # Apply smooth fade-in and tail fade-out on donor transient
            fi = min(int(0.012 * sample_rate), len(snip) // 4)
            fo = min(int(0.08 * sample_rate), len(snip) // 2)
            if fi > 2:
                snip[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
            if fo > 2:
                snip[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
            donor_snippet = snip

    # Fallback: if generated neural transient occurred slightly outside the +/-280ms onset gate,
    # harvest the authentic generated peak from this same chunk so discrete hits never collapse to silence.
    if (donor_snippet is None or donor_peak < 0.012) and n >= int(0.12 * sample_rate):
        abs_audio = np.abs(audio)
        if float(np.max(abs_audio)) >= 0.0025:
            pk_idx = int(np.argmax(abs_audio))
            snip_start = max(0, pk_idx - int(0.015 * sample_rate))
            snip_end = min(n, snip_start + int(0.28 * sample_rate))
            snip = audio[snip_start:snip_end].copy()
            fi = min(int(0.012 * sample_rate), max(1, len(snip) // 4))
            fo = min(int(0.08 * sample_rate), max(1, len(snip) // 2))
            if fi > 2:
                snip[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
            if fo > 2:
                snip[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
            donor_snippet = snip
            donor_peak = max(donor_peak, float(np.sqrt(np.mean(snip**2))), 0.04)

    balanced = audio.copy()
    non_zero_rms = [r for r in event_rms if r > 0.002]
    ref_level = (
        float(np.percentile(non_zero_rms, 75))
        if len(sorted_events) >= 6 and len(non_zero_rms) >= 3
        else donor_peak
    )
    if donor_snippet is not None and ref_level > 0.002:
        for idx_ev, (t_ev, weight) in enumerate(zip(sorted_events, sorted_strengths)):
            target_rms = ref_level * weight
            cur_rms = event_rms[idx_ev]
            c = int(round(t_ev * sample_rate))
            if cur_rms < 0.50 * target_rms:
                # Gently reinforce weak/missed impacts with the clip's clean neural transient
                stamp_start = max(0, c - int(0.01 * sample_rate))
                max_end = n if idx_ev + 1 >= len(sorted_events) else min(n, int(round(sorted_events[idx_ev + 1] * sample_rate)) - 32)
                avail = max(0, max_end - stamp_start)
                copy_len = min(len(donor_snippet), avail)
                if copy_len > 64:
                    snip_rms = max(1e-3, float(np.sqrt(np.mean(donor_snippet**2))))
                    gain = min(3.5, (target_rms * 0.85) / snip_rms)
                    balanced[stamp_start : stamp_start + copy_len] += donor_snippet[:copy_len] * gain
            elif cur_rms > 1.45 * target_rms and cur_rms > 1e-4:
                # Attenuate disproportionately loud outlier bursts so cadence sounds consistent
                s = max(0, c - attack_samp)
                max_end = n if idx_ev + 1 >= len(sorted_events) else min(n, int(round(sorted_events[idx_ev + 1] * sample_rate)) - attack_samp)
                e = min(n, min(max_end, c + decay_samp))
                scale_down = max(0.15, (target_rms * 1.15) / cur_rms)
                balanced[s:e] *= scale_down

    # Apply final smooth onset envelope to silence pre-impact air & motionless tail
    env = np.full(n, floor, dtype=np.float32)
    for idx_ev, t_ev in enumerate(sorted_events):
        center = int(round(t_ev * sample_rate))
        start = max(0, center - attack_samp)
        next_start = n
        if idx_ev + 1 < len(sorted_events):
            next_start = max(center + 1, int(round(sorted_events[idx_ev + 1] * sample_rate)) - attack_samp)

        end = min(n, min(next_start, center + decay_samp))
        if end <= start:
            continue

        local = np.ones(end - start, dtype=np.float32)
        ramp_in = min(attack_samp, center - start)
        if ramp_in > 0:
            t_in = np.linspace(0.0, np.pi, ramp_in, dtype=np.float32)
            local[:ramp_in] = floor + (1.0 - floor) * (0.5 * (1.0 - np.cos(t_in)))

        release_len = min(int(0.14 * sample_rate), max(0, end - center - 1))
        if release_len > 16:
            t_out = np.linspace(0.0, np.pi, release_len, dtype=np.float32)
            local[-release_len:] = floor + (1.0 - floor) * (0.5 * (1.0 + np.cos(t_out)))

        env[start:end] = np.maximum(env[start:end], local)

    return balanced * env


def encode_clip_embeddings(models: dict, clip_frames: list[np.ndarray]) -> torch.Tensor:
    device = models["device"]
    dtype = models["dtype"]
    image_processor = models["image_processor"]
    image_encoder = models["image_encoder"]

    images = image_processor(images=clip_frames, return_tensors="pt")
    use_cuda_temporarily = False
    if device == "cuda":
        free_mb = torch.cuda.mem_get_info()[0] / (1024 * 1024)
        if free_mb >= 1450:
            use_cuda_temporarily = True

    with torch.inference_mode():
        if use_cuda_temporarily:
            image_encoder.to("cuda", dtype=dtype)
            pixel_values = images["pixel_values"].to("cuda", dtype=dtype)
            emb = image_encoder(pixel_values=pixel_values).image_embeds
            image_encoder.to("cpu")
            torch.cuda.empty_cache()
        else:
            pixel_values = images["pixel_values"].to("cpu", dtype=image_encoder.dtype)
            emb = image_encoder(pixel_values=pixel_values).image_embeds.to(device, dtype=dtype)

        emb = torch.mean(emb, dim=0, keepdim=True).unsqueeze(0).unsqueeze(0)
        neg_emb = torch.zeros_like(emb)
        return torch.cat([neg_emb, emb], dim=1)


def resolve_conditioning_profile(
    action_hint: str = "",
    event_mode: str = "discrete",
    uncertainty_level: str = "low",
    steps_override: int | None = None,
    has_custom_prompt: bool = False,
) -> dict:
    """
    Select empirically calibrated FoleyCrafter semantic, temporal ControlNet, CFG,
    step count, and negative-prompt settings instead of fixed parameters across domains.
    """
    act_l = (action_hint or "").lower()
    unc_l = (uncertainty_level or "low").lower()

    if unc_l == "high" and not has_custom_prompt:
        cfg = {
            "profile": "uncertain_safe_ambience",
            "semantic_scale": 0.70,
            "controlnet_scale": 0.18,
            "guidance_scale": 6.5,
            "steps": 22,
            "nprompt": "music, speech, singing, harsh noise, distortion, sudden explosion",
        }
    elif any(k in act_l for k in ("guitar", "piano", "violin", "trumpet", "cello", "music")):
        cfg = {
            "profile": "musical_instrument",
            "semantic_scale": 0.92,
            "controlnet_scale": 0.35 if event_mode == "discrete" else 0.22,
            "guidance_scale": 7.2,
            "steps": 24,
            "nprompt": "speech, singing, talking, crowd noise",
        }
    elif event_mode == "continuous":
        cfg = {
            "profile": "continuous_bed",
            "semantic_scale": 1.00,
            "controlnet_scale": 0.22,
            "guidance_scale": 7.2,
            "steps": 24,
            "nprompt": "music, speech, singing, sharp clicks",
        }
    elif any(k in act_l for k in ("walk", "run", "jog", "march", "footstep")):
        cfg = {
            "profile": "discrete_gait",
            "semantic_scale": 0.82,
            "controlnet_scale": 0.50,
            "guidance_scale": 7.5,
            "steps": 22,
            "nprompt": "music, speech, singing, cheering, sports whistle",
        }
    elif any(k in act_l for k in ("ball", "soccer", "basketball", "tennis", "boxing", "punch", "drum", "chop", "carv", "unbox")):
        cfg = {
            "profile": "discrete_impact",
            "semantic_scale": 0.95,
            "controlnet_scale": 0.50,
            "guidance_scale": 7.5,
            "steps": 22,
            "nprompt": "music, speech, singing, sustained drone, crowd noise",
        }
    else:
        cfg = {
            "profile": "discrete_general",
            "semantic_scale": 0.90,
            "controlnet_scale": 0.45,
            "guidance_scale": 7.5,
            "steps": 22,
            "nprompt": "music, speech, singing",
        }

    if steps_override is not None and int(steps_override) > 0:
        cfg["steps"] = int(steps_override)
    return cfg


def _assess_raw_wave_quality(wave: np.ndarray, sr: int = 16000) -> dict:
    """Measure raw post-vocoder waveform quality (RMS, peak, crest factor, flatness, clipping)."""
    if wave.size == 0:
        return {
            "rms_db": -91.0,
            "peak": 0.0,
            "crest_db": 0.0,
            "clip_pct": 0.0,
            "spectral_flatness": 1.0,
            "is_dead": True,
            "excessive_clip": False,
            "passed": False,
        }
    peak = float(np.max(np.abs(wave)))
    rms = float(np.sqrt(np.mean(np.square(wave))))
    rms_db = round(20.0 * float(np.log10(max(rms, 1e-6))), 2)
    crest_db = round(20.0 * float(np.log10(max(peak, 1e-6) / max(rms, 1e-6))), 2)
    clip_pct = round(100.0 * float(np.mean(np.abs(wave) >= 0.985)), 3)

    n_fft = min(len(wave), 32768)
    win = np.hanning(n_fft)
    spec_p = np.abs(np.fft.rfft(wave[:n_fft] * win)) ** 2 + 1e-18
    flatness = round(float(np.exp(np.mean(np.log(spec_p))) / max(float(np.mean(spec_p)), 1e-18)), 4)

    is_dead = peak < 0.0025 or rms_db < -68.0
    excessive_clip = clip_pct > 2.5
    return {
        "rms_db": rms_db,
        "peak": round(peak, 4),
        "crest_db": crest_db,
        "clip_pct": clip_pct,
        "spectral_flatness": flatness,
        "is_dead": is_dead,
        "excessive_clip": excessive_clip,
        "passed": (not is_dead) and (not excessive_clip),
    }


def generate_chunk_audio(
    models: dict,
    frames: np.ndarray,
    local_times: np.ndarray,
    chunk_dur: float,
    prompt: str,
    nprompt: str,
    steps: int,
    seed: int,
    event_mode: str,
    action_hint: str,
    hint_onsets: list[float] | None = None,
    semantic_scale: float = 1.0,
    controlnet_scale: float | None = None,
    guidance_scale: float = 7.5,
    return_meta: bool = False,
):
    device = models["device"]
    dtype = models["dtype"]
    pipe = models["pipe"]
    vocoder = models["vocoder"]
    time_detector = models["time_detector"]

    # VideoOnsetNet expectations: [0, 1] float RGB tensor normalized by ImageNet mean/std.
    # Run temporarily on CUDA (<0.08s) then offload back to CPU before diffusion (~120 MB weight footprint).
    time_frames = torch.from_numpy(frames).float().div(255.0).permute(0, 3, 1, 2)
    time_frames = VISION_TRANSFORM(time_frames).unsqueeze(0).permute(0, 2, 1, 3, 4)

    with torch.inference_mode():
        if device == "cuda":
            torch.cuda.empty_cache()
        use_cuda_onset = device == "cuda" and (torch.cuda.mem_get_info()[0] / (1024 * 1024)) >= 600
        if use_cuda_onset:
            time_detector.to("cuda")
            preds = torch.sigmoid(time_detector({"frames": time_frames.to("cuda")}))[0].cpu().numpy()
            time_detector.to("cpu")
            torch.cuda.empty_cache()
        else:
            preds = torch.sigmoid(time_detector({"frames": time_frames}))[0].cpu().numpy()

    event_times, strengths, active_mask, diffs = detect_chunk_events(
        frames, local_times, preds, event_mode, action_hint
    )

    if event_mode == "discrete" and hint_onsets:
        valid_hints = [float(h) for h in hint_onsets if 0.0 <= float(h) <= chunk_dur + 0.05]
        if not event_times and valid_hints:
            event_times = sorted(valid_hints)
            strengths = [0.85] * len(event_times)
        elif valid_hints:
            extra_t = [
                h for h in valid_hints
                if all(abs(h - et) >= 0.28 for et in event_times)
            ]
            if extra_t:
                pairs = sorted(zip(event_times + extra_t, strengths + [0.80] * len(extra_t)), key=lambda x: x[0])
                event_times = [p[0] for p in pairs]
                strengths = [p[1] for p in pairs]

    log(
        f"chunk_dur={chunk_dur:.2f}s mode={event_mode} events={len(event_times)} "
        f"sample={[round(t, 2) for t in event_times[:8]]}"
    )

    # If clip/chunk is completely motionless and has no valid onset hints, return clean silence
    if not event_times and float(diffs.max()) < 0.14:
        sil = np.zeros(int(round(chunk_dur * 16000)), dtype=np.float32)
        if return_meta:
            return sil, sil.copy(), {"is_dead": True, "passed": True, "skipped_static": True, "retry_triggered": False}
        return sil

    num_steps_tc = min(1024, max(1, int(round(1024 * chunk_dur / 10.0))))
    time_condition = np.full(1024, -1.0, dtype=np.float32)

    if event_mode == "discrete":
        # 20px (~195ms) focuses neural transient formation sharply while avoiding smearing
        for idx_ev, t_ev in enumerate(event_times):
            c = int(round(t_ev / 10.0 * 1024.0))
            lo = max(0, min(num_steps_tc - 1, c))
            next_c = num_steps_tc
            if idx_ev + 1 < len(event_times):
                next_c = max(lo + 4, int(round(event_times[idx_ev + 1] / 10.0 * 1024.0)) - 2)
            hi = min(num_steps_tc, min(next_c, lo + 20))
            time_condition[lo:hi] = 1.0
        eff_ctrl_scale = float(controlnet_scale) if controlnet_scale is not None else 0.50
    else:
        for i in range(num_steps_tc):
            t_map = (i / max(1, num_steps_tc)) * chunk_dur
            nearest = int(np.argmin(np.abs(local_times - t_map)))
            if active_mask[nearest]:
                time_condition[i] = 1.0
        eff_ctrl_scale = float(controlnet_scale) if controlnet_scale is not None else 0.22

    # Dynamically apply FoleyCrafter semantic visual adapter scale per event/domain
    pipe.set_ip_adapter_scale(float(semantic_scale))

    time_condition_t = (
        torch.tensor(time_condition, dtype=dtype, device=device)
        .view(1, 1, 1, 1024)
        .repeat(1, 1, 256, 1)
    )

    # Sample CLIP semantic context from frames containing active visual motion
    active_indices = np.where(diffs >= max(0.14, float(np.percentile(diffs, 40))))[0]
    pool = active_indices if len(active_indices) >= 4 else np.arange(len(frames))
    clip_idxs = pool[np.linspace(0, len(pool) - 1, min(10, len(pool)), dtype=int)]
    clip_frames = [frames[int(i)] for i in clip_idxs]
    image_embeddings = encode_clip_embeddings(models, clip_frames)

    def _run_diffusion_pass(run_seed: int, run_ctrl: float) -> tuple[np.ndarray, dict]:
        with torch.inference_mode():
            generator = torch.Generator(device=device).manual_seed(run_seed)
            latents = pipe(
                prompt=prompt,
                negative_prompt=nprompt,
                ip_adapter_image_embeds=image_embeddings,
                image=time_condition_t,
                controlnet_conditioning_scale=run_ctrl,
                guidance_scale=float(guidance_scale),
                num_inference_steps=int(steps),
                height=256,
                width=1024,
                output_type="latent",
                generator=generator,
            ).images

            img = pipe.vae.decode(latents.float() / pipe.vae.config.scaling_factor, return_dict=False)[0]
            audio_img = pipe.image_processor.postprocess(img, output_type="pt")[0]
            audio_spec = denormalize_spectrogram(audio_img).cpu()
            del latents, img, audio_img
            if device == "cuda":
                torch.cuda.empty_cache()
            audio_int16 = vocoder.inference(audio_spec, lengths=160000)[0]

        target_samples = min(len(audio_int16), int(round(chunk_dur * 16000)))
        wav = audio_int16[:target_samples].astype(np.float32) / 32768.0
        wav = np.nan_to_num(wav, nan=0.0, posinf=0.0, neginf=0.0)
        if wav.size:
            wav = wav - float(np.mean(wav))
        qual = _assess_raw_wave_quality(wav, sr=16000)
        return wav.astype(np.float32), qual

    raw_wave, raw_qual = _run_diffusion_pass(seed, eff_ctrl_scale)
    retry_triggered = False

    # Recover cleanly if diffusion yielded near-dead silence on an active visual chunk
    if raw_qual["is_dead"] and (len(event_times) >= 1 or bool(np.any(active_mask))):
        retry_triggered = True
        retry_ctrl = max(0.15, round(eff_ctrl_scale * 0.72, 3))
        log(f"Raw chunk wave near-silent ({raw_qual['rms_db']} dB); retrying seed={seed + 7919}, ctrl={retry_ctrl}")
        retry_wave, retry_qual = _run_diffusion_pass(seed + 7919, retry_ctrl)
        if retry_qual["peak"] > raw_qual["peak"]:
            raw_wave = retry_wave
            raw_qual = retry_qual

    del time_condition_t, image_embeddings
    if device == "cuda":
        torch.cuda.empty_cache()

    raw_qual["retry_triggered"] = retry_triggered
    audio_f32 = raw_wave.copy()

    if event_mode == "discrete":
        audio_f32 = sync_and_balance_discrete_audio(
            audio_f32, event_times, strengths, sample_rate=16000
        )
        # Keep active discrete events at consistent audible RMS without boosting dead silence
        if len(event_times) >= 1:
            active_samples = audio_f32[np.abs(audio_f32) > 0.002]
            if len(active_samples) > 64:
                cur_chunk_rms = float(np.sqrt(np.mean(active_samples**2)))
                if 0.0015 < cur_chunk_rms < 0.25:
                    gain_chunk = min(12.0, 0.13 / cur_chunk_rms)
                    audio_f32 = np.clip(audio_f32 * gain_chunk, -0.92, 0.92)

    if return_meta:
        return audio_f32.astype(np.float32), raw_wave.astype(np.float32), raw_qual
    return audio_f32.astype(np.float32)


def _stitch_chunks(chunk_waves: list[np.ndarray], target_samples: int, fade_samples: int = 640) -> np.ndarray:
    """Stitch sequential <=10s event subchunks cleanly with 40ms smooth cosine crossfades."""
    if not chunk_waves:
        return np.zeros(target_samples, dtype=np.float32)
    full = chunk_waves[0]
    for nxt in chunk_waves[1:]:
        overlap = min(fade_samples, len(full) // 4, len(nxt) // 4)
        if overlap > 16:
            fade_out = np.linspace(1.0, 0.0, overlap, dtype=np.float32)
            fade_in = np.linspace(0.0, 1.0, overlap, dtype=np.float32)
            blended = full[-overlap:] * fade_out + nxt[:overlap] * fade_in
            full = np.concatenate([full[:-overlap], blended, nxt[overlap:]])
        else:
            full = np.concatenate([full, nxt])

    if len(full) < target_samples:
        full = np.pad(full, (0, target_samples - len(full)), mode="constant")
    else:
        full = full[:target_samples]
    return np.nan_to_num(full, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def generate_event_span_audio(
    models: dict,
    timeline_frames: np.ndarray,
    timeline_times: np.ndarray,
    evt_start: float,
    evt_end: float,
    prompt: str,
    nprompt: str,
    steps: int,
    seed: int,
    event_mode: str,
    action_hint: str,
    hint_onsets: list[float] | None = None,
    semantic_scale: float = 1.0,
    controlnet_scale: float | None = None,
    guidance_scale: float = 7.5,
) -> tuple[np.ndarray, np.ndarray, dict]:
    """Generate synced & raw Foley audio for [evt_start, evt_end], chunking cleanly if >10s."""
    evt_dur = max(0.35, float(evt_end - evt_start))
    target_samples = max(1600, int(round(evt_dur * 16000)))
    max_chunk = 10.0

    sub_starts: list[float] = []
    cur = evt_start
    while cur < evt_end - 0.15:
        sub_starts.append(cur)
        cur += max_chunk
    if not sub_starts:
        sub_starts = [evt_start]

    chunk_waves: list[np.ndarray] = []
    raw_waves: list[np.ndarray] = []
    chunk_quals: list[dict] = []
    for c_idx, cs in enumerate(sub_starts):
        ce = min(evt_end, cs + max_chunk)
        frames, local_times, cdur = slice_window_frames(timeline_frames, timeline_times, cs, ce)
        local_hints = None
        if hint_onsets:
            local_hints = [
                round(float(t - cs), 4)
                for t in hint_onsets
                if (cs - 0.05) <= float(t) <= (ce + 0.05)
            ]
        wave, raw_w, q = generate_chunk_audio(
            models=models,
            frames=frames,
            local_times=local_times,
            chunk_dur=cdur,
            prompt=prompt,
            nprompt=nprompt,
            steps=steps,
            seed=seed + c_idx * 17,
            event_mode=event_mode,
            action_hint=action_hint,
            hint_onsets=local_hints,
            semantic_scale=semantic_scale,
            controlnet_scale=controlnet_scale,
            guidance_scale=guidance_scale,
            return_meta=True,
        )
        chunk_waves.append(wave)
        raw_waves.append(raw_w)
        chunk_quals.append(q)
        if models["device"] == "cuda":
            torch.cuda.empty_cache()

    synced_full = _stitch_chunks(chunk_waves, target_samples)
    raw_full = _stitch_chunks(raw_waves, target_samples)
    agg_qual = _assess_raw_wave_quality(raw_full, sr=16000)
    agg_qual["retry_triggered"] = any(bool(q.get("retry_triggered")) for q in chunk_quals)
    return synced_full, raw_full, agg_qual


def process_multi_event_job(models: dict, req: dict) -> dict:
    """Generate per-event Foley WAV stems in one pass of the warm FoleyCrafter worker."""
    t0 = time.time()
    video_path = req["video_path"]
    output_dir = Path(req["output_dir"])
    events = req.get("events") or []
    req_nprompt = req.get("nprompt")
    steps_override = int(req["steps"]) if req.get("steps") else None
    seed = int(req.get("seed", 42))

    events_dir = output_dir / "events"
    events_dir.mkdir(parents=True, exist_ok=True)

    if models["device"] == "cuda":
        torch.cuda.reset_peak_memory_stats()

    timeline_frames, timeline_times, total_duration = load_video_timeline(video_path, target_fps=15.0)
    log(
        f"Multi-event job: frames={len(timeline_frames)}, duration={total_duration:.2f}s, "
        f"events={len(events)}"
    )

    generated_cache: dict[str, dict] = {}
    updated_events: list[dict] = []

    for idx, raw_evt in enumerate(events):
        evt = dict(raw_evt)
        evt_id = str(evt.get("event_id") or f"evt_{idx + 1:02d}")
        if not evt.get("requires_generation", True):
            evt["audio_ref"] = None
            evt["raw_audio_ref"] = None
            evt["audio_offset"] = 0.0
            evt["audio_reused_from"] = None
            evt["sync_status"] = evt.get("sync_status") or "skipped_low_confidence_uncertain"
            log(f"Skipped low-confidence/idle interval {evt_id} [{evt.get('start_time')}->{evt.get('end_time')}s]")
            updated_events.append(evt)
            continue
        s_t = max(0.0, min(total_duration - 0.1, float(evt.get("start_time", 0.0))))
        e_t = max(s_t + 0.1, min(total_duration, float(evt.get("end_time", total_duration))))
        evt_dur = e_t - s_t
        evt_mode = str(evt.get("event_mode") or "discrete")
        evt_prompt = str(evt.get("foley_prompt") or req.get("prompt") or "Natural ambient sound.")
        evt_action = str(evt.get("action") or "")
        unc_lvl = str((evt.get("uncertainty") or {}).get("level") or "low")
        p_strat = str((evt.get("prompt_details") or {}).get("strategy") or "")
        cond_cfg = resolve_conditioning_profile(
            action_hint=evt_action,
            event_mode=evt_mode,
            uncertainty_level=unc_lvl,
            steps_override=steps_override,
            has_custom_prompt=(p_strat == "user_custom_override"),
        )
        eff_nprompt = req_nprompt if (req_nprompt and "music" in cond_cfg["nprompt"]) else cond_cfg["nprompt"]
        dedup_key = str(evt.get("dedup_key") or f"{evt_mode}|{evt_prompt.lower().strip()}")
        hint_onsets = evt.get("onset_times") or []

        cached = generated_cache.get(dedup_key)
        can_reuse = (
            cached is not None
            and cached["duration"] >= evt_dur - 0.15
            and (evt_mode == "continuous" or len(hint_onsets) <= 1)
        )

        if can_reuse:
            avail_dur = float(cached["duration"])
            max_off = max(0.0, avail_dur - evt_dur)
            offset = round(min(max_off, 0.35 * max_off), 4)
            evt["audio_ref"] = cached["wav_path"]
            evt["raw_audio_ref"] = cached.get("raw_wav_path")
            evt["audio_offset"] = offset
            evt["audio_reused_from"] = cached["event_id"]
            evt["conditioning"] = cached.get("conditioning") or cond_cfg
            evt["raw_quality"] = cached.get("raw_quality")
            log(f"Reused cached stem {cached['event_id']} -> {evt_id} (offset={offset:.2f}s, dur={evt_dur:.2f}s)")
            updated_events.append(evt)
            continue

        wave, raw_wave, raw_qual = generate_event_span_audio(
            models=models,
            timeline_frames=timeline_frames,
            timeline_times=timeline_times,
            evt_start=s_t,
            evt_end=e_t,
            prompt=evt_prompt,
            nprompt=eff_nprompt,
            steps=cond_cfg["steps"],
            seed=seed + idx * 31,
            event_mode=evt_mode,
            action_hint=evt_action,
            hint_onsets=hint_onsets,
            semantic_scale=cond_cfg["semantic_scale"],
            controlnet_scale=cond_cfg["controlnet_scale"],
            guidance_scale=cond_cfg["guidance_scale"],
        )

        wav_path = events_dir / f"{evt_id}.wav"
        raw_wav_path = events_dir / f"{evt_id}_raw.wav"
        sf.write(str(wav_path), wave, 16000)
        sf.write(str(raw_wav_path), raw_wave, 16000)
        wav_dur = round(len(wave) / 16000.0, 4)

        evt["audio_ref"] = str(wav_path)
        evt["raw_audio_ref"] = str(raw_wav_path)
        evt["audio_offset"] = 0.0
        evt["audio_reused_from"] = None
        evt["conditioning"] = cond_cfg
        evt["raw_quality"] = raw_qual
        if cached is None or wav_dur > cached["duration"]:
            generated_cache[dedup_key] = {
                "event_id": evt_id,
                "wav_path": str(wav_path),
                "raw_wav_path": str(raw_wav_path),
                "duration": wav_dur,
                "conditioning": cond_cfg,
                "raw_quality": raw_qual,
            }
        updated_events.append(evt)

    free_mb = None
    peak_vram_mb = None
    if models["device"] == "cuda":
        torch.cuda.empty_cache()
        try:
            free_mb = round(torch.cuda.mem_get_info()[0] / (1024 * 1024), 1)
            peak_vram_mb = round(torch.cuda.max_memory_allocated() / (1024 * 1024), 1)
        except Exception:
            free_mb = None

    elapsed = round(time.time() - t0, 3)
    log(f"Multi-event generation complete in {elapsed:.2f}s (peak VRAM={peak_vram_mb} MiB, free={free_mb} MiB)")
    return {
        "events": updated_events,
        "events_dir": str(events_dir),
        "total_duration": round(total_duration, 4),
        "vram_free_mb": free_mb,
        "vram_peak_mb": peak_vram_mb,
        "generation_seconds": elapsed,
    }


def process_job(models: dict, req: dict) -> str:
    video_path = req["video_path"]
    output_dir = Path(req["output_dir"])
    prompt = req["prompt"]
    nprompt = req.get("nprompt", "")
    steps = int(req.get("steps", 20))
    seed = int(req.get("seed", 42))
    event_mode = req.get("event_mode", "discrete")
    action_hint = req.get("action_hint", "")

    timeline_frames, timeline_times, total_duration = load_video_timeline(video_path, target_fps=15.0)
    total_samples = max(1, int(round(total_duration * 16000)))

    # Build overlapping full 10s sliding windows (hop 8s, 2s overlap) so no short trailing tail
    # collapses ControlNet conditioning at chunk boundaries.
    if total_duration <= 10.0:
        windows = [(0.0, total_duration)]
    else:
        windows = []
        t = 0.0
        while t + 10.0 < total_duration - 0.15:
            windows.append((t, t + 10.0))
            t += 8.0
        windows.append((max(0.0, total_duration - 10.0), total_duration))

    acc_audio = np.zeros(total_samples, dtype=np.float32)
    acc_weights = np.zeros(total_samples, dtype=np.float32)

    for w_idx, (t_start, t_end) in enumerate(windows):
        frames, local_times, chunk_dur = slice_window_frames(
            timeline_frames, timeline_times, t_start, t_end
        )
        chunk_wav = generate_chunk_audio(
            models=models,
            frames=frames,
            local_times=local_times,
            chunk_dur=chunk_dur,
            prompt=prompt,
            nprompt=nprompt,
            steps=steps,
            seed=seed + w_idx,
            event_mode=event_mode,
            action_hint=action_hint,
        )

        s_start = int(round(t_start * 16000))
        s_end = min(total_samples, s_start + len(chunk_wav))
        seg_len = max(0, s_end - s_start)
        if seg_len == 0:
            continue

        weights = np.ones(seg_len, dtype=np.float32)
        fade_len = min(int(1.8 * 16000), seg_len // 3)
        if w_idx > 0 and fade_len > 1:
            ramp = np.linspace(0.0, np.pi, fade_len, dtype=np.float32)
            weights[:fade_len] = 0.5 * (1.0 - np.cos(ramp))
        if w_idx < len(windows) - 1 and fade_len > 1:
            ramp = np.linspace(0.0, np.pi, fade_len, dtype=np.float32)
            weights[-fade_len:] = 0.5 * (1.0 + np.cos(ramp))

        acc_audio[s_start:s_end] += chunk_wav[:seg_len] * weights
        acc_weights[s_start:s_end] += weights

    full_audio = np.where(acc_weights > 1e-6, acc_audio / np.maximum(acc_weights, 1e-6), 0.0)

    # Clean level normalization without harsh clipping
    peak = float(np.max(np.abs(full_audio))) if len(full_audio) else 0.0
    if 0.01 < peak < 0.78:
        full_audio = full_audio * min(0.86 / peak, 3.0)
    full_audio = np.clip(full_audio, -0.98, 0.98)

    audio_dir = output_dir / "audio"
    video_dir = output_dir / "video"
    audio_dir.mkdir(parents=True, exist_ok=True)
    video_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(video_path).stem
    wav_path = audio_dir / f"{stem}.wav"
    out_mp4 = video_dir / f"{stem}.mp4"

    sf.write(str(wav_path), full_audio, 16000)
    mux_audio_video(video_path, str(wav_path), str(out_mp4), total_duration)
    return str(out_mp4)


def main():
    protocol_out = sys.stdout
    sys.stdout = sys.stderr

    models = load_models()
    protocol_out.write(json.dumps({"ready": True}) + "\n")
    protocol_out.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if req.get("cmd") == "ping":
                protocol_out.write(json.dumps({"ok": True}) + "\n")
                protocol_out.flush()
                continue
            if req.get("cmd") == "multi_event" or "events" in req:
                res_payload = process_multi_event_job(models, req)
                protocol_out.write(json.dumps({"ok": True, **res_payload}) + "\n")
                protocol_out.flush()
                continue
            out_path = process_job(models, req)
            protocol_out.write(json.dumps({"ok": True, "output_video": out_path}) + "\n")
            protocol_out.flush()
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            protocol_out.write(json.dumps({"ok": False, "error": str(exc)}) + "\n")
            protocol_out.flush()


if __name__ == "__main__":
    main()
