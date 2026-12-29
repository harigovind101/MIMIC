"""
Stage 2 Multi-Signal Video Understanding & Action Recognition Module for MIMIC.

Offline, RTX 3050 (6GB VRAM) friendly pipeline combining existing cached models:
1. Full-coverage sequential frame decoding (~12 fps) preserving true temporal cadence.
2. Dense Farneback optical flow & lower/upper cadence analysis (distinguishing egomotion,
   impulsive impacts, percussive upper-body motion, running vs walking, and stillness).
3. Spatio-temporal YOLOv8n object detection & trajectory tracking across timeline keyframes
   (distinguishing moving vs stationary vehicles, bouncing vs kicked balls, and filtering
   single-frame false positives).
4. Batched sliding-window R3D-18 spatiotemporal action scoring on CUDA (sequentially
   loaded & offloaded to CPU after inference to preserve 6GB GPU headroom for FoleyCrafter).
5. Calibrated cross-signal fusion, genuine uncertainty scoring (Shannon entropy, top-margin,
   temporal window agreement, and object contradictions), top-k candidates, and visual context.
"""

from pathlib import Path
from typing import Any
import cv2
import numpy as np
import torch
from torchvision.models.video import R3D_18_Weights, r3d_18
from ultralytics import YOLO

from foley_prompt_generator import generate_foley_prompt

BACKEND_DIR = Path(__file__).resolve().parent
YOLO_WEIGHTS = BACKEND_DIR / "yolov8n.pt"

print("Loading MIMIC Stage 2 video understanding & action recognition models (CPU-resident)...")

_r3d_weights = R3D_18_Weights.DEFAULT
_r3d_model = r3d_18(weights=_r3d_weights).eval().to("cpu")
_r3d_preprocess = _r3d_weights.transforms()
_r3d_categories: list[str] = list(_r3d_weights.meta["categories"])
_r3d_cat_to_idx: dict[str, int] = {c.lower(): idx for idx, c in enumerate(_r3d_categories)}

_yolo_model = YOLO(str(YOLO_WEIGHTS)) if YOLO_WEIGHTS.exists() else None

# Kinetics-400 classes that require grounded sports equipment or sports court context
BALL_SPORT_CLASSES = {
    "kicking soccer ball",
    "juggling soccer ball",
    "juggling balls",
    "passing american football (in game)",
    "passing american football (not in game)",
    "kicking field goal",
    "drop kicking",
    "dribbling basketball",
    "shooting basketball",
    "dunking basketball",
    "playing basketball",
    "playing tennis",
    "playing badminton",
    "playing squash or racquetball",
    "playing volleyball",
    "playing kickball",
    "dodgeball",
    "bowling",
    "golf driving",
    "golf putting",
    "hitting baseball",
    "catching or throwing baseball",
    "catching or throwing softball",
    "throwing ball",
    "exercising with an exercise ball",
}

SPORT_EQUIPMENT_CLASSES = {"sports ball", "tennis racket", "baseball bat", "frisbee"}
VEHICLE_YOLO_CLASSES = {"car", "truck", "bus", "motorcycle", "train", "bicycle"}

# Coherent Kinetics-400 semantic action families (verified exact Kinetics-400 category strings)
SEMANTIC_CLUSTERS: dict[str, dict[str, Any]] = {
    "Boxing / Punching": {
        "members": {"punching bag", "punching person (boxing)", "slapping"},
        "mode": "discrete",
        "req_person": True,
    },
    "Hand Drumming / Percussion": {
        "members": {
            "drumming fingers",
            "playing drums",
            "air drumming",
            "tapping guitar",
            "tapping pen",
            "clapping",
        },
        "mode": "discrete",
        "req_person": False,
    },
    "Walking / Footsteps": {
        "members": {"walking the dog", "tap dancing", "pushing cart"},
        "mode": "discrete",
        "req_person": False,
    },
    "Running / Jogging": {
        "members": {"jogging", "running on treadmill"},
        "mode": "discrete",
        "req_person": False,
    },
    "Vehicle Driving": {
        "members": {"driving car", "motorcycling", "driving tractor"},
        "mode": "continuous",
        "req_person": False,
    },
    "Playing Guitar": {
        "members": {"playing guitar", "strumming guitar", "playing bass guitar"},
        "mode": "continuous",
        "req_person": False,
    },
    "Chopping / Impact Tool": {
        "members": {"chopping wood", "carving pumpkin", "cutting pineapple", "cutting watermelon"},
        "mode": "discrete",
        "req_person": False,
    },
    "Cooking / Frying": {
        "members": {"frying vegetables", "cooking chicken", "cooking egg", "cooking on campfire", "cooking sausages"},
        "mode": "continuous",
        "req_person": False,
    },
    "Water Splashing / Washing": {
        "members": {"washing dishes", "washing hands", "washing feet", "watering plants", "jumping into pool"},
        "mode": "continuous",
        "req_person": False,
    },
}

CONTINUOUS_KINETICS_HINTS = {
    "rain",
    "water",
    "shower",
    "waterfall",
    "swimming",
    "surfing",
    "sailing",
    "boating",
    "motorcycling",
    "driving",
    "applauding",
    "clapping",
    "playing guitar",
    "strumming guitar",
    "playing bass guitar",
    "playing piano",
    "playing violin",
    "playing trumpet",
    "singing",
    "frying",
    "cooking",
    "mowing lawn",
    "vacuuming",
    "blowing",
    "wind",
    "fire",
}

ACTION_PROMPT_RULES = [
    ("bouncing soccer ball", "discrete", "A soccer ball bouncing cleanly on a hard floor, crisp hollow rubber ball thud impacts with silence between bounces."),
    ("bouncing basketball", "discrete", "A basketball bouncing crisply on a hard court floor with sharp leather-rubber impacts."),
    ("walking on pavement", "discrete", "A person walking steadily on asphalt pavement, rhythmic crisp footsteps and heel-to-toe shoe impacts."),
    ("walking", "discrete", "Realistic steady human footsteps walking rhythmically on solid ground, crisp shoe taps."),
    ("running", "discrete", "Fast rhythmic running footsteps pounding against hard pavement with breathing and light cloth rustle."),
    ("jogging", "discrete", "Steady jogging footsteps landing rhythmically on pavement with clean shoe impacts."),
    ("kicking soccer ball", "discrete", "Soccer ball kicked firmly on grass field with crisp leather thump and short turf rustle."),
    ("juggling soccer ball", "discrete", "Repeated light soccer ball foot taps and hollow leather bounces in the air."),
    ("dribbling basketball", "discrete", "Basketball bouncing rhythmically on hardwood court with occasional sneaker squeaks."),
    ("boxing / punching", "discrete", "Crisp leather boxing glove impacts punching focus mitts and punching bag indoors with sharp whooshes."),
    ("hand drumming / percussion", "discrete", "Rhythmic hand drumming and resonant percussive palm strikes on wooden conga drums indoors."),
    ("opening door", "discrete", "Wooden door handle metallic click followed by slow subtle hinge creak indoors."),
    ("closing door", "discrete", "Solid wooden door shutting firmly with latch click and resonant thud."),
    ("clapping", "discrete", "Crisp realistic hand claps with natural indoor room acoustics."),
    ("typing", "discrete", "Crisp mechanical computer keyboard typing clicks at an office desk."),
    ("chopping", "discrete", "Sharp kitchen knife chopping crisply against a wooden cutting board."),
    ("drumming", "discrete", "Crisp acoustic drum sticks or hands striking drum heads cleanly."),
    ("hammering", "discrete", "Heavy metallic hammer striking wood or metal with sharp impact transients."),
    ("grooming dog", "discrete", "Gentle hand brushing and petting dog fur with soft dog breathing indoors."),
    ("petting", "discrete", "Gentle hand petting animal fur softly with subtle breathing sounds."),
    ("unboxing", "discrete", "Cardboard box opening with crisp tape tearing and rustling paper packaging."),
    ("stationary vehicle", "continuous", "Subtle idle engine rumble of a stationary parked car outdoors with faint ambient air."),
    ("vehicle driving", "continuous", "Realistic passenger car engine hum and smooth tire rolling noise on asphalt road."),
    ("train moving", "continuous", "Heavy train rolling rhythmically along steel tracks with metallic clatter."),
    ("motorcycle driving", "continuous", "Deep motorcycle engine rumble and exhaust accelerating smoothly down the road."),
    ("rainfall", "continuous", "Dense realistic rain pattering steadily on pavement and puddles outdoors."),
    ("dog barking", "discrete", "Realistic dog barks indoors and outdoors with sharp vocal attacks."),
    ("birds chirping", "continuous", "Natural outdoor songbirds chirping melodically in open air."),
    ("playing guitar", "continuous", "Warm acoustic guitar strumming and plucked strings recorded cleanly close-up."),
    ("frying", "continuous", "Hot food sizzling and crackling steadily in a frying pan."),
]


def build_foley_prompt(action: str, event_mode: str = "discrete") -> tuple[str, str]:
    prompt, refined_mode, _ = generate_foley_prompt(
        action=action,
        confidence=0.75,
        event_mode=event_mode,
    )
    return prompt, refined_mode


def _free_cuda_mb() -> float:
    if not torch.cuda.is_available():
        return 0.0
    try:
        return torch.cuda.mem_get_info()[0] / (1024 * 1024)
    except Exception:
        return 0.0


def _decode_video_timeline(video_path: Path, target_fps: float = 12.0, max_frames: int = 720):
    """
    Single-pass sequential decoder immune to H.264 B-frame seek drift.
    Preserves true temporal cadence (~12 fps up to ~60s) rather than compressing
    longer clips down into slow/choppy frame spacing.
    Returns (frames_256_rgb, yolo_keyframes_rgb_dict, frame_times, duration, native_fps).
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None, [], np.zeros(0), 0.0, 30.0

    native_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if native_fps <= 1.0 or native_fps > 240.0:
        native_fps = 30.0

    est_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    est_dur = est_total / native_fps if est_total > 0 else 10.0

    # Keep ~12fps up to ~60s cleanly; scale smoothly only for ultra-long videos (>60s)
    eff_target_fps = target_fps if est_dur <= 60.0 else max(4.0, max_frames / max(1.0, est_dur))
    step = max(1, int(round(native_fps / eff_target_fps)))

    frames_rgb: list[np.ndarray] = []
    frames_yolo: list[np.ndarray] = []
    frame_times: list[float] = []

    raw_idx = 0
    last_pts = -1.0
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        pts_ms = float(cap.get(cv2.CAP_PROP_POS_MSEC))
        pts = pts_ms / 1000.0 if pts_ms >= 0.0 else (raw_idx / native_fps)
        if raw_idx > 0 and pts <= last_pts + 1e-4:
            pts = raw_idx / native_fps
        last_pts = pts

        if raw_idx % step == 0:
            rgb_full = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            frames_rgb.append(cv2.resize(rgb_full, (256, 256)))
            # Store 640px max side for sharp small-object YOLO predictions cleanly
            h, w = rgb_full.shape[:2]
            scale = 640.0 / max(h, w, 1)
            if scale < 1.0:
                frames_yolo.append(
                    cv2.resize(rgb_full, (max(64, int(w * scale)), max(64, int(h * scale))))
                )
            else:
                frames_yolo.append(rgb_full)
            frame_times.append(pts)
            if len(frames_rgb) >= max_frames:
                break
        raw_idx += 1

    cap.release()
    if len(frames_rgb) < 4:
        return None, [], np.zeros(0), 0.0, native_fps

    # Estimate true file duration accurately using raw_idx if loop finished, else est_dur
    duration = max(0.5, float(frame_times[-1]) + (step / native_fps), est_dur if raw_idx >= est_total else 0.0)
    return (
        np.stack(frames_rgb),
        frames_yolo,
        np.array(frame_times, dtype=np.float32),
        float(duration),
        float(native_fps),
    )


def _analyze_motion_kinematics(frames_rgb: np.ndarray, frame_times: np.ndarray) -> dict[str, Any]:
    """
    Compute frame differences, Farneback optical flow (separating camera egomotion from
    localized subject/limb motion), dominant motion region, and lower-half stride periodicity.
    """
    n = len(frames_rgb)
    if n < 2:
        return {
            "diffs": np.zeros(n, dtype=np.float32),
            "bot_diffs": np.zeros(n, dtype=np.float32),
            "top_diffs": np.zeros(n, dtype=np.float32),
            "flow_times": np.zeros(0, dtype=np.float32),
            "bg_flows": np.zeros(0, dtype=np.float32),
            "res_flows": np.zeros(0, dtype=np.float32),
            "flow_green_ratios": np.zeros(0, dtype=np.float32),
            "flow_bright_ratios": np.zeros(0, dtype=np.float32),
            "mean_diff": 0.0,
            "avg_top": 0.0,
            "avg_bot": 0.0,
            "mean_bg_flow": 0.0,
            "mean_res_flow": 0.0,
            "max_res_flow": 0.0,
            "bot_periodicity": 0.0,
            "cadence_hz": 0.0,
            "texture_energy": 0.0,
            "green_ratio": 0.0,
            "bright_clean_ratio": 0.0,
            "motion_intensity": "still",
            "camera_motion": "static",
            "dominant_region": "balanced",
        }

    grays = np.stack([cv2.cvtColor(cv2.resize(f, (128, 128)), cv2.COLOR_RGB2GRAY).astype(np.float32) for f in frames_rgb])
    delta = np.abs(grays[1:] - grays[:-1])

    diffs = np.zeros(n, dtype=np.float32)
    top_diffs = np.zeros(n, dtype=np.float32)
    bot_diffs = np.zeros(n, dtype=np.float32)

    diffs[1:] = np.mean(delta, axis=(1, 2))
    top_diffs[1:] = np.mean(delta[:, :64, :], axis=(1, 2))
    bot_diffs[1:] = np.mean(delta[:, 64:, :], axis=(1, 2))
    diffs[0], top_diffs[0], bot_diffs[0] = diffs[1], top_diffs[1], bot_diffs[1]

    # Sample Farneback optical flow across ~0.25s steps
    dt_mean = float(np.mean(np.diff(frame_times))) if len(frame_times) > 1 else 0.083
    flow_step = max(1, int(round(0.25 / max(0.02, dt_mean))))
    flow_times: list[float] = []
    bg_flows: list[float] = []
    res_flows: list[float] = []
    flow_green_ratios: list[float] = []
    flow_bright_ratios: list[float] = []

    grays_u8 = grays.astype(np.uint8)
    for i in range(0, n - flow_step, flow_step):
        flow = cv2.calcOpticalFlowFarneback(
            grays_u8[i], grays_u8[i + flow_step], None, 0.5, 2, 11, 2, 5, 1.1, 0
        )
        med_u = float(np.median(flow[..., 0]))
        med_v = float(np.median(flow[..., 1]))
        raw_mag = np.hypot(flow[..., 0], flow[..., 1])
        res_mag = np.hypot(flow[..., 0] - med_u, flow[..., 1] - med_v)
        flow_times.append(float(frame_times[min(n - 1, i + flow_step // 2)]))
        bg_flows.append(float(np.mean(raw_mag)))
        res_flows.append(float(np.percentile(res_mag, 85)))
        step_rgb = cv2.resize(frames_rgb[i], (96, 96))
        step_hsv = cv2.cvtColor(step_rgb, cv2.COLOR_RGB2HSV)
        s_h, s_s, s_v = step_hsv[..., 0], step_hsv[..., 1], step_hsv[..., 2]
        flow_green_ratios.append(float(np.mean((s_h >= 34) & (s_h <= 88) & (s_s >= 42) & (s_v >= 35))))
        flow_bright_ratios.append(float(np.mean((s_s <= 35) & (s_v >= 140))))

    mean_bg_flow = float(np.mean(bg_flows)) if bg_flows else 0.0
    mean_res_flow = float(np.mean(res_flows)) if res_flows else 0.0
    max_res_flow = float(np.max(res_flows)) if res_flows else 0.0

    # Autocorrelation stride cadence estimation on bottom-half difference signal
    bot_periodicity = 0.0
    cadence_hz = 0.0
    if len(bot_diffs) >= 16 and float(np.std(bot_diffs)) > 0.25:
        sig = bot_diffs - float(np.mean(bot_diffs))
        ac = np.correlate(sig, sig, mode="full")[len(sig) - 1 :]
        if ac[0] > 1e-6:
            ac = ac / ac[0]
            min_lag = max(2, int(round(0.25 / max(0.02, dt_mean))))  # up to ~4.0 Hz sprint
            max_lag = min(len(ac) - 1, int(round(1.4 / max(0.02, dt_mean))))  # down to ~0.7 Hz walk
            if max_lag > min_lag:
                sub = ac[min_lag : max_lag + 1]
                best_rel = int(np.argmax(sub))
                bot_periodicity = float(max(0.0, sub[best_rel]))
                lag_sec = (min_lag + best_rel) * dt_mean
                cadence_hz = float(1.0 / max(0.15, lag_sec))

    mid_gray = grays[n // 2]
    texture_energy = float(np.mean(np.abs(cv2.Laplacian(mid_gray, cv2.CV_32F))))

    # Objective HSV/surface color statistics sampled from middle frame (for evidence-based prompt grounding)
    mid_rgb = cv2.resize(frames_rgb[n // 2], (128, 128))
    mid_hsv = cv2.cvtColor(mid_rgb, cv2.COLOR_RGB2HSV)
    hue, sat, val = mid_hsv[..., 0], mid_hsv[..., 1], mid_hsv[..., 2]
    green_mask = (hue >= 34) & (hue <= 88) & (sat >= 42) & (val >= 35)
    bright_clean_mask = (sat <= 35) & (val >= 140)
    green_ratio = float(np.mean(green_mask))
    bright_clean_ratio = float(np.mean(bright_clean_mask))

    mean_diff = float(np.mean(diffs))
    avg_top = float(np.mean(top_diffs))
    avg_bot = float(np.mean(bot_diffs))

    if max_res_flow < 0.30 and mean_diff < 0.35:
        motion_intensity = "still"
    elif mean_diff < 2.2 and mean_res_flow < 1.5:
        motion_intensity = "low"
    elif mean_diff < 9.5 and mean_res_flow < 5.5:
        motion_intensity = "moderate"
    else:
        motion_intensity = "high"

    if mean_bg_flow >= 3.2:
        camera_motion = "strong_egomotion"
    elif mean_bg_flow >= 1.2:
        camera_motion = "moderate_pan"
    else:
        camera_motion = "static"

    if avg_bot > avg_top * 1.28:
        dominant_region = "lower"
    elif avg_top > avg_bot * 1.28:
        dominant_region = "upper"
    else:
        dominant_region = "balanced"

    return {
        "diffs": diffs,
        "bot_diffs": bot_diffs,
        "top_diffs": top_diffs,
        "flow_times": np.array(flow_times, dtype=np.float32),
        "bg_flows": np.array(bg_flows, dtype=np.float32),
        "res_flows": np.array(res_flows, dtype=np.float32),
        "flow_green_ratios": np.array(flow_green_ratios, dtype=np.float32),
        "flow_bright_ratios": np.array(flow_bright_ratios, dtype=np.float32),
        "mean_diff": mean_diff,
        "avg_top": avg_top,
        "avg_bot": avg_bot,
        "mean_bg_flow": mean_bg_flow,
        "mean_res_flow": mean_res_flow,
        "max_res_flow": max_res_flow,
        "bot_periodicity": bot_periodicity,
        "cadence_hz": cadence_hz,
        "texture_energy": texture_energy,
        "green_ratio": green_ratio,
        "bright_clean_ratio": bright_clean_ratio,
        "motion_intensity": motion_intensity,
        "camera_motion": camera_motion,
        "dominant_region": dominant_region,
    }


def _track_yolo_objects(
    frames_yolo: list[np.ndarray],
    frame_times: np.ndarray,
    motion: dict[str, Any],
    return_sightings: bool = False,
) -> dict[str, dict[str, Any]] | tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, float]]]]:
    """
    Run YOLOv8n across keyframes (evenly distributed + motion peaks) with imgsz=512,
    tracking bounding-box trajectories to differentiate stationary vs moving/bouncing objects
    and filter low-confidence single-frame hallucinations.
    """
    if _yolo_model is None or not frames_yolo:
        return ({}, {}) if return_sightings else {}

    n = len(frames_yolo)
    diffs = motion["diffs"]
    active_pool = np.where(diffs >= max(0.15, float(np.percentile(diffs, 20))))[0]
    pool = active_pool if len(active_pool) >= 6 else np.arange(n)
    k = min(14, len(pool))
    sample_idxs = sorted({int(i) for i in pool[np.linspace(0, len(pool) - 1, k, dtype=int)]})

    use_cuda = _free_cuda_mb() >= 450
    device_arg = 0 if use_cuda else "cpu"

    tracks: dict[str, dict[str, Any]] = {}
    try:
        for frame_idx in sample_idxs:
            rgb = frames_yolo[frame_idx]
            h, w = rgb.shape[:2]
            res = _yolo_model.predict(rgb, imgsz=512, conf=0.28, device=device_arg, verbose=False)[0]
            if res.boxes is None:
                continue

            # Keep highest-confidence detection per class per frame for trajectory tracking
            best_in_frame: dict[str, tuple[float, float, float, float]] = {}
            for box in res.boxes:
                cls_name = _yolo_model.names[int(box.cls[0])].lower()
                conf = float(box.conf[0])
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                xc = ((x1 + x2) * 0.5) / max(1.0, float(w))
                yc = ((y1 + y2) * 0.5) / max(1.0, float(h))
                area = ((x2 - x1) * (y2 - y1)) / max(1.0, float(w * h))
                if cls_name not in best_in_frame or conf > best_in_frame[cls_name][0]:
                    best_in_frame[cls_name] = (conf, xc, yc, area)

            t_sec = float(frame_times[frame_idx])
            for cls_name, (conf, xc, yc, area) in best_in_frame.items():
                entry = tracks.setdefault(
                    cls_name,
                    {
                        "confs": [],
                        "times": [],
                        "xs": [],
                        "ys": [],
                        "areas": [],
                    },
                )
                entry["confs"].append(conf)
                entry["times"].append(t_sec)
                entry["xs"].append(xc)
                entry["ys"].append(yc)
                entry["areas"].append(area)
    finally:
        if use_cuda:
            try:
                _yolo_model.to("cpu")
            except Exception:
                pass
            torch.cuda.empty_cache()

    grounded: dict[str, dict[str, Any]] = {}
    min_req_frames = max(2, int(round(len(sample_idxs) * 0.22)))

    for cls_name, info in tracks.items():
        count = len(info["confs"])
        max_conf = float(max(info["confs"]))
        mean_conf = float(np.mean(info["confs"]))
        presence_ratio = count / max(1, len(sample_idxs))

        # Suppress weak sporadic hallucinations (e.g., 1-2 frame background false positives)
        if not ((count >= min_req_frames and max_conf >= 0.34) or max_conf >= 0.78):
            continue

        xs = np.array(info["xs"], dtype=np.float32)
        ys = np.array(info["ys"], dtype=np.float32)
        areas = np.array(info["areas"], dtype=np.float32)

        step_disp = (
            np.hypot(np.diff(xs), np.diff(ys))
            if count >= 2
            else np.zeros(0, dtype=np.float32)
        )
        mean_disp = float(np.mean(step_disp)) if len(step_disp) else 0.0
        max_disp = float(np.max(step_disp)) if len(step_disp) else 0.0
        area_span = float(np.max(areas) - np.min(areas)) if count >= 2 else 0.0

        # Count vertical direction reversals (characteristic of bouncing balls/objects)
        bounce_reversals = 0
        if count >= 4:
            dy = np.diff(ys)
            for j in range(1, len(dy)):
                if (dy[j - 1] > 0.015 and dy[j] < -0.015) or (dy[j - 1] < -0.015 and dy[j] > 0.015):
                    bounce_reversals += 1

        if bounce_reversals >= 1 and cls_name == "sports ball":
            motion_state = "bouncing"
        elif max_disp >= 0.025 or area_span >= 0.025 or motion["mean_bg_flow"] >= 1.2:
            motion_state = "moving"
        elif count >= 2 and max_disp < 0.012 and motion["mean_res_flow"] < 0.45:
            motion_state = "stationary"
        else:
            motion_state = "active" if motion["mean_res_flow"] >= 0.6 else "stationary"

        grounded[cls_name] = {
            "label": cls_name,
            "count": count,
            "presence_ratio": round(presence_ratio, 3),
            "max_conf": round(max_conf, 3),
            "mean_conf": round(mean_conf, 3),
            "mean_xc": round(float(np.mean(xs)), 3),
            "mean_yc": round(float(np.mean(ys)), 3),
            "mean_area": round(float(np.mean(areas)), 4),
            "mean_disp": round(mean_disp, 4),
            "max_disp": round(max_disp, 4),
            "bounce_reversals": bounce_reversals,
            "motion_state": motion_state,
        }

    sightings_by_class: dict[str, list[dict[str, float]]] = {}
    for cls_name, info in tracks.items():
        sightings_by_class[cls_name] = [
            {
                "t": round(float(t), 3),
                "conf": round(float(c), 3),
                "xc": round(float(x), 3),
                "yc": round(float(y), 3),
                "area": round(float(a), 4),
            }
            for t, c, x, y, a in zip(
                info["times"], info["confs"], info["xs"], info["ys"], info["areas"]
            )
        ]

    if return_sightings:
        return grounded, sightings_by_class
    return grounded


def _run_temporal_r3d18(
    frames_rgb: np.ndarray,
    frame_times: np.ndarray,
    motion: dict[str, Any],
    return_raw: bool = False,
) -> (
    tuple[np.ndarray, list[dict[str, Any]]]
    | tuple[np.ndarray, list[dict[str, Any]], np.ndarray, list[tuple[float, float, float]]]
):
    """
    Run R3D-18 on sequential real-time ~1.25s sliding windows spanning the full video,
    batched on CUDA (when headroom allows) then immediately offloaded back to CPU.
    Returns (weighted_mean_probs[400], per_window_summaries[, all_probs, win_meta]).
    """
    n = len(frames_rgb)
    if n < 6:
        empty_mean = np.zeros(len(_r3d_categories), dtype=np.float32)
        if return_raw:
            return empty_mean, [], np.zeros((0, len(_r3d_categories)), dtype=np.float32), []
        return empty_mean, []

    diffs = motion["diffs"]
    eff_fps = max(2.0, float(len(frames_rgb)) / max(0.5, float(frame_times[-1] - frame_times[0] + 0.08)))
    win_frames = max(12, min(n, int(round(eff_fps * 1.25))))
    stride_frames = max(6, int(round(eff_fps * 0.95)))

    if n <= win_frames:
        starts = [0]
    else:
        starts = list(range(0, n - win_frames + 1, stride_frames))
        if starts[-1] < n - win_frames:
            starts.append(n - win_frames)
        # Keep compute bounded cleanly for very long videos while preserving full span
        if len(starts) > 28:
            picks = np.linspace(0, len(starts) - 1, 28, dtype=int)
            starts = [starts[int(i)] for i in picks]

    clips: list[torch.Tensor] = []
    win_meta: list[tuple[float, float, float]] = []
    for s in starts:
        e = min(n - 1, s + win_frames - 1)
        idxs = np.linspace(s, e, 16, dtype=int)
        clip_arr = np.stack([frames_rgb[int(i)] for i in idxs])
        tensor = _r3d_preprocess(torch.from_numpy(clip_arr).permute(0, 3, 1, 2))
        clips.append(tensor)
        w_diff = float(np.mean(diffs[s : e + 1]))
        win_meta.append((float(frame_times[s]), float(frame_times[e]), w_diff))

    batch_tensor = torch.stack(clips, dim=0)  # [W, C, 16, 112, 112]
    use_cuda = _free_cuda_mb() >= 650
    run_device = torch.device("cuda" if use_cuda else "cpu")

    probs_list: list[np.ndarray] = []
    try:
        _r3d_model.to(run_device)
        batch_size = 8 if use_cuda else 4
        with torch.inference_mode():
            for i in range(0, len(batch_tensor), batch_size):
                sub = batch_tensor[i : i + batch_size].to(run_device)
                if use_cuda:
                    with torch.amp.autocast("cuda"):
                        logits = _r3d_model(sub)
                else:
                    logits = _r3d_model(sub)
                p = torch.softmax(logits.float(), dim=1).cpu().numpy()
                probs_list.append(p)
    finally:
        _r3d_model.to("cpu")
        if use_cuda:
            torch.cuda.empty_cache()

    all_probs = np.concatenate(probs_list, axis=0)  # [W, 400]

    # Weight windows softly by motion so frozen intro frames don't erase brief key actions,
    # while keeping uniform weighting when the clip is mostly calm.
    raw_weights = np.array([max(0.18, m) for _, _, m in win_meta], dtype=np.float32)
    if float(np.max(raw_weights)) <= 0.4:
        raw_weights = np.ones_like(raw_weights)
    norm_weights = raw_weights / np.sum(raw_weights)

    weighted_mean = np.sum(all_probs * norm_weights[:, None], axis=0)

    window_summaries: list[dict[str, Any]] = []
    for w_idx, (ts, te, w_diff) in enumerate(win_meta):
        p_vec = all_probs[w_idx]
        top_i = int(np.argmax(p_vec))
        window_summaries.append(
            {
                "start": round(ts, 2),
                "end": round(te, 2),
                "motion": round(w_diff, 3),
                "top_action": _r3d_categories[top_i],
                "top_conf": round(float(p_vec[top_i]), 4),
            }
        )

    if return_raw:
        return weighted_mean, window_summaries, all_probs, win_meta
    return weighted_mean, window_summaries


def _compute_cluster_scores(avg_probs: np.ndarray) -> dict[str, float]:
    scores: dict[str, float] = {}
    for cluster_name, cfg in SEMANTIC_CLUSTERS.items():
        total = 0.0
        for member in cfg["members"]:
            idx = _r3d_cat_to_idx.get(member)
            if idx is not None:
                total += float(avg_probs[idx])
        scores[cluster_name] = total
    return scores


def analyze_video(video_path: Path | str, include_signals: bool = False) -> dict | None:
    """
    Analyze video actions, tracked objects, motion kinematics, and genuine model uncertainty.
    Returns structured dict backwards-compatible with main.py plus top_predictions,
    detected_objects, visual_context, and uncertainty metadata.
    When include_signals=True, attaches internal `_signals` for Stage 4 temporal event detection
    without extra decoding or GPU passes.
    """
    video_path = Path(video_path)
    print("\nAnalysing video actions & visual context (Stage 2)...")

    frames_rgb, frames_yolo, frame_times, duration, native_fps = _decode_video_timeline(video_path)
    if frames_rgb is None or len(frames_rgb) < 4:
        print("Could not decode enough frames from video!")
        return None

    motion = _analyze_motion_kinematics(frames_rgb, frame_times)
    if include_signals:
        objects, yolo_sightings = _track_yolo_objects(frames_yolo, frame_times, motion, return_sightings=True)
        avg_probs, window_summaries, all_probs, win_meta = _run_temporal_r3d18(
            frames_rgb, frame_times, motion, return_raw=True
        )
    else:
        objects = _track_yolo_objects(frames_yolo, frame_times, motion)
        avg_probs, window_summaries = _run_temporal_r3d18(frames_rgb, frame_times, motion)
        yolo_sightings = {}
        all_probs = np.zeros((0, len(_r3d_categories)), dtype=np.float32)
        win_meta = []
    cluster_scores = _compute_cluster_scores(avg_probs)

    # Top raw R3D-18 predictions cleanly extracted
    top_indices = np.argsort(-avg_probs)[:8]
    raw_top = [(_r3d_categories[int(i)], float(avg_probs[int(i)])) for i in top_indices]

    has_ball = "sports ball" in objects
    has_sport_gear = any(c in objects for c in SPORT_EQUIPMENT_CLASSES)
    has_person = "person" in objects
    has_dog = "dog" in objects
    has_bird = "bird" in objects
    tracked_vehicles = [objects[v] for v in VEHICLE_YOLO_CLASSES if v in objects]
    has_vehicle = len(tracked_vehicles) > 0
    vehicle_is_moving = any(v["motion_state"] in ("moving", "active") for v in tracked_vehicles) or (
        has_vehicle and (motion["mean_bg_flow"] >= 0.85 or motion["mean_res_flow"] >= 0.65)
    )

    suppression_notes: list[str] = []
    scene_cues: list[str] = []

    if motion["motion_intensity"] == "still":
        scene_cues.append("near-static camera and minimal object movement")
    else:
        scene_cues.append(f"{motion['motion_intensity']} visual motion ({motion['dominant_region']} region)")
        if motion["camera_motion"] != "static":
            scene_cues.append(f"camera motion: {motion['camera_motion'].replace('_', ' ')}")

    if motion["bot_periodicity"] >= 0.42:
        scene_cues.append(
            f"periodic lower-frame stride rhythm (~{motion['cadence_hz']:.2f} Hz, corr={motion['bot_periodicity']:.2f})"
        )

    for obj_name, obj_info in sorted(objects.items()):
        scene_cues.append(
            f"{obj_name} ({obj_info['motion_state']}, conf={obj_info['max_conf']:.2f}, frames={obj_info['count']})"
        )

    # Build grounded candidate rankings for fusion & honest top-5 reporting
    effective_probs = avg_probs.copy()
    if not has_sport_gear:
        suppressed_mass = 0.0
        for lbl in BALL_SPORT_CLASSES:
            idx = _r3d_cat_to_idx.get(lbl)
            if idx is not None and effective_probs[idx] > 0.05:
                suppressed_mass += float(effective_probs[idx])
                effective_probs[idx] *= 0.08  # heavily penalize ball-sport hallucination without sports gear
        if suppressed_mass >= 0.15:
            suppression_notes.append(
                f"Down-weighted ball-sport predictions ({suppressed_mass:.1%}) because YOLOv8n detected no ball or sport equipment across sampled frames."
            )

    eff_top_indices = np.argsort(-effective_probs)[:6]
    eff_best_label = _r3d_categories[int(eff_top_indices[0])]
    eff_best_conf = float(effective_probs[int(eff_top_indices[0])])
    top2_conf = float(effective_probs[int(eff_top_indices[1])]) if len(eff_top_indices) > 1 else 0.0

    action = eff_best_label.title()
    confidence = eff_best_conf
    event_mode = "discrete"

    best_cluster_name = max(cluster_scores, key=lambda k: cluster_scores[k]) if cluster_scores else ""
    best_cluster_score = cluster_scores.get(best_cluster_name, 0.0)

    # Check ball-person fusion guard so round gloves/bags don't override strong non-ball Kinetics clusters
    ball_cands = [
        (_r3d_categories[i], float(avg_probs[i]))
        for i in top_indices
        if _r3d_categories[i].lower() in BALL_SPORT_CLASSES
    ]
    ball_top_prob = ball_cands[0][1] if ball_cands else 0.0
    strong_nonball_cluster = best_cluster_score >= 0.45 and best_cluster_name in (
        "Boxing / Punching",
        "Hand Drumming / Percussion",
        "Playing Guitar",
        "Chopping / Impact Tool",
        "Cooking / Frying",
    )
    use_ball_person_rule = has_ball and has_person and (
        ball_top_prob >= 0.25
        or (objects["sports ball"]["max_conf"] >= 0.78 and not strong_nonball_cluster)
    )
    if has_ball and has_person and not use_ball_person_rule:
        suppression_notes.append(
            f"Ignored moderate round-object detection (sports ball={objects['sports ball']['max_conf']:.2f}) because spatio-temporal motion strongly matched {best_cluster_name or eff_best_label}."
        )

    detector_agreement: float | None = None

    # --- Principled Cross-Signal Fusion (NO artificial confidence inflation or hardcoded walk fallback) ---
    if has_ball and not has_person and objects["sports ball"]["motion_state"] in ("bouncing", "moving", "active"):
        ball_obj = objects["sports ball"]
        action = "Bouncing Soccer Ball"
        confidence = min(0.93, 0.55 * ball_obj["mean_conf"] + 0.45 * max(eff_best_conf, 0.45))
        detector_agreement = ball_obj["presence_ratio"]
        event_mode = "discrete"

    elif use_ball_person_rule:
        if ball_cands and ball_cands[0][1] >= 0.30:
            action = ball_cands[0][0].title()
            confidence = min(0.98, 0.70 * ball_cands[0][1] + 0.30 * objects["sports ball"]["max_conf"])
        else:
            action = "Kicking / Passing Ball"
            confidence = min(0.84, 0.55 * objects["sports ball"]["mean_conf"] + 0.25 * objects["person"]["mean_conf"])
        detector_agreement = objects["sports ball"]["presence_ratio"]
        event_mode = "discrete"

    elif has_vehicle:
        veh_labels = {v["label"] for v in tracked_vehicles}
        veh_conf = max(v["mean_conf"] for v in tracked_vehicles)
        detector_agreement = max(v["presence_ratio"] for v in tracked_vehicles)
        r3d_drive = cluster_scores.get("Vehicle Driving", 0.0)
        if vehicle_is_moving:
            if "train" in veh_labels:
                action = "Train Moving"
                confidence = min(0.92, 0.65 * veh_conf + 0.35 * min(1.0, motion["mean_bg_flow"] / 3.0))
            elif "motorcycle" in veh_labels and "car" not in veh_labels:
                action = "Motorcycle Driving"
                confidence = min(0.95, 0.55 * r3d_drive + 0.45 * veh_conf if r3d_drive > 0.2 else 0.72 * veh_conf)
            else:
                action = "Vehicle Driving"
                confidence = min(0.96, 0.55 * max(r3d_drive, eff_best_conf) + 0.45 * veh_conf)
            event_mode = "continuous"
        else:
            action = "Stationary Vehicle"
            confidence = min(0.85, 0.85 * veh_conf)
            event_mode = "continuous"
            suppression_notes.append("Vehicle detected but optical flow and bbox displacement indicate a stationary vehicle.")

    elif motion["motion_intensity"] == "still":
        action = "Near-Static Scene"
        confidence = max(0.35, min(0.75, 1.0 - motion["max_res_flow"]))
        event_mode = "discrete"

    elif best_cluster_name == "Boxing / Punching" and best_cluster_score >= 0.40:
        action = "Boxing / Punching"
        confidence = min(0.95, best_cluster_score)
        event_mode = "discrete"

    elif best_cluster_name == "Hand Drumming / Percussion" and best_cluster_score >= 0.32 and motion["bot_periodicity"] < 0.50:
        action = "Hand Drumming / Percussion"
        confidence = min(0.92, best_cluster_score)
        event_mode = "discrete"

    elif (
        cluster_scores.get("Running / Jogging", 0.0) >= 0.35
        or (
            motion["bot_periodicity"] >= 0.48
            and motion["cadence_hz"] >= 2.25
            and motion["mean_res_flow"] >= 3.2
            and not has_vehicle
        )
    ):
        action = "Running"
        confidence = min(0.90, max(cluster_scores.get("Running / Jogging", 0.0), 0.45 * motion["bot_periodicity"] + 0.25))
        event_mode = "discrete"

    elif (
        cluster_scores.get("Walking / Footsteps", 0.0) >= 0.32
        or (
            # Grounded POV or gait footsteps ONLY when strong lower/textured gait rhythm exists AND ball sport was suppressed
            suppression_notes
            and motion["bot_periodicity"] >= 0.46
            and motion["mean_bg_flow"] >= 2.5
            and motion["dominant_region"] in ("lower", "balanced")
            and motion["avg_bot"] >= motion["avg_top"] * 0.85
        )
    ):
        action = "Walking on Pavement" if motion["texture_energy"] >= 35.0 else "Walking"
        confidence = min(
            0.84,
            max(
                cluster_scores.get("Walking / Footsteps", 0.0),
                0.55 * motion["bot_periodicity"] + 0.22 * min(1.0, motion["mean_bg_flow"] / 4.5),
            ),
        )
        event_mode = "discrete"

    elif eff_best_conf < 0.30 and has_dog:
        action = "Dog Activity"
        confidence = round(objects["dog"]["mean_conf"] * 0.85, 4)
        event_mode = "discrete"
    elif eff_best_conf < 0.30 and has_bird:
        action = "Bird Activity"
        confidence = round(objects["bird"]["mean_conf"] * 0.85, 4)
        event_mode = "continuous"
    else:
        # Honest direct R3D-18 output preserving true confidence without inflation
        action = eff_best_label.title()
        confidence = eff_best_conf
        event_mode = "continuous" if any(k in eff_best_label.lower() for k in CONTINUOUS_KINETICS_HINTS) else "discrete"

    # --- Genuine Uncertainty Evaluation ---
    p_top15 = np.sort(effective_probs)[::-1][:15]
    p_sum = float(np.sum(p_top15))
    if p_sum > 1e-8:
        probs_norm = p_top15 / p_sum
        probs_nz = probs_norm[probs_norm > 1e-9]
        norm_entropy = float(-np.sum(probs_nz * np.log(probs_nz)) / np.log(max(2, len(p_top15))))
    else:
        norm_entropy = 1.0

    # Temporal agreement: fraction of windows whose top R3D prediction aligns with the winning action or cluster
    win_agree_count = 0
    cluster_members = SEMANTIC_CLUSTERS.get(action, {}).get("members", set())
    action_tokens = {tok for tok in action.lower().replace("/", " ").split() if len(tok) > 2}
    for w in window_summaries:
        w_lbl = w["top_action"].lower()
        if (
            w_lbl in cluster_members
            or any(tok in w_lbl for tok in action_tokens)
            or (suppression_notes and w_lbl in BALL_SPORT_CLASSES and action.startswith("Walking"))
        ):
            win_agree_count += 1
    temporal_agreement = (win_agree_count / len(window_summaries)) if window_summaries else 0.0
    if detector_agreement is not None:
        temporal_agreement = max(temporal_agreement, float(detector_agreement))
    top_margin = max(0.0, float(confidence - top2_conf))

    uncertainty_reasons: list[str] = []
    if confidence < 0.45:
        uncertainty_reasons.append(f"Low fused model confidence ({confidence:.1%})")
    if norm_entropy > 0.72:
        uncertainty_reasons.append(f"High class probability entropy ({norm_entropy:.2f})")
    if len(window_summaries) >= 2 and temporal_agreement < 0.45:
        uncertainty_reasons.append(f"Inconsistent predictions across temporal windows ({temporal_agreement:.0%} agreement)")
    if top_margin < 0.14 and confidence < 0.72:
        uncertainty_reasons.append(f"Small margin over runner-up class ({top_margin:.1%})")
    if suppression_notes:
        uncertainty_reasons.append("Primary R3D-18 score conflicted with YOLO object grounding")

    if confidence < 0.42 or (temporal_agreement < 0.35 and confidence < 0.65) or (norm_entropy > 0.80 and temporal_agreement < 0.55):
        uncertainty_level = "high"
        is_uncertain = True
    elif confidence < 0.68 or len(uncertainty_reasons) >= 2:
        uncertainty_level = "moderate"
        is_uncertain = True
    else:
        uncertainty_level = "low"
        is_uncertain = False

    # Construct transparent Top-5 predictions list
    top_predictions = []
    seen_labels = set()
    for lbl, r3d_prob in raw_top[:5]:
        eff_prob = float(effective_probs[_r3d_cat_to_idx[lbl.lower()]])
        if lbl.lower() not in seen_labels:
            seen_labels.add(lbl.lower())
            top_predictions.append(
                {
                    "label": lbl.title(),
                    "confidence": round(eff_prob, 4),
                    "raw_r3d_confidence": round(r3d_prob, 4),
                    "source": "r3d_18_downweighted" if abs(eff_prob - r3d_prob) > 0.02 else "r3d_18",
                }
            )
    if action.lower() not in seen_labels:
        top_predictions.insert(
            0,
            {
                "label": action,
                "confidence": round(float(confidence), 4),
                "raw_r3d_confidence": round(float(raw_top[0][1]), 4) if raw_top else 0.0,
                "source": "multisignal_fusion",
            },
        )
        top_predictions = top_predictions[:5]

    visual_context = {
        "duration_seconds": round(duration, 2),
        "native_fps": round(native_fps, 2),
        "sampled_frames": int(len(frames_rgb)),
        "windows_evaluated": int(len(window_summaries)),
        "camera_motion": motion["camera_motion"],
        "motion_intensity": motion["motion_intensity"],
        "dominant_motion_region": motion["dominant_region"],
        "mean_bg_flow": round(motion["mean_bg_flow"], 3),
        "mean_res_flow": round(motion["mean_res_flow"], 3),
        "bot_periodicity": round(motion["bot_periodicity"], 3),
        "cadence_hz": round(motion["cadence_hz"], 2),
        "texture_energy": round(motion["texture_energy"], 2),
        "green_ratio": round(motion["green_ratio"], 3),
        "bright_clean_ratio": round(motion["bright_clean_ratio"], 3),
        "scene_cues": scene_cues,
        "suppression_notes": suppression_notes,
        "window_timeline": window_summaries,
    }

    uncertainty = {
        "is_uncertain": is_uncertain,
        "level": uncertainty_level,
        "entropy": round(norm_entropy, 3),
        "top_margin": round(top_margin, 4),
        "temporal_agreement": round(temporal_agreement, 3),
        "reasons": uncertainty_reasons,
    }

    detected_objects_list = [objects[k] for k in sorted(objects.keys())]

    foley_prompt, event_mode, prompt_details = generate_foley_prompt(
        action=action,
        confidence=float(confidence),
        event_mode=event_mode,
        top_predictions=top_predictions,
        detected_objects=detected_objects_list,
        visual_context=visual_context,
        uncertainty=uncertainty,
    )

    print("Tracked YOLO objects:", [(o["label"], o["motion_state"], o["max_conf"]) for o in detected_objects_list])
    print("Top R3D-18 raw:", [(lbl, f"{c * 100:.1f}%") for lbl, c in raw_top[:5]])
    print(f"Resolved action: {action} ({confidence * 100:.1f}%, uncertainty={uncertainty_level}, mode={event_mode})")
    print(f"Dynamic prompt ({prompt_details['strategy']}): {foley_prompt}")

    out = {
        "action": action,
        "confidence": float(round(confidence, 4)),
        "foley_prompt": foley_prompt,
        "event_mode": event_mode,
        "objects": sorted(objects.keys()),
        "top_predictions": top_predictions,
        "detected_objects": detected_objects_list,
        "visual_context": visual_context,
        "uncertainty": uncertainty,
        "prompt_details": prompt_details,
    }
    if include_signals:
        out["_signals"] = {
            "duration": float(duration),
            "native_fps": float(native_fps),
            "frame_times": frame_times,
            "diffs": motion["diffs"],
            "bot_diffs": motion["bot_diffs"],
            "top_diffs": motion["top_diffs"],
            "flow_times": motion["flow_times"],
            "bg_flows": motion["bg_flows"],
            "res_flows": motion["res_flows"],
            "flow_green_ratios": motion["flow_green_ratios"],
            "flow_bright_ratios": motion["flow_bright_ratios"],
            "window_probs": all_probs,
            "win_meta": win_meta,
            "yolo_sightings": yolo_sightings,
        }
    return out


def recognize_action(video_path):
    """Backwards-compatible wrapper returning (action, confidence)."""
    res = analyze_video(video_path)
    if res is None:
        return None
    return res["action"], res["confidence"]
