"""
Stage 4 Temporal Event Detection Module for MIMIC.

Segments decoded Stage 2 multi-signal video timelines (R3D-18 sliding window
probabilities, Farneback camera/residual optical flow, 12 Hz motion curves, and
time-localized YOLOv8n object trajectories) into ordered, non-fabricated events
with start/end timestamps, physical onset peak timestamps, confidence &
uncertainty scores, and event-specific Stage 3 dynamic Foley prompts.

Requires ZERO extra model downloads and ZERO extra GPU passes when called with
Stage 2 `_signals` from `action_recognition.analyze_video(..., include_signals=True)`.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np

import action_recognition as ar
from foley_prompt_generator import generate_foley_prompt


CONTINUOUS_FAMILY_KEYS = {
    "vehicle_driving",
    "motorcycle_driving",
    "train_moving",
    "stationary_vehicle",
    "guitar",
    "cooking_frying",
    "water_ambience",
    "weather_ambience",
    "bird_ambience",
    "near_static_ambience",
}


def _canonical_family(action_lower: str) -> str:
    act = (action_lower or "").strip().lower()
    if any(k in act for k in ("walk", "footstep", "march", "tap dancing", "pushing cart")):
        return "walking_footsteps"
    if any(k in act for k in ("run", "jog", "sprint")):
        return "running_footsteps"
    if any(k in act for k in ("bouncing", "soccer ball", "basketball", "kicking", "passing ball")):
        return "ball_bounce_sport"
    if any(k in act for k in ("tennis", "badminton")):
        return "racquet_sport"
    if any(k in act for k in ("boxing", "punch", "slap")):
        return "boxing_punching"
    if any(k in act for k in ("drum", "percussion", "tapping pen", "clapping", "applaud")):
        return "hand_percussion"
    if "train" in act:
        return "train_moving"
    if "motorcycle" in act:
        return "motorcycle_driving"
    if "stationary vehicle" in act:
        return "stationary_vehicle"
    if any(k in act for k in ("vehicle", "driving", "tractor")):
        return "vehicle_driving"
    if "guitar" in act:
        return "guitar"
    if any(k in act for k in ("fry", "cook")):
        return "cooking_frying"
    if any(k in act for k in ("rain", "wind", "thunder")):
        return "weather_ambience"
    if any(k in act for k in ("water", "wash", "swim", "surf", "splash", "pool")):
        return "water_ambience"
    if any(k in act for k in ("chop", "carv", "cut")):
        return "chopping_impact"
    if any(k in act for k in ("unbox", "opening present", "opening bottle", "door")):
        return "object_open_close"
    if "bird" in act:
        return "bird_ambience"
    if "dog" in act:
        return "dog_activity"
    if "near-static" in act or "pause" in act:
        return "near_static_ambience"
    return act.replace(" ", "_").replace("/", "_") or "general_action"


def _local_stride_periodicity(
    bot_diffs: np.ndarray,
    frame_times: np.ndarray,
    t_start: float,
    t_end: float,
    all_diffs: np.ndarray | None = None,
) -> tuple[float, float]:
    """Measure bottom-half periodic stride autocorrelation around [t_start, t_end] without crossing static pauses."""
    pad = 1.15 if (t_end - t_start) < 2.6 else 0.25
    mask = (frame_times >= (t_start - pad)) & (frame_times <= (t_end + pad))
    if all_diffs is not None and len(all_diffs) == len(bot_diffs):
        in_core = (frame_times >= t_start) & (frame_times <= t_end)
        # Exclude frozen/pause frames outside core window so hard cut edges don't induce harmonic artifacts
        active = (all_diffs >= 0.35) | in_core
        mask = mask & active
    seg = bot_diffs[mask]
    ts = frame_times[mask]
    if len(seg) < 12 or float(np.std(seg)) <= 0.25 or len(ts) < 2:
        return 0.0, 0.0

    dt_mean = float(np.mean(np.diff(ts)))
    sig = seg - float(np.mean(seg))
    ac = np.correlate(sig, sig, mode="full")[len(sig) - 1 :]
    if ac[0] <= 1e-6:
        return 0.0, 0.0
    ac = ac / ac[0]
    min_lag = max(2, int(round(0.25 / max(0.02, dt_mean))))
    max_lag = min(len(ac) - 1, int(round(1.35 / max(0.02, dt_mean))))
    if max_lag <= min_lag:
        return 0.0, 0.0

    sub = ac[min_lag : max_lag + 1]
    best_rel = int(np.argmax(sub))
    periodicity = float(max(0.0, sub[best_rel]))
    cadence_hz = float(1.0 / max(0.15, (min_lag + best_rel) * dt_mean))
    return periodicity, cadence_hz


def _summarize_local_yolo(
    yolo_sightings: dict[str, list[dict[str, float]]],
    t_start: float,
    t_end: float,
    w_bg_flow: float,
    w_res_flow: float,
    margin: float = 0.35,
) -> dict[str, dict[str, Any]]:
    """Aggregate time-localized YOLO detections inside [t_start - margin, t_end + margin]."""
    local_objects: dict[str, dict[str, Any]] = {}
    lo = t_start - margin
    hi = t_end + margin

    for cls_name, pts in yolo_sightings.items():
        seg = [p for p in pts if lo <= p["t"] <= hi]
        if not seg:
            continue
        in_core = sum(1 for p in seg if (t_start - 0.15) <= p["t"] <= (t_end + 0.15))
        # Prevent adjacent-scene vehicle bleed from across hard cuts without at least 1 core sighting
        if cls_name in ar.VEHICLE_YOLO_CLASSES and in_core == 0:
            continue
        confs = [p["conf"] for p in seg]
        max_conf = float(max(confs))
        mean_conf = float(np.mean(confs))
        # Reject isolated weak single detection to suppress spurious label bleed
        if not ((len(seg) >= 2 and max_conf >= 0.34) or max_conf >= 0.65):
            continue

        xs = np.array([p["xc"] for p in seg], dtype=np.float32)
        ys = np.array([p["yc"] for p in seg], dtype=np.float32)
        areas = np.array([p["area"] for p in seg], dtype=np.float32)
        disp = np.hypot(np.diff(xs), np.diff(ys)) if len(seg) >= 2 else np.zeros(0, dtype=np.float32)
        mean_disp = float(np.mean(disp)) if len(disp) else 0.0
        max_disp = float(np.max(disp)) if len(disp) else 0.0
        area_span = float(np.max(areas) - np.min(areas)) if len(seg) >= 2 else 0.0

        bounce_reversals = 0
        if len(seg) >= 3:
            dy = np.diff(ys)
            for j in range(1, len(dy)):
                if (dy[j - 1] > 0.015 and dy[j] < -0.015) or (dy[j - 1] < -0.015 and dy[j] > 0.015):
                    bounce_reversals += 1

        if bounce_reversals >= 1 and cls_name == "sports ball":
            mstate = "bouncing"
        elif max_disp >= 0.025 or area_span >= 0.025 or w_bg_flow >= 1.2 or w_res_flow >= 0.9:
            mstate = "moving"
        elif len(seg) >= 2 and max_disp < 0.012 and w_res_flow < 0.45:
            mstate = "stationary"
        else:
            mstate = "active" if w_res_flow >= 0.55 else "stationary"

        # Prefer core sightings within the tighter window span for presence estimation
        in_core = sum(1 for p in seg if t_start - 0.25 <= p["t"] <= t_end + 0.25)
        local_objects[cls_name] = {
            "label": cls_name,
            "count": len(seg),
            "in_core": in_core,
            "presence_ratio": round(min(1.0, len(seg) / 3.0), 3),
            "max_conf": round(max_conf, 3),
            "mean_conf": round(mean_conf, 3),
            "mean_disp": round(mean_disp, 4),
            "max_disp": round(max_disp, 4),
            "bounce_reversals": bounce_reversals,
            "motion_state": mstate,
        }

    return local_objects


def _classify_window(
    w_idx: int,
    ts: float,
    te: float,
    p_vec: np.ndarray,
    signals: dict[str, Any],
    global_analysis: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate a single ~1.25s temporal window using Stage 2 multi-signal rules."""
    frame_times = signals["frame_times"]
    diffs = signals["diffs"]
    bot_diffs = signals["bot_diffs"]
    top_diffs = signals["top_diffs"]
    flow_times = signals["flow_times"]
    bg_flows = signals["bg_flows"]
    res_flows = signals["res_flows"]
    green_arr = signals.get("flow_green_ratios", np.zeros(0, dtype=np.float32))
    bright_arr = signals.get("flow_bright_ratios", np.zeros(0, dtype=np.float32))

    fmask = (frame_times >= ts) & (frame_times <= te)
    core_fmask = (frame_times >= ts + 0.14) & (frame_times <= te - 0.14)
    w_diff = float(np.mean(diffs[fmask])) if np.any(fmask) else 0.0
    w_diff_p50 = float(np.percentile(diffs[fmask], 50)) if np.any(fmask) else 0.0
    w_diff_p65 = float(np.percentile(diffs[fmask], 65)) if np.any(fmask) else 0.0
    w_core_diff_p75 = float(np.percentile(diffs[core_fmask], 75)) if int(np.sum(core_fmask)) >= 4 else w_diff_p65
    w_bot = float(np.mean(bot_diffs[fmask])) if np.any(fmask) else 0.0
    w_top = float(np.mean(top_diffs[fmask])) if np.any(fmask) else 0.0

    omask = (flow_times >= ts - 0.18) & (flow_times <= te + 0.18) if len(flow_times) else np.zeros(0, dtype=bool)
    core_omask = (flow_times >= ts + 0.05) & (flow_times <= te - 0.05) if len(flow_times) else np.zeros(0, dtype=bool)
    if not np.any(core_omask):
        core_omask = omask
    w_bg_flow = float(np.mean(bg_flows[omask])) if len(flow_times) and np.any(omask) else 0.0
    w_res_flow = float(np.mean(res_flows[omask])) if len(flow_times) and np.any(omask) else 0.0
    w_max_res = float(np.max(res_flows[omask])) if len(flow_times) and np.any(omask) else 0.0
    w_core_res_med = float(np.median(res_flows[core_omask])) if len(flow_times) and np.any(core_omask) else w_res_flow
    w_green = float(np.mean(green_arr[omask])) if len(green_arr) and np.any(omask) else float(global_analysis["visual_context"].get("green_ratio", 0.0))
    w_bright = float(np.mean(bright_arr[omask])) if len(bright_arr) and np.any(omask) else float(global_analysis["visual_context"].get("bright_clean_ratio", 0.0))

    w_periodicity, w_cadence = _local_stride_periodicity(bot_diffs, frame_times, ts, te, all_diffs=diffs)
    local_objects = _summarize_local_yolo(signals["yolo_sightings"], ts, te, w_bg_flow, w_res_flow)

    has_ball = "sports ball" in local_objects
    has_sport_gear = any(c in local_objects for c in ar.SPORT_EQUIPMENT_CLASSES)
    has_person = "person" in local_objects
    tracked_vehicles = [local_objects[v] for v in ar.VEHICLE_YOLO_CLASSES if v in local_objects]
    has_vehicle = len(tracked_vehicles) > 0
    vehicle_is_moving = any(v["motion_state"] in ("moving", "active") for v in tracked_vehicles) or (
        has_vehicle and (w_bg_flow >= 0.85 or w_res_flow >= 0.65)
    )

    mostly_static_window = (
        (w_core_diff_p75 <= 0.12)
        or (w_diff_p50 < 0.16 and w_core_res_med < 0.25 and w_max_res < 0.45)
        or (w_diff_p65 < 0.28 and w_res_flow < 0.25 and w_bg_flow < 0.35)
    )
    if (w_max_res < 0.30 and w_diff < 0.38 and w_bg_flow < 0.45 or mostly_static_window) and not (has_vehicle and vehicle_is_moving):
        motion_intensity = "still"
    elif w_diff < 2.2 and w_res_flow < 1.5:
        motion_intensity = "low"
    elif w_diff < 9.5 and w_res_flow < 5.5:
        motion_intensity = "moderate"
    else:
        motion_intensity = "high"

    suppression_notes: list[str] = []
    effective_probs = p_vec.copy()
    if not has_sport_gear:
        suppressed_mass = 0.0
        for lbl in ar.BALL_SPORT_CLASSES:
            # Preserve high-confidence racquet sports (small tennis/badminton shuttle/ball often sub-pixel for YOLO)
            if lbl in ("playing tennis", "playing badminton") and effective_probs[ar._r3d_cat_to_idx.get(lbl, -1)] >= 0.72 and not has_vehicle:
                continue
            idx = ar._r3d_cat_to_idx.get(lbl)
            if idx is not None and effective_probs[idx] > 0.05:
                suppressed_mass += float(effective_probs[idx])
                effective_probs[idx] *= 0.08
        if suppressed_mass >= 0.15:
            suppression_notes.append(
                f"Down-weighted ball-sport classes ({suppressed_mass:.1%}) without local sport gear."
            )

    if "skateboard" not in local_objects:
        for lbl in ("hoverboarding", "skateboarding"):
            idx = ar._r3d_cat_to_idx.get(lbl)
            if idx is not None and effective_probs[idx] > 0.05:
                effective_probs[idx] *= 0.15

    top_indices = np.argsort(-p_vec)[:6]
    eff_top_indices = np.argsort(-effective_probs)[:5]
    eff_best_label = ar._r3d_categories[int(eff_top_indices[0])]
    eff_best_conf = float(effective_probs[int(eff_top_indices[0])])
    cluster_scores = ar._compute_cluster_scores(p_vec)
    best_cluster_name = max(cluster_scores, key=lambda k: cluster_scores[k]) if cluster_scores else ""
    best_cluster_score = cluster_scores.get(best_cluster_name, 0.0)

    ball_cands = [
        (ar._r3d_categories[int(i)], float(p_vec[int(i)]))
        for i in top_indices
        if ar._r3d_categories[int(i)].lower() in ar.BALL_SPORT_CLASSES
    ]
    ball_top_prob = ball_cands[0][1] if ball_cands else 0.0
    strong_nonball = best_cluster_score >= 0.42 and best_cluster_name in (
        "Boxing / Punching",
        "Hand Drumming / Percussion",
        "Playing Guitar",
        "Chopping / Impact Tool",
        "Cooking / Frying",
    )
    use_ball_person = has_ball and has_person and (
        ball_top_prob >= 0.22
        or (local_objects["sports ball"]["max_conf"] >= 0.72 and not strong_nonball)
    )

    is_idle = False
    event_mode = "discrete"
    action = eff_best_label.title()
    confidence = eff_best_conf

    # Window-level idle / pause detection
    run_cluster_score = float(cluster_scores.get("Running / Jogging", 0.0))
    global_is_walking = "walking" in str(global_analysis.get("action", "")).lower()

    if motion_intensity == "still" and not has_vehicle and not (has_ball and local_objects["sports ball"]["motion_state"] == "bouncing"):
        is_idle = True
        action = "Near-Static Pause"
        confidence = round(max(0.35, min(0.75, 1.0 - w_max_res)), 4)
        event_mode = "silence"

    elif has_ball and not has_person and local_objects["sports ball"]["motion_state"] in ("bouncing", "moving", "active"):
        ball_obj = local_objects["sports ball"]
        action = "Bouncing Soccer Ball"
        confidence = min(0.93, 0.55 * ball_obj["mean_conf"] + 0.45 * max(eff_best_conf, 0.45))
        event_mode = "discrete"

    elif use_ball_person:
        if ball_cands and ball_cands[0][1] >= 0.28:
            action = ball_cands[0][0].title()
            confidence = min(0.98, 0.70 * ball_cands[0][1] + 0.30 * local_objects["sports ball"]["max_conf"])
        else:
            action = "Kicking / Passing Ball"
            confidence = min(0.84, 0.55 * local_objects["sports ball"]["mean_conf"] + 0.25 * local_objects["person"]["mean_conf"])
        event_mode = "discrete"

    elif has_vehicle:
        veh_labels = {v["label"] for v in tracked_vehicles}
        veh_conf = max(v["mean_conf"] for v in tracked_vehicles)
        r3d_drive = cluster_scores.get("Vehicle Driving", 0.0)
        if vehicle_is_moving:
            if "train" in veh_labels:
                action = "Train Moving"
                confidence = min(0.92, 0.65 * veh_conf + 0.35 * min(1.0, w_bg_flow / 3.0))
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

    elif best_cluster_name == "Boxing / Punching" and best_cluster_score >= 0.38:
        action = "Boxing / Punching"
        confidence = min(0.95, best_cluster_score)
        event_mode = "discrete"

    elif best_cluster_name == "Hand Drumming / Percussion" and best_cluster_score >= 0.30 and w_periodicity < 0.50:
        action = "Hand Drumming / Percussion"
        confidence = min(0.92, best_cluster_score)
        event_mode = "discrete"

    elif (
        run_cluster_score >= 0.34
        or (
            w_periodicity >= 0.38
            and w_cadence >= 2.25
            and w_res_flow >= 3.2
            and not has_vehicle
            and eff_best_conf < 0.48
            and (not global_is_walking or run_cluster_score >= 0.05)
        )
    ):
        action = "Running"
        confidence = min(0.90, max(run_cluster_score, 0.50 * w_periodicity + 0.32))
        event_mode = "discrete"

    elif (
        cluster_scores.get("Walking / Footsteps", 0.0) >= 0.30
        or (
            (
                suppression_notes
                or w_bg_flow >= 2.2
                or "walk" in str(global_analysis.get("action", "")).lower()
            )
            and w_periodicity >= 0.34
            and w_bg_flow >= 1.9
            and w_bot >= w_top * 0.72
            and w_diff >= 1.0
            and not has_vehicle
            and (
                eff_best_conf < 0.48
                or (eff_best_label.lower() in ("hoverboarding", "skateboarding") and "skateboard" not in local_objects)
            )
        )
    ):
        tex = float(global_analysis["visual_context"].get("texture_energy", 0.0))
        action = "Walking on Pavement" if tex >= 35.0 else "Walking"
        confidence = min(
            0.84,
            max(
                cluster_scores.get("Walking / Footsteps", 0.0),
                0.55 * w_periodicity + 0.22 * min(1.0, w_bg_flow / 4.5),
            ),
        )
        event_mode = "discrete"

    else:
        act_l = eff_best_label.lower()
        if any(h in act_l for h in ar.CONTINUOUS_KINETICS_HINTS):
            event_mode = "continuous"
        else:
            event_mode = "discrete"

    # Window entropy & uncertainty (compute entropy on raw p_vec to detect ambiguous guessing accurately)
    raw_sum = float(np.sum(p_vec))
    norm_raw = p_vec / raw_sum if raw_sum > 1e-8 else np.ones_like(p_vec) / len(p_vec)
    pos = norm_raw[norm_raw > 1e-7]
    norm_ent = float(-np.sum(pos * np.log(pos)) / max(1e-6, math.log(len(norm_raw))))
    top2 = float(effective_probs[int(eff_top_indices[1])]) if len(eff_top_indices) > 1 else 0.0
    margin = float(confidence - top2)

    global_unc_high = str(global_analysis.get("uncertainty", {}).get("level", "")) == "high"
    is_uncertain_window = (
        not is_idle
        and not has_vehicle
        and not has_ball
        and (
            (norm_ent >= 0.45 and confidence < 0.48)
            or confidence < 0.34
            or (global_unc_high and confidence < 0.50)
        )
    )
    family = "__idle__" if is_idle else _canonical_family(action)
    if is_uncertain_window:
        family = "uncertain_ambience"
        event_mode = "continuous"

    return {
        "w_idx": w_idx,
        "start": float(ts),
        "end": float(te),
        "action": action,
        "family": family,
        "is_idle": is_idle,
        "confidence": round(float(confidence), 4),
        "event_mode": event_mode,
        "motion_intensity": motion_intensity,
        "diff": round(w_diff, 3),
        "bot_diff": round(w_bot, 3),
        "top_diff": round(w_top, 3),
        "bg_flow": round(w_bg_flow, 3),
        "res_flow": round(w_res_flow, 3),
        "max_res_flow": round(w_max_res, 3),
        "periodicity": round(w_periodicity, 3),
        "cadence_hz": round(w_cadence, 2),
        "green_ratio": round(w_green, 3),
        "bright_ratio": round(w_bright, 3),
        "objects": local_objects,
        "suppression_notes": suppression_notes,
        "norm_entropy": round(norm_ent, 3),
        "top_margin": round(margin, 4),
        "run_cluster": round(run_cluster_score, 4),
        "probs": effective_probs,
    }


def _smooth_window_sequence(win_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Suppress brief single-window flickering and propagate confident sustained motion
    across momentary ambiguous gaps when optical flow and detected objects remain continuous.
    """
    n = len(win_records)
    if n < 3:
        return win_records

    smoothed = [dict(w) for w in win_records]

    # Pass 1: Bridge momentary low-confidence/uncertain dips when optical flow and objects stay continuous
    for pass_dir in (range(1, n), range(n - 2, -1, -1)):
        step_prev = -1 if pass_dir.start == 1 else 1
        for i in pass_dir:
            cur_w = smoothed[i]
            nbr_w = smoothed[i + step_prev]
            if cur_w["is_idle"] or nbr_w["is_idle"]:
                continue
            if cur_w["family"] != "uncertain_ambience" or nbr_w["family"] == "uncertain_ambience":
                continue

            cur_objs = set(cur_w["objects"].keys()) - {"person"}
            nbr_objs = set(nbr_w["objects"].keys()) - {"person"}
            if cur_objs != nbr_objs:
                continue

            bg_ref = max(1.0, float(nbr_w["bg_flow"]))
            diff_ref = max(1.0, float(nbr_w["diff"]))
            bg_similar = abs(float(cur_w["bg_flow"]) - float(nbr_w["bg_flow"])) / bg_ref <= 0.45
            diff_similar = abs(float(cur_w["diff"]) - float(nbr_w["diff"])) / diff_ref <= 0.45
            if bg_similar and diff_similar and cur_w["diff"] >= 1.2:
                cur_w["action"] = nbr_w["action"]
                cur_w["family"] = nbr_w["family"]
                cur_w["event_mode"] = nbr_w["event_mode"]
                cur_w["confidence"] = round(min(nbr_w["confidence"] * 0.92, max(0.38, cur_w["confidence"])), 4)

    # Pass 2: Suppress isolated single-window A-B-A flickers without grounded object changes
    for i in range(1, n - 1):
        prev_w = smoothed[i - 1]
        cur_w = smoothed[i]
        next_w = smoothed[i + 1]

        if cur_w["is_idle"] and (not prev_w["is_idle"] or not next_w["is_idle"]):
            continue
        if prev_w["family"] != next_w["family"] or cur_w["family"] == prev_w["family"]:
            continue

        prev_objs = set(prev_w["objects"].keys())
        cur_objs = set(cur_w["objects"].keys())
        new_strong_obj = any(
            o in (ar.SPORT_EQUIPMENT_CLASSES | ar.VEHICLE_YOLO_CLASSES)
            and cur_w["objects"][o]["in_core"] >= 1
            for o in (cur_objs - prev_objs)
        )
        if new_strong_obj:
            continue

        win_dur = cur_w["end"] - cur_w["start"]
        neighbor_conf = 0.5 * (prev_w["confidence"] + next_w["confidence"])
        if win_dur <= 1.55 and cur_w["confidence"] <= neighbor_conf + 0.14:
            cur_w["action"] = prev_w["action"]
            cur_w["family"] = prev_w["family"]
            cur_w["event_mode"] = prev_w["event_mode"]
            cur_w["is_idle"] = prev_w["is_idle"]
            cur_w["confidence"] = round(min(cur_w["confidence"], neighbor_conf), 4)

    # Pass 3: Smooth brief harmonic stride fluctuation between walking and running without R3D running evidence
    for i in range(n):
        cur_w = smoothed[i]
        if cur_w["family"] != "running_footsteps" or float(cur_w.get("run_cluster", 0.0)) >= 0.18:
            continue
        prev_walk = i > 0 and smoothed[i - 1]["family"] == "walking_footsteps"
        next_walk = i + 1 < n and smoothed[i + 1]["family"] == "walking_footsteps"
        if prev_walk or next_walk:
            nbr = smoothed[i - 1] if prev_walk else smoothed[i + 1]
            # Only absorb brief single/double-window stride fluctuations when residual flow did not surge
            res_ratio = float(cur_w["res_flow"]) / max(1.0, float(nbr["res_flow"]))
            if res_ratio <= 1.35:
                cur_w["action"] = nbr["action"]
                cur_w["family"] = "walking_footsteps"
                cur_w["event_mode"] = "discrete"
                cur_w["confidence"] = round(min(float(cur_w["confidence"]), float(nbr["confidence"])), 4)

    return smoothed


def _detect_onset_peaks(
    signal_vals: np.ndarray,
    signal_times: np.ndarray,
    t_start: float,
    t_end: float,
    min_gap_sec: float,
    is_discrete: bool,
) -> list[float]:
    """
    Identify genuine physical impact / stride / strike onset timestamps inside [t_start, t_end]
    from the 12 Hz motion signal. Returns [] for continuous ambient activities.
    """
    if not is_discrete:
        return []

    dur = max(0.0, t_end - t_start)
    if dur < 0.25:
        return [round(t_start + dur * 0.5, 3)]

    mask = (signal_times >= t_start) & (signal_times <= t_end)
    vals = signal_vals[mask]
    ts = signal_times[mask]
    if len(vals) < 3:
        return [round(t_start + min(0.12, dur * 0.3), 3)]

    # Gentle 3-tap smoothing to ignore single-frame encoding jitter while preserving peaks
    kernel = np.array([0.22, 0.56, 0.22], dtype=np.float32)
    smooth = np.convolve(vals, kernel, mode="same")
    # Exclude first/last 0.15s transition frames from baseline stats when segment is >= 0.9s so hard cuts don't drown interior hits
    if dur >= 0.9:
        int_mask = (ts >= t_start + 0.16) & (ts <= t_end - 0.08)
        stats_arr = smooth[int_mask] if int(np.sum(int_mask)) >= 4 else smooth
    else:
        stats_arr = smooth
    med = float(np.median(stats_arr))
    std = float(np.std(stats_arr))
    min_height = max(0.38, med + 0.20 * std)

    start_guard = t_start + (0.12 if dur >= 0.9 else 0.02)
    candidates: list[tuple[float, float]] = []
    for k in range(len(smooth)):
        left = smooth[k - 1] if k > 0 else -1e9
        right = smooth[k + 1] if k < len(smooth) - 1 else -1e9
        if smooth[k] >= left and smooth[k] >= right and smooth[k] >= min_height:
            t_pk = float(ts[k])
            if start_guard <= t_pk <= t_end - 0.02:
                candidates.append((t_pk, float(smooth[k])))

    # Enforce physical minimum inter-event refractory period using greedy highest-peak selection
    candidates.sort(key=lambda x: -x[1])
    selected: list[float] = []
    for t_pk, _ in candidates:
        if all(abs(t_pk - s) >= min_gap_sec for s in selected):
            selected.append(t_pk)
    selected.sort()

    # Honest single-peak fallback only if active discrete segment had sustained motion without sharp valley
    if not selected and float(np.max(smooth)) >= 0.40:
        best_idx = int(np.argmax(smooth))
        selected = [float(np.clip(ts[best_idx], t_start + 0.04, max(t_start + 0.04, t_end - 0.04)))]

    return [round(t, 3) for t in selected]


def _refine_segment_boundaries(
    groups: list[dict[str, Any]],
    frame_times: np.ndarray,
    diffs: np.ndarray,
    duration: float,
) -> list[dict[str, Any]]:
    """
    Convert window groups into clean non-overlapping temporal boundaries tuned to
    12 Hz visual activity drops when pauses exist, spanning [0.0, duration] cleanly
    where activity is continuous.
    """
    active_groups = [g for g in groups if not g["is_idle"]]
    idle_groups = [g for g in groups if g["is_idle"]]
    if not active_groups:
        return []

    refined: list[dict[str, Any]] = []
    for g in groups:
        item = dict(g)
        item["start_time"] = round(float(max(0.0, g["start"])), 3)
        item["end_time"] = round(float(min(duration, g["end"])), 3)
        refined.append(item)

    # Extend outermost active/all boundaries to [0.0, duration] cleanly when active right near video edge
    if refined[0]["start_time"] <= 0.45:
        refined[0]["start_time"] = 0.0
    if duration - refined[-1]["end_time"] <= 0.85:
        refined[-1]["end_time"] = round(float(duration), 3)

    # Resolve overlaps cleanly at midpoints between adjacent segments
    for idx in range(len(refined) - 1):
        cur = refined[idx]
        nxt = refined[idx + 1]
        if cur["end_time"] > nxt["start_time"]:
            if cur["is_idle"] and not nxt["is_idle"]:
                # Tighten pause end / active start using frame-level motion ramp-up
                lo, hi = nxt["start_time"], cur["end_time"]
                fmask = (frame_times >= lo) & (frame_times <= hi)
                if np.any(fmask):
                    ts_sub = frame_times[fmask]
                    d_sub = diffs[fmask]
                    above = ts_sub[d_sub >= max(0.55, float(np.median(d_sub)) * 1.1)]
                    split_t = float(above[0]) if len(above) else 0.5 * (lo + hi)
                else:
                    split_t = 0.5 * (lo + hi)
            elif not cur["is_idle"] and nxt["is_idle"]:
                # Tighten active end / pause start where motion actually drops
                lo, hi = nxt["start_time"], cur["end_time"]
                fmask = (frame_times >= lo) & (frame_times <= hi)
                if np.any(fmask):
                    ts_sub = frame_times[fmask]
                    d_sub = diffs[fmask]
                    above = ts_sub[d_sub >= max(0.55, float(np.median(d_sub)) * 1.1)]
                    split_t = float(above[-1]) + 0.08 if len(above) else 0.5 * (lo + hi)
                else:
                    split_t = 0.5 * (lo + hi)
            else:
                split_t = 0.5 * (cur["end_time"] + nxt["start_time"])

            split_t = round(float(np.clip(split_t, cur["start_time"] + 0.1, max(cur["start_time"] + 0.1, nxt["end_time"] - 0.1))), 3)
            cur["end_time"] = split_t
            nxt["start_time"] = split_t

    # Filter out idle groups after boundaries have preserved pause silence gaps cleanly
    result = [
        r for r in refined
        if (not r["is_idle"] and (r["end_time"] - r["start_time"]) >= 0.45)
    ]

    # Log idle pause intervals cleanly as metadata while keeping events audible
    for idx, r in enumerate(result):
        r["_idle_gaps_detected"] = [
            {"start": round(float(ig["start"]), 3), "end": round(float(ig["end"]), 3)}
            for ig in idle_groups
            if (ig["end"] - ig["start"]) >= 0.75
        ]
    return result


def _merge_similar_groups(win_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group contiguous windows that share the same action family (splitting across pauses or action changes)."""
    if not win_records:
        return []

    groups: list[dict[str, Any]] = []
    cur_list: list[dict[str, Any]] = [win_records[0]]

    for w in win_records[1:]:
        prev_w = cur_list[-1]
        same_family = w["family"] == prev_w["family"]
        if same_family:
            cur_list.append(w)
        else:
            groups.append(_collapse_group(cur_list))
            cur_list = [w]

    if cur_list:
        groups.append(_collapse_group(cur_list))
    return groups


def _collapse_group(wins: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize a contiguous span of same-family windows."""
    # Pick dominant concrete action name weighted by confidence
    action_scores: dict[str, float] = {}
    for w in wins:
        action_scores[w["action"]] = action_scores.get(w["action"], 0.0) + max(0.05, w["confidence"])
    action = max(action_scores.keys(), key=lambda a: action_scores[a])

    avg_conf = float(np.mean([w["confidence"] for w in wins]))
    max_conf = float(np.max([w["confidence"] for w in wins]))
    # Combine mean and peak conservatively without inflating weak classes
    conf = round(float(min(0.97, 0.75 * avg_conf + 0.25 * max_conf)), 4)

    dominant_mode = "continuous" if sum(1 for w in wins if w["event_mode"] == "continuous") > len(wins) / 2 else "discrete"
    if wins[0]["is_idle"]:
        dominant_mode = "silence"

    # Aggregate objects across windows in this group
    obj_acc: dict[str, dict[str, Any]] = {}
    for w in wins:
        for obj_k, oinfo in w["objects"].items():
            cur = obj_acc.get(obj_k)
            if cur is None or oinfo["max_conf"] > cur["max_conf"]:
                obj_acc[obj_k] = dict(oinfo)
            else:
                cur["count"] = max(cur["count"], oinfo["count"])

    intensities = [w["motion_intensity"] for w in wins]
    intensity_rank = {"still": 0, "low": 1, "moderate": 2, "high": 3}
    top_int = max(intensities, key=lambda x: intensity_rank.get(x, 1))

    mean_diff = float(np.mean([w["diff"] for w in wins]))
    mean_bg = float(np.mean([w["bg_flow"] for w in wins]))
    mean_res = float(np.mean([w["res_flow"] for w in wins]))
    max_per = float(np.max([w["periodicity"] for w in wins]))
    cads = [w["cadence_hz"] for w in wins if w["periodicity"] >= 0.40 and w["cadence_hz"] > 0]
    cadence = float(np.median(cads)) if cads else float(np.mean([w["cadence_hz"] for w in wins]))

    same_frac = sum(1 for w in wins if _canonical_family(w["action"]) == wins[0]["family"]) / len(wins)
    mean_ent = float(np.mean([w["norm_entropy"] for w in wins]))
    min_margin = float(np.mean([w["top_margin"] for w in wins]))

    # Aggregate normalized mean window probability for top alternatives
    probs_stack = np.stack([w["probs"] for w in wins], axis=0)
    mean_probs = np.mean(probs_stack, axis=0)
    top_idx = np.argsort(-mean_probs)[:4]
    top_preds = [
        {"label": ar._r3d_categories[int(i)].title(), "confidence": round(float(mean_probs[int(i)]), 4), "source": "local_r3d_18"}
        for i in top_idx
    ]
    if top_preds and top_preds[0]["label"].lower() != action.lower():
        top_preds.insert(0, {"label": action, "confidence": conf, "source": "local_multisignal_fusion"})
        top_preds = top_preds[:4]

    return {
        "start": wins[0]["start"],
        "end": wins[-1]["end"],
        "action": action,
        "family": wins[0]["family"],
        "is_idle": wins[0]["is_idle"],
        "confidence": conf,
        "event_mode": dominant_mode,
        "motion_intensity": top_int,
        "mean_diff": round(mean_diff, 3),
        "mean_bg_flow": round(mean_bg, 3),
        "mean_res_flow": round(mean_res, 3),
        "periodicity": round(max_per, 3),
        "cadence_hz": round(cadence, 2),
        "green_ratio": round(float(np.mean([w["green_ratio"] for w in wins])), 3),
        "bright_ratio": round(float(np.mean([w["bright_ratio"] for w in wins])), 3),
        "objects": obj_acc,
        "norm_entropy": round(mean_ent, 3),
        "top_margin": round(min_margin, 4),
        "temporal_agreement": round(float(same_frac), 3),
        "top_predictions": top_preds,
        "windows": wins,
    }


def _extract_transient_bursts_in_continuous(
    duration: float,
    signals: dict[str, Any],
    base_group: dict[str, Any],
) -> list[dict[str, Any]]:
    """
    Inside a continuous ambient scene (e.g. outdoor street/vehicle/train/static-bed), detect
    genuinely localized short transient bursts (sharp localized foreground motion >= 2.5x ambient
    median for 0.35s-2.5s) ONLY when real frame-level residual peaks occur.
    """
    frame_times = signals["frame_times"]
    diffs = signals["diffs"]
    if len(frame_times) < 8 or duration < 3.0:
        return []

    med = float(np.median(diffs))
    mad = float(np.median(np.abs(diffs - med)))
    if med < 0.15 and float(np.max(diffs)) < 1.2:
        return []

    spike_thresh = max(med * 2.6, med + 4.5 * mad, 3.2)
    is_spike = diffs >= spike_thresh
    if not np.any(is_spike):
        return []

    # Group adjacent high-spike frames (bridging <=0.25s) into burst intervals
    bursts: list[tuple[float, float, float]] = []
    in_b = False
    b_start = 0.0
    b_peak = 0.0
    for idx, flag in enumerate(is_spike):
        t = float(frame_times[idx])
        if flag and not in_b:
            in_b = True
            b_start = t
            b_peak = float(diffs[idx])
        elif flag and in_b:
            b_peak = max(b_peak, float(diffs[idx]))
        elif not flag and in_b:
            if t - b_start >= 0.18:
                bursts.append((max(0.0, b_start - 0.12), min(duration, t + 0.15), b_peak))
            in_b = False
    if in_b:
        t = float(frame_times[-1])
        if t - b_start >= 0.18:
            bursts.append((max(0.0, b_start - 0.12), min(duration, t + 0.15), b_peak))

    # Keep only truly localized bursts (not spanning >45% of the continuous video)
    valid_bursts = [
        b for b in bursts
        if 0.35 <= (b[1] - b[0]) <= min(3.0, duration * 0.40) and b[2] >= spike_thresh
    ]
    if not valid_bursts:
        return []

    # Collapse close bursts separated by <0.6s and cap at at most 3 distinct foreground accents
    merged: list[tuple[float, float, float]] = [valid_bursts[0]]
    for bs, be, bp in valid_bursts[1:]:
        ls, le, lp = merged[-1]
        if bs - le <= 0.60:
            merged[-1] = (ls, max(le, be), max(lp, bp))
        else:
            merged.append((bs, be, bp))

    merged.sort(key=lambda x: -x[2])
    return [
        {"start_time": round(s, 3), "end_time": round(e, 3), "peak_diff": round(p, 2)}
        for s, e, p in sorted(merged[:3], key=lambda x: x[0])
    ]


def _build_event_record(
    idx: int,
    start_time: float,
    end_time: float,
    action: str,
    family: str,
    confidence: float,
    event_mode: str,
    role: str,
    motion_intensity: str,
    objects_map: dict[str, dict[str, Any]],
    top_predictions: list[dict[str, Any]],
    local_vctx: dict[str, Any],
    uncertainty: dict[str, Any],
    evidence: list[str],
    onset_times: list[float],
    custom_prompt: str | None = None,
    single_event_mode: bool = False,
) -> dict[str, Any]:
    """Assemble full structured Stage 4 event record with Stage 3 dynamic Foley prompt."""
    obj_list = [objects_map[k] for k in sorted(objects_map.keys())]
    foley_prompt, gen_mode, prompt_details = generate_foley_prompt(
        action=action,
        confidence=float(confidence),
        event_mode=event_mode,
        top_predictions=top_predictions,
        detected_objects=obj_list,
        visual_context=local_vctx,
        uncertainty=uncertainty,
    )

    if custom_prompt and custom_prompt.strip() and single_event_mode:
        foley_prompt = custom_prompt.strip()
        prompt_details = {
            **prompt_details,
            "strategy": "user_custom_override",
            "auto_generated_prompt": foley_prompt,
        }

    # Check if Stage 3 inferred an ambient-only mode while window was active
    final_mode = gen_mode if role != "ambience" else "continuous"
    dur = round(max(0.1, end_time - start_time), 3)
    dedup_sig = f"{family}|{final_mode}|{foley_prompt.lower().strip()}"
    dedup_key = hashlib.sha1(dedup_sig.encode("utf-8")).hexdigest()[:12]

    # Balanced default gain per track role (later adjusted dynamically in audio_sync_service)
    default_gain = 0.42 if role == "ambience" else 0.92
    clean_onsets = [] if ("uncertain" in family and final_mode == "continuous") else onset_times

    return {
        "event_id": f"evt_{idx:02d}",
        "start_time": round(float(start_time), 3),
        "end_time": round(float(end_time), 3),
        "duration": dur,
        "action": action,
        "action_family": family,
        "confidence": round(float(confidence), 4),
        "event_mode": final_mode,
        "role": role,
        "objects": sorted(objects_map.keys()),
        "detected_objects": obj_list,
        "motion_intensity": motion_intensity,
        "evidence": evidence,
        "foley_prompt": foley_prompt,
        "prompt_details": prompt_details,
        "uncertainty": uncertainty,
        "onset_times": clean_onsets,
        "gain": default_gain,
        "requires_generation": True,
        "dedup_key": dedup_key,
        "audio_reused_from": None,
        "audio_ref": None,
        "sync_status": "planned",
    }


def detect_temporal_events(
    video_path: Path | str,
    analysis: dict[str, Any] | None = None,
    custom_prompt: str | None = None,
) -> dict[str, Any] | None:
    """
    Build structured multi-event timeline from Stage 2 `_signals` and generate
    event-specific Stage 3 Foley prompts + physical onset timestamps.

    Returns:
      {
        "events": [...],
        "idle_gaps": [...],
        "has_multiple_events": bool,
        "has_ambience_bed": bool,
        "video_duration": float,
        "native_fps": float,
        "timeline_strategy": str,
        "analysis": <analysis without heavy numpy _signals>,
      }
    """
    video_path = Path(video_path)
    if analysis is None or "_signals" not in analysis:
        analysis = ar.analyze_video(video_path, include_signals=True)
    if analysis is None:
        return None

    signals = analysis["_signals"]
    duration = float(signals["duration"])
    native_fps = float(signals["native_fps"])
    win_meta = signals["win_meta"]
    win_probs = signals["window_probs"]
    global_vctx = analysis["visual_context"]

    # Clean public copy of analysis without numpy arrays
    public_analysis = {k: v for k, v in analysis.items() if k != "_signals"}

    # Fallback path for ultra-short videos (< 1.5s or single/zero sliding windows)
    if len(win_meta) <= 1 or duration <= 1.6:
        evt_mode = analysis["event_mode"]
        is_disc = evt_mode == "discrete"
        onsets = _detect_onset_peaks(
            signals["bot_diffs"] if "walk" in analysis["action"].lower() or "ball" in analysis["action"].lower() else signals["diffs"],
            signals["frame_times"],
            0.0,
            duration,
            min_gap_sec=0.28,
            is_discrete=is_disc,
        )
        obj_map = {o["label"]: o for o in analysis.get("detected_objects", [])}
        single_evt = _build_event_record(
            idx=1,
            start_time=0.0,
            end_time=duration,
            action=analysis["action"],
            family=_canonical_family(analysis["action"]),
            confidence=analysis["confidence"],
            event_mode=evt_mode,
            role="primary",
            motion_intensity=global_vctx["motion_intensity"],
            objects_map=obj_map,
            top_predictions=analysis.get("top_predictions", []),
            local_vctx=global_vctx,
            uncertainty=analysis["uncertainty"],
            evidence=list(global_vctx.get("scene_cues", [])),
            onset_times=onsets,
            custom_prompt=custom_prompt,
            single_event_mode=True,
        )
        return {
            "events": [single_evt],
            "idle_gaps": [],
            "has_multiple_events": False,
            "has_ambience_bed": False,
            "video_duration": round(duration, 3),
            "native_fps": round(native_fps, 2),
            "timeline_strategy": "single_clip_fallback",
            "analysis": public_analysis,
        }

    # 1. Classify every sliding window from local signals
    win_records = [
        _classify_window(w_idx, ts, te, win_probs[w_idx], signals, analysis)
        for w_idx, (ts, te, _) in enumerate(win_meta)
    ]

    # 2. Smooth transient single-window flickers while preserving real object/action shifts
    smoothed = _smooth_window_sequence(win_records)

    # 3. Group contiguous same-family windows (split cleanly across idle pauses)
    raw_groups = _merge_similar_groups(smoothed)

    # Track measured pauses / near-static intervals
    idle_gaps = [
        {
            "start_time": round(float(g["start"]), 3),
            "end_time": round(float(g["end"]), 3),
            "duration": round(float(g["end"] - g["start"]), 3),
            "reason": "near_static_pause",
        }
        for g in raw_groups
        if g["is_idle"] and (g["end"] - g["start"]) >= 0.65
    ]

    # 4. Refine active group boundaries using 12 Hz motion drops & boundary midpoints
    active_groups = _refine_segment_boundaries(raw_groups, signals["frame_times"], signals["diffs"], duration)

    # If the entire video is near-static / stationary vehicle without active windows, emit whole-clip ambient fallback
    if not active_groups:
        evt_mode = analysis["event_mode"]
        obj_map = {o["label"]: o for o in analysis.get("detected_objects", [])}
        single_evt = _build_event_record(
            idx=1,
            start_time=0.0,
            end_time=duration,
            action=analysis["action"],
            family=_canonical_family(analysis["action"]),
            confidence=analysis["confidence"],
            event_mode=evt_mode,
            role="ambience",
            motion_intensity=global_vctx["motion_intensity"],
            objects_map=obj_map,
            top_predictions=analysis.get("top_predictions", []),
            local_vctx=global_vctx,
            uncertainty=analysis["uncertainty"],
            evidence=list(global_vctx.get("scene_cues", [])),
            onset_times=[],
            custom_prompt=custom_prompt,
            single_event_mode=True,
        )
        return {
            "events": [single_evt],
            "idle_gaps": idle_gaps,
            "has_multiple_events": False,
            "has_ambience_bed": True,
            "video_duration": round(duration, 3),
            "native_fps": round(native_fps, 2),
            "timeline_strategy": "static_or_idle_ambience",
            "analysis": public_analysis,
        }

    # Promote a single continuous family into a background bed ONLY if it dominates >=60% of duration
    # or brackets discrete action(s) across >=2 separated continuous spans (e.g. Train -> Ball -> Train)
    disc_groups = [g for g in active_groups if g["event_mode"] == "discrete"]
    cont_groups = [g for g in active_groups if g["event_mode"] == "continuous"]
    fam_spans: dict[str, list[dict[str, Any]]] = {}
    for cg in cont_groups:
        if cg["family"] != "uncertain_ambience":
            fam_spans.setdefault(cg["family"], []).append(cg)

    dominant_cont: dict[str, Any] | None = None
    has_ambience_bed = False
    cont_dur = 0.0
    if disc_groups and fam_spans:
        best_fam = max(fam_spans.keys(), key=lambda f: sum(g["end_time"] - g["start_time"] for g in fam_spans[f]))
        fam_list = fam_spans[best_fam]
        fam_dur = sum(g["end_time"] - g["start_time"] for g in fam_list)
        if len(fam_list) >= 2 or fam_dur >= duration * 0.60:
            has_ambience_bed = True
            cont_dur = fam_dur
            dominant_cont = max(fam_list, key=lambda g: g["end_time"] - g["start_time"])

    events: list[dict[str, Any]] = []
    seen_dedup: dict[str, str] = {}  # dedup_key -> first event_id
    all_uncertain_active = bool(active_groups) and all(g["family"] == "uncertain_ambience" for g in active_groups)
    single_event_flag = len(active_groups) == 1 or (bool(custom_prompt and custom_prompt.strip()) and all_uncertain_active)

    # If a true continuous bed brackets or spans most of the video alongside shorter discrete events,
    # emit continuous bed over [0, duration] and keep discrete foreground events at their true timestamps
    if has_ambience_bed and dominant_cont is not None:
        bed_vctx = {
            **global_vctx,
            "duration_seconds": round(duration, 2),
            "motion_intensity": dominant_cont["motion_intensity"],
            "mean_bg_flow": dominant_cont["mean_bg_flow"],
            "mean_res_flow": dominant_cont["mean_res_flow"],
            "bot_periodicity": dominant_cont["periodicity"],
            "cadence_hz": dominant_cont["cadence_hz"],
            "green_ratio": dominant_cont["green_ratio"],
            "bright_clean_ratio": dominant_cont["bright_ratio"],
            "suppression_notes": [],
        }
        bed_unc = {
            "is_uncertain": dominant_cont["confidence"] < 0.55 or dominant_cont["norm_entropy"] >= 0.42,
            "level": "high" if dominant_cont["norm_entropy"] >= 0.48 else ("moderate" if dominant_cont["confidence"] < 0.65 else "low"),
            "entropy": dominant_cont["norm_entropy"],
            "top_margin": dominant_cont["top_margin"],
            "temporal_agreement": dominant_cont["temporal_agreement"],
            "reasons": [],
        }
        bed_evidence = [
            f"continuous bed across {round(cont_dur, 1)}s / {round(duration, 1)}s",
            f"motion_intensity={dominant_cont['motion_intensity']}, bg_flow={dominant_cont['mean_bg_flow']}",
        ]
        for o_lbl, o_info in sorted(dominant_cont["objects"].items()):
            bed_evidence.append(f"{o_lbl} ({o_info['motion_state']}, conf={o_info['max_conf']:.2f})")

        bed_evt = _build_event_record(
            idx=1,
            start_time=0.0,
            end_time=duration,
            action=dominant_cont["action"],
            family=dominant_cont["family"],
            confidence=dominant_cont["confidence"],
            event_mode="continuous",
            role="ambience",
            motion_intensity=dominant_cont["motion_intensity"],
            objects_map=dominant_cont["objects"],
            top_predictions=dominant_cont["top_predictions"],
            local_vctx=bed_vctx,
            uncertainty=bed_unc,
            evidence=bed_evidence,
            onset_times=[],
            custom_prompt=None,
            single_event_mode=False,
        )
        seen_dedup[bed_evt["dedup_key"]] = bed_evt["event_id"]
        events.append(bed_evt)
        groups_to_emit = disc_groups
    else:
        groups_to_emit = active_groups

    # Check if a single continuous scene also contains genuine frame-level localized impact bursts
    if len(groups_to_emit) == 1 and groups_to_emit[0]["event_mode"] == "continuous" and not has_ambience_bed:
        bursts = _extract_transient_bursts_in_continuous(duration, signals, groups_to_emit[0])
        # Mark single continuous group cleanly; transient foreground accent only added when distinct high spike exists
        if bursts:
            has_ambience_bed = True
            groups_to_emit[0]["_role_override"] = "ambience"
            for b in bursts:
                groups_to_emit.append(
                    {
                        "start_time": b["start_time"],
                        "end_time": b["end_time"],
                        "action": "Transient Foreground Impact" if not custom_prompt else groups_to_emit[0]["action"],
                        "family": "transient_impact",
                        "is_idle": False,
                        "confidence": round(min(0.72, 0.45 + 0.03 * b["peak_diff"]), 4),
                        "event_mode": "discrete",
                        "motion_intensity": "high",
                        "mean_bg_flow": groups_to_emit[0]["mean_bg_flow"],
                        "mean_res_flow": round(b["peak_diff"] * 0.4, 3),
                        "periodicity": 0.0,
                        "cadence_hz": 0.0,
                        "green_ratio": groups_to_emit[0]["green_ratio"],
                        "bright_ratio": groups_to_emit[0]["bright_ratio"],
                        "objects": groups_to_emit[0]["objects"],
                        "norm_entropy": 0.55,
                        "top_margin": 0.08,
                        "temporal_agreement": 1.0,
                        "top_predictions": groups_to_emit[0]["top_predictions"],
                        "_role_override": "foreground",
                        "_burst_peak": b["peak_diff"],
                    }
                )

    for g in groups_to_emit:
        evt_idx = len(events) + 1
        s_t = float(g["start_time"])
        e_t = float(g["end_time"])
        act = g["action"]
        fam = g["family"]
        mode = g["event_mode"]
        role = g.get("_role_override") or ("foreground" if has_ambience_bed and mode == "discrete" else ("ambience" if mode == "continuous" else "primary"))

        # Consistent whole-clip action fidelity when the entire clip forms ONE continuous sequence without pauses
        if single_event_flag and fam == _canonical_family(analysis["action"]):
            act = analysis["action"]
            conf = float(analysis["confidence"])
            mode = analysis["event_mode"]
            local_vctx = global_vctx
            local_unc = analysis["uncertainty"]
            top_preds = analysis.get("top_predictions", [])
            obj_map = {o["label"]: o for o in analysis.get("detected_objects", [])}
            evidence = list(global_vctx.get("scene_cues", []))
        else:
            conf = float(g["confidence"])
            local_vctx = {
                **global_vctx,
                "duration_seconds": round(e_t - s_t, 2),
                "motion_intensity": g["motion_intensity"],
                "mean_bg_flow": g["mean_bg_flow"],
                "mean_res_flow": g["mean_res_flow"],
                "bot_periodicity": g["periodicity"],
                "cadence_hz": g["cadence_hz"],
                "green_ratio": g["green_ratio"],
                "bright_clean_ratio": g["bright_ratio"],
                "suppression_notes": [],
            }
            unc_reasons: list[str] = []
            if conf < 0.50:
                unc_reasons.append(f"moderate-to-low local segment confidence ({conf:.1%})")
            if g["norm_entropy"] >= 0.45:
                unc_reasons.append("multiple competing action hypotheses within segment")
            unc_lvl = "high" if (conf < 0.42 or g["norm_entropy"] >= 0.52) else ("moderate" if unc_reasons or g["temporal_agreement"] < 0.7 else "low")
            local_unc = {
                "is_uncertain": unc_lvl == "high",
                "level": unc_lvl,
                "entropy": g["norm_entropy"],
                "top_margin": g["top_margin"],
                "temporal_agreement": g["temporal_agreement"],
                "reasons": unc_reasons,
            }
            top_preds = g["top_predictions"]
            obj_map = g["objects"]
            evidence = [
                f"segment [{s_t:.2f}s - {e_t:.2f}s], motion={g['motion_intensity']}",
                f"res_flow={g['mean_res_flow']:.2f}, bg_flow={g['mean_bg_flow']:.2f}",
            ]
            if g["periodicity"] >= 0.42:
                evidence.append(f"stride cadence ~{g['cadence_hz']:.2f} Hz (corr={g['periodicity']:.2f})")
            for o_lbl, o_info in sorted(obj_map.items()):
                evidence.append(f"{o_lbl} ({o_info['motion_state']}, conf={o_info['max_conf']:.2f})")

        # Select signal channel and minimum inter-onset refractory spacing by action type
        if fam in ("running_footsteps", "hand_percussion", "boxing_punching", "racquet_sport"):
            sig_arr = signals["bot_diffs"] if fam == "running_footsteps" else signals["diffs"]
            min_gap = 0.24
        elif fam in ("walking_footsteps", "ball_bounce_sport"):
            sig_arr = signals["bot_diffs"]
            min_gap = 0.34
        else:
            sig_arr = signals["diffs"]
            min_gap = 0.40

        onsets = _detect_onset_peaks(
            sig_arr,
            signals["frame_times"],
            s_t,
            e_t,
            min_gap_sec=min_gap,
            is_discrete=(mode == "discrete"),
        )

        # Transient impact prompt tailored truthfully without inventing unverified causes
        if fam == "transient_impact":
            evt = _build_event_record(
                idx=evt_idx,
                start_time=s_t,
                end_time=e_t,
                action="Localized Transient Impact",
                family=fam,
                confidence=conf,
                event_mode="discrete",
                role="foreground",
                motion_intensity="high",
                objects_map=obj_map,
                top_predictions=top_preds,
                local_vctx=local_vctx,
                uncertainty=local_unc,
                evidence=evidence + [f"localized motion burst peak_diff={g.get('_burst_peak', 0)}"],
                onset_times=onsets,
                custom_prompt=None,
                single_event_mode=False,
            )
            evt["foley_prompt"] = (
                "Brief sudden physical impact thud and short acoustic transient burst "
                "against a solid surface with clean natural decay."
            )
            evt["prompt_details"]["strategy"] = "localized_transient_burst"
        else:
            evt = _build_event_record(
                idx=evt_idx,
                start_time=s_t,
                end_time=e_t,
                action=act,
                family=fam,
                confidence=conf,
                event_mode=mode,
                role=role,
                motion_intensity=g["motion_intensity"],
                objects_map=obj_map,
                top_predictions=top_preds,
                local_vctx=local_vctx,
                uncertainty=local_unc,
                evidence=evidence,
                onset_times=onsets,
                custom_prompt=custom_prompt,
                single_event_mode=single_event_flag,
            )

        # Mark repeated identical action+prompt events for stem reuse cleanly
        dkey = evt["dedup_key"]
        if dkey in seen_dedup:
            evt["audio_reused_from"] = seen_dedup[dkey]
        else:
            seen_dedup[dkey] = evt["event_id"]

        events.append(evt)

    # Low-confidence uncertain interval suppression when stronger grounded/confident actions exist:
    # avoids burning GPU Foley synthesis on ambiguous cut slivers or quiet pauses, while keeping
    # meaningful continuous ambience beds and whole-clip uncertain fallbacks intact.
    has_confident_anchor = any(
        (not ev["uncertainty"]["is_uncertain"] and ev["confidence"] >= 0.35)
        or bool(set(ev["objects"]) & (ar.VEHICLE_YOLO_CLASSES | ar.SPORT_EQUIPMENT_CLASSES | {"dog", "bird"}))
        for ev in events
    )
    user_custom_active = bool(custom_prompt and custom_prompt.strip())
    if has_confident_anchor:
        active_reuse_map: dict[str, str] = {}
        for ev in events:
            ext_objs = set(ev["objects"]) - {"person"}
            is_low_ev_sliver = (
                ev["role"] != "ambience"
                and ev["uncertainty"]["level"] == "high"
                and ev["confidence"] < 0.35
                and ev["action_family"] == "uncertain_ambience"
                and not ext_objs
                and not user_custom_active
            )
            # Also drop pure ungrounded low-conf 'ambience' islands (<0.30) when another confident anchor/bed exists
            is_ungrounded_low_conf = (
                ev["uncertainty"]["level"] == "high"
                and ev["confidence"] < 0.30
                and ev["action_family"] == "uncertain_ambience"
                and not ext_objs
                and not user_custom_active
            )
            if is_low_ev_sliver or is_ungrounded_low_conf:
                ev["requires_generation"] = False
                ev["event_mode"] = "silence"
                ev["onset_times"] = []
                ev["audio_reused_from"] = None
                ev["sync_status"] = "skipped_low_confidence_uncertain"
                ev["foley_prompt"] = (
                    "Insufficient visual confidence in interval; skipped unnecessary Foley generation."
                )
            else:
                dk = ev["dedup_key"]
                if ev.get("audio_reused_from") and ev["audio_reused_from"] not in active_reuse_map.values():
                    ev["audio_reused_from"] = active_reuse_map.get(dk)
                if dk not in active_reuse_map:
                    active_reuse_map[dk] = ev["event_id"]

    # Sort events chronologically (ambience first if tied at 0.0)
    events.sort(key=lambda e: (e["start_time"], 0 if e["role"] == "ambience" else 1))
    for i, evt in enumerate(events, start=1):
        old_id = evt["event_id"]
        new_id = f"evt_{i:02d}"
        if old_id != new_id:
            evt["event_id"] = new_id
            for later in events[i:]:
                if later.get("audio_reused_from") == old_id:
                    later["audio_reused_from"] = new_id

    strategy = (
        "ambience_plus_foreground_events"
        if has_ambience_bed
        else ("multi_event_timeline" if len(events) > 1 or bool(idle_gaps) else "single_cohesive_event")
    )

    return {
        "events": events,
        "idle_gaps": idle_gaps,
        "has_multiple_events": len(events) > 1,
        "has_ambience_bed": has_ambience_bed,
        "video_duration": round(duration, 3),
        "native_fps": round(native_fps, 2),
        "timeline_strategy": strategy,
        "analysis": public_analysis,
    }
