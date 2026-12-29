"""
Stage 3 Dynamic, Context-Aware Foley Prompt Generator for MIMIC.

Generates FoleyCrafter-compatible audio synthesis prompts directly from Stage 2
video understanding outputs:
- Detected action & top predictions
- Tracked objects and motion states (moving, bouncing, stationary, active)
- Visual context (motion intensity, cadence, camera movement, texture, color/environment cues)
- Genuine uncertainty metadata (preventing hyper-specific hallucinations on uncertain clips)

Never downloads extra models, requires zero GPU memory, and does not fabricate
unverified materials or surfaces.
"""

from __future__ import annotations

import re
from typing import Any

CONTINUOUS_HINTS = (
    "driving",
    "train",
    "motorcycle",
    "vehicle",
    "stationary",
    "rain",
    "water",
    "shower",
    "waterfall",
    "swimming",
    "surfing",
    "sailing",
    "boating",
    "frying",
    "cooking",
    "playing guitar",
    "strumming guitar",
    "playing piano",
    "playing violin",
    "bird",
    "wind",
    "fire",
    "vacuuming",
    "mowing lawn",
    "ambience",
    "near-static",
)

FORBIDDEN_NON_ACOUSTIC_WORDS = ("video", "frame", "camera", "4k", "1080p", "720p", "pixel")


def _extract_visual_evidence(
    action: str,
    confidence: float,
    event_mode: str,
    top_predictions: list[dict[str, Any]],
    detected_objects: list[dict[str, Any]],
    visual_context: dict[str, Any],
    uncertainty: dict[str, Any],
) -> dict[str, Any]:
    """Distill verified non-fabricated cues from Stage 2 outputs."""
    action_lower = (action or "").strip().lower()
    intensity = str(visual_context.get("motion_intensity") or "moderate")
    camera_motion = str(visual_context.get("camera_motion") or "static")
    dominant_region = str(visual_context.get("dominant_motion_region") or "balanced")
    texture_energy = float(visual_context.get("texture_energy") or 0.0)
    green_ratio = float(visual_context.get("green_ratio") or 0.0)
    bright_clean_ratio = float(visual_context.get("bright_clean_ratio") or 0.0)
    mean_bg_flow = float(visual_context.get("mean_bg_flow") or 0.0)
    bot_periodicity = float(visual_context.get("bot_periodicity") or 0.0)
    cadence_hz = float(visual_context.get("cadence_hz") or 0.0)
    suppression_notes = visual_context.get("suppression_notes") or []
    suppression_text = " ".join(str(s).lower() for s in suppression_notes)

    # Filter detected objects to reliable, non-suppressed sightings
    valid_objects: list[dict[str, Any]] = []
    for obj in detected_objects or []:
        lbl = str(obj.get("label") or "").lower()
        max_conf = float(obj.get("max_conf") or 0.0)
        if not lbl or max_conf < 0.40:
            continue
        if lbl == "sports ball" and "ignored moderate round-object" in suppression_text:
            continue
        valid_objects.append(obj)

    obj_map = {str(o["label"]).lower(): o for o in valid_objects}

    # Intensity phrasing
    if intensity == "still":
        intensity_word = "very quiet subtle"
    elif intensity == "low":
        intensity_word = "light gentle"
    elif intensity == "high":
        intensity_word = "fast forceful"
    else:
        intensity_word = "steady natural"

    # Cadence phrasing (when periodic motion is measured)
    if bot_periodicity >= 0.42 and cadence_hz > 0:
        if cadence_hz >= 2.25:
            cadence_word = "fast rhythmic cadence"
        elif cadence_hz >= 0.85:
            cadence_word = "steady consistent walking rhythm"
        else:
            cadence_word = "measured deliberate pace"
    else:
        cadence_word = None

    # Strictly evidence-backed environment cue (handheld closeup alone does not force outdoors)
    has_outdoor_obj = any(k in obj_map for k in ("car", "truck", "bus", "motorcycle", "train", "traffic light"))
    if (
        has_outdoor_obj
        or green_ratio >= 0.14
        or any(k in action_lower for k in ("pavement", "street", "outdoor", "rain"))
        or (camera_motion == "strong_egomotion" and texture_energy >= 35.0)
    ):
        environment = "outdoors"
    elif camera_motion == "static" and not has_outdoor_obj and green_ratio < 0.10:
        environment = "indoors"
    else:
        environment = "neutral"

    # Strictly evidence-backed surface/material cue (never invent marble/wood/grass blindly)
    surface: str | None = None
    if "pavement" in action_lower or (
        texture_energy >= 35.0 and green_ratio < 0.14 and environment == "outdoors"
    ):
        surface = "hard textured asphalt pavement"
    elif green_ratio >= 0.18:
        surface = "natural grassy ground"
    elif texture_energy < 12.0 and camera_motion == "static" and bright_clean_ratio >= 0.42:
        surface = "smooth flat solid floor"
    elif "treadmill" in action_lower:
        surface = "indoor treadmill running deck"

    return {
        "action_lower": action_lower,
        "confidence": float(confidence),
        "event_mode": event_mode,
        "intensity": intensity,
        "intensity_word": intensity_word,
        "camera_motion": camera_motion,
        "dominant_region": dominant_region,
        "cadence_word": cadence_word,
        "cadence_hz": cadence_hz,
        "texture_energy": texture_energy,
        "green_ratio": green_ratio,
        "mean_bg_flow": mean_bg_flow,
        "environment": environment,
        "surface": surface,
        "objects": valid_objects,
        "obj_map": obj_map,
        "top_predictions": top_predictions or [],
        "uncertainty_level": str(uncertainty.get("level") or "low"),
        "is_uncertain": bool(uncertainty.get("is_uncertain", False)),
        "temporal_agreement": float(uncertainty.get("temporal_agreement") or 0.0),
        "uncertainty_reasons": uncertainty.get("reasons") or [],
    }


def _classify_domain(action_lower: str, ev: dict[str, Any]) -> str:
    if action_lower == "near-static scene" or (ev["intensity"] == "still" and "vehicle" not in action_lower):
        return "near_static"
    if ev["uncertainty_level"] == "high" or (ev["confidence"] < 0.42 and not ev["objects"]):
        return "high_uncertainty"
    if any(k in action_lower for k in ("walk", "run", "jog", "footstep", "march", "tap dancing")):
        return "footsteps"
    if any(k in action_lower for k in ("boxing", "punch", "slap")):
        return "punching"
    if any(k in action_lower for k in ("soccer", "basketball", "tennis", "badminton", "ball", "kick", "baseball", "golf", "bowling")):
        return "sports"
    if any(k in action_lower for k in ("vehicle", "driving car", "train", "motorcycle", "pushing car", "bicycle", "bike", "skateboarding")):
        return "vehicles"
    if any(k in action_lower for k in ("drum", "percussion", "guitar", "piano", "violin", "tapping pen")):
        return "music_percussion"
    if any(k in action_lower for k in ("door", "chop", "cut", "carving", "hammer", "typing", "unboxing", "opening bottle", "clap", "sweep", "clean")):
        return "object_interaction"
    if any(k in action_lower for k in ("rain", "water", "wash", "swim", "surf", "splash", "fry", "cook", "bird", "dog")):
        return "environmental_ambience"
    return "general"


def _compose_uncertainty_guarded(ev: dict[str, Any]) -> tuple[str, str, str]:
    """Generate a conservative ambient/motion prompt without repeating unreliable class names."""
    obj_map = ev["obj_map"]
    env = ev["environment"]
    intensity = ev["intensity"]

    if "car" in obj_map or "truck" in obj_map or "bus" in obj_map:
        prompt = "Subtle outdoor street ambience with faint low vehicle presence and soft air movement."
        return prompt, "continuous", "high_uncertainty_vehicle_context"

    if "dog" in obj_map:
        prompt = "Subtle natural movement rustle and light ambient room or outdoor sound near a dog."
        return prompt, "discrete", "high_uncertainty_animal_context"

    if "bird" in obj_map:
        prompt = "Soft natural outdoor breeze with subtle ambient air and light open-air movement."
        return prompt, "continuous", "high_uncertainty_bird_context"

    if env == "outdoors":
        if intensity in ("moderate", "high"):
            prompt = (
                "Atmospheric outdoor environmental ambience with soft wind movement, "
                "light foliage rustle and subtle distant rumble."
            )
        else:
            prompt = "Quiet outdoor environmental ambience with gentle breeze and subtle open-air presence."
        return prompt, "continuous", "high_uncertainty_outdoor_ambience"

    if env == "indoors":
        prompt = "Quiet indoor ambient room tone with soft unspecific movement noise and natural space decay."
        return prompt, "continuous", "high_uncertainty_indoor_ambience"

    prompt = "Subtle balanced environmental ambience with soft natural movement texture and clean acoustic space."
    return prompt, "continuous", "high_uncertainty_neutral_ambience"


def _compose_footsteps(ev: dict[str, Any]) -> tuple[str, str, str]:
    act = ev["action_lower"]
    is_fast = "run" in act or "jog" in act or (ev["cadence_hz"] >= 2.25)
    surface_phrase = f"on {ev['surface']}" if ev["surface"] else "on solid ground"
    env_phrase = f" {ev['environment']}" if ev["environment"] != "neutral" and not ev["surface"] else ""

    if is_fast:
        pace_clause = "Fast rhythmic running footsteps with stronger shoe impacts"
        tail_clause = "subtle cloth movement and changing intensity"
    else:
        rhythm = ev["cadence_word"] or "steady natural rhythm"
        pace_clause = f"Realistic footsteps of a person walking at a {rhythm}"
        tail_clause = "crisp heel-to-toe shoe taps and light ambient space"

    prompt = f"{pace_clause} {surface_phrase}{env_phrase}, {tail_clause}."
    return prompt, "discrete", "dynamic_footsteps"


def _compose_sports(ev: dict[str, Any]) -> tuple[str, str, str]:
    act = ev["action_lower"]
    ball_info = ev["obj_map"].get("sports ball")
    ball_state = ball_info.get("motion_state", "") if ball_info else ""
    surface_phrase = f"against {ev['surface']}" if ev["surface"] else "on a solid court or field surface"

    if "tennis" in act or "badminton" in act:
        prompt = (
            "Crisp racket strikes hitting a ball with sharp string impacts, "
            "clean court bounces and quick outdoor foot movement."
        )
        return prompt, "discrete", "dynamic_racquet_sport"

    if "bouncing" in act or (ball_state == "bouncing" and "person" not in ev["obj_map"]):
        prompt = (
            f"A hollow rubber sports ball bouncing cleanly {surface_phrase}, "
            "crisp distinct ball thud impacts with natural decay and quiet intervals between bounces."
        )
        return prompt, "discrete", "dynamic_ball_bounce"

    if "dribbling" in act or "basketball" in act:
        prompt = (
            f"Basketball bouncing rhythmically {surface_phrase} with crisp hollow leather impacts "
            "and subtle sneaker friction."
        )
        return prompt, "discrete", "dynamic_basketball"

    # Kicking / passing ball
    surf = ev["surface"] or ("grassy outdoor turf" if ev["environment"] == "outdoors" else "solid ground")
    prompt = (
        f"Firm soccer ball kick impacts on {surf}, crisp leather thump, "
        "short turf or surface rustle and natural decay."
    )
    return prompt, "discrete", "dynamic_ball_kick"


def _compose_punching(ev: dict[str, Any]) -> tuple[str, str, str]:
    intensity = ev["intensity"]
    room_phrase = "indoors with short room acoustics" if ev["environment"] == "indoors" else "with clean ambient decay"
    if intensity == "high":
        prompt = (
            f"Fast heavy boxing glove impacts striking padded mitts or a heavy bag {room_phrase}, "
            "crisp leather thuds and quick punch air whooshes."
        )
    else:
        prompt = (
            f"Rhythmic padded boxing impacts against focus mitts {room_phrase}, "
            "controlled leather thuds and subtle movement."
        )
    return prompt, "discrete", "dynamic_boxing_impact"


def _compose_vehicles(ev: dict[str, Any]) -> tuple[str, str, str]:
    act = ev["action_lower"]
    if "stationary" in act:
        prompt = (
            "Quiet low idle engine hum of a stationary parked passenger vehicle outdoors "
            "with faint ambient street air and no tire rolling motion."
        )
        return prompt, "continuous", "dynamic_stationary_vehicle"

    if "train" in act:
        prompt = (
            "Heavy railway train moving steadily along steel tracks with rhythmic metallic wheel clatter, "
            "deep locomotive rumble and rushing outdoor air."
        )
        return prompt, "continuous", "dynamic_train_moving"

    if "motorcycle" in act:
        prompt = (
            "Deep motorcycle engine rumble and exhaust accelerating smoothly outdoors "
            "with changing throttle intensity and road wind."
        )
        return prompt, "continuous", "dynamic_motorcycle"

    speed_word = "energetic" if ev["intensity"] == "high" or ev["mean_bg_flow"] >= 3.0 else "steady"
    prompt = (
        f"Realistic passenger car engine hum and {speed_word} tire rolling movement along paved road, "
        "natural engine intensity shifts and subtle outdoor traffic air."
    )
    return prompt, "continuous", "dynamic_vehicle_driving"


def _compose_music_percussion(ev: dict[str, Any]) -> tuple[str, str, str]:
    act = ev["action_lower"]
    env = "indoors with warm room acoustics" if ev["environment"] == "indoors" else "with natural room acoustics"
    if "guitar" in act:
        prompt = f"Warm acoustic guitar strumming and plucked strings {env}, clean natural string resonance."
        return prompt, "continuous", "dynamic_guitar"
    if "piano" in act:
        prompt = f"Clean acoustic piano keys pressed {env} with warm natural harmonic decay."
        return prompt, "continuous", "dynamic_piano"

    # Hand Drumming / Percussion
    pace = "fast" if ev["intensity"] == "high" else "rhythmic"
    prompt = (
        f"Natural {pace} hand drumming and percussive palm strikes on acoustic drum skins {env}, "
        "crisp finger taps, warm hollow thuds."
    )
    return prompt, "discrete", "dynamic_percussion"


def _compose_object_interaction(ev: dict[str, Any]) -> tuple[str, str, str]:
    act = ev["action_lower"]
    env = "indoors" if ev["environment"] == "indoors" else "in natural room ambience"

    if "door" in act:
        if "clos" in act or "shut" in act:
            prompt = f"Solid door closing firmly {env} with metallic latch click and soft resonant thud."
        else:
            prompt = f"Door handle metallic latch click followed by gentle creaking hinge movement {env}."
        return prompt, "discrete", "dynamic_door_interaction"
    if "chop" in act or "cut" in act or "carv" in act:
        prompt = f"Crisp rhythmic knife or tool chopping impacts against a solid surface {env}."
        return prompt, "discrete", "dynamic_chopping"
    if "typing" in act:
        prompt = f"Crisp mechanical keyboard keystrokes clicking at a steady pace {env}."
        return prompt, "discrete", "dynamic_typing"
    if "unbox" in act or "opening present" in act:
        prompt = f"Cardboard packaging opening with crisp tape peeling and light paper rustle {env}."
        return prompt, "discrete", "dynamic_unboxing"
    if "clap" in act:
        prompt = f"Crisp realistic hand claps with natural decay {env}."
        return prompt, "discrete", "dynamic_clapping"
    if "sweep" in act or "clean" in act:
        prompt = f"Steady brushing and sweeping friction against a flat surface {env}."
        return prompt, "continuous", "dynamic_cleaning"

    clean_act = re.sub(r"[^a-z0-9\s]", " ", act).strip()
    prompt = f"Clear physical object interaction sounds of {clean_act} {env}, crisp tactile contact noise."
    return prompt, "discrete", "dynamic_object_interaction"


def _compose_environmental(ev: dict[str, Any]) -> tuple[str, str, str]:
    act = ev["action_lower"]
    if "rain" in act:
        surf = ev["surface"] or "outdoor ground"
        prompt = (
            f"Continuous natural rainfall pattering steadily onto {surf}, "
            "realistic water droplets and soft outdoor rain ambience."
        )
        return prompt, "continuous", "dynamic_rainfall"
    if any(k in act for k in ("water", "wash", "swim", "surf", "splash")):
        prompt = (
            f"{ev['intensity_word'].capitalize()} water splashing and flowing movement "
            "with realistic liquid droplets and crisp splash texture."
        )
        return prompt, "continuous", "dynamic_water"
    if "fry" in act or "cook" in act:
        prompt = "Hot food sizzling and crackling steadily in a pan with crisp oil popping texture."
        return prompt, "continuous", "dynamic_cooking"
    if "dog" in act:
        prompt = "Realistic dog barks and playful breathing movement with natural acoustic decay."
        return prompt, "discrete", "dynamic_dog"
    if "bird" in act:
        prompt = "Natural outdoor birds chirping melodically with soft open-air ambience."
        return prompt, "continuous", "dynamic_bird"
    return _compose_uncertainty_guarded(ev)


def _compose_near_static(ev: dict[str, Any]) -> tuple[str, str, str]:
    if ev["environment"] == "indoors":
        prompt = "Very quiet indoor ambient room tone with faint subtle presence and minimal movement."
    elif ev["environment"] == "outdoors":
        prompt = "Very calm outdoor atmospheric air with faint distant breeze and minimal activity."
    else:
        prompt = "Very quiet neutral ambient background tone with minimal subtle movement."
    return prompt, "continuous", "near_static_minimal_ambience"


def _compose_general(ev: dict[str, Any]) -> tuple[str, str, str]:
    clean_act = re.sub(r"[^a-z0-9\s]", " ", ev["action_lower"]).strip() or "natural movement"
    env_tail = f" {ev['environment']}" if ev["environment"] != "neutral" else ""
    inferred_mode = "continuous" if any(h in clean_act for h in CONTINUOUS_HINTS) else ev["event_mode"]
    prompt = (
        f"Realistic {ev['intensity_word']} foley sound of {clean_act}{env_tail}, "
        "natural acoustic texture matched to physical motion."
    )
    return prompt, inferred_mode, "dynamic_general_kinetics"


def _validate_foleycrafter_suitability(prompt: str) -> dict[str, Any]:
    clean = re.sub(r"\s+", " ", prompt).strip()
    lower = clean.lower()
    words = clean.split()
    warnings: list[str] = []

    if len(words) < 6:
        warnings.append("Prompt too short for stable semantic conditioning.")
    if len(words) > 45:
        warnings.append("Prompt approaches CLIP 77-token budget.")
    if any(bad in lower for bad in FORBIDDEN_NON_ACOUSTIC_WORDS):
        warnings.append("Contains non-acoustic visual camera terminology.")
    if any(term in lower for term in ("music", "speech", "singing", "vocals")):
        warnings.append("Overlaps with FoleyCrafter negative prompt terms.")

    return {
        "suitable": len(warnings) == 0,
        "word_count": len(words),
        "char_count": len(clean),
        "warnings": warnings,
    }


def generate_foley_prompt(
    action: str,
    confidence: float = 0.75,
    event_mode: str = "discrete",
    top_predictions: list[dict[str, Any]] | None = None,
    detected_objects: list[dict[str, Any]] | None = None,
    visual_context: dict[str, Any] | None = None,
    uncertainty: dict[str, Any] | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """
    Synthesize a grounded, FoleyCrafter-ready audio prompt and refined event_mode
    from Stage 2 multi-signal analysis outputs.

    Returns (prompt, event_mode, prompt_details).
    """
    ev = _extract_visual_evidence(
        action=action,
        confidence=confidence,
        event_mode=event_mode,
        top_predictions=top_predictions or [],
        detected_objects=detected_objects or [],
        visual_context=visual_context or {},
        uncertainty=uncertainty or {},
    )

    domain = _classify_domain(ev["action_lower"], ev)

    if domain == "high_uncertainty":
        prompt, refined_mode, strategy = _compose_uncertainty_guarded(ev)
    elif domain == "near_static":
        prompt, refined_mode, strategy = _compose_near_static(ev)
    elif domain == "footsteps":
        prompt, refined_mode, strategy = _compose_footsteps(ev)
    elif domain == "sports":
        prompt, refined_mode, strategy = _compose_sports(ev)
    elif domain == "punching":
        prompt, refined_mode, strategy = _compose_punching(ev)
    elif domain == "vehicles":
        prompt, refined_mode, strategy = _compose_vehicles(ev)
    elif domain == "music_percussion":
        prompt, refined_mode, strategy = _compose_music_percussion(ev)
    elif domain == "object_interaction":
        prompt, refined_mode, strategy = _compose_object_interaction(ev)
    elif domain == "environmental_ambience":
        prompt, refined_mode, strategy = _compose_environmental(ev)
    else:
        prompt, refined_mode, strategy = _compose_general(ev)

    prompt = re.sub(r"\s+", " ", prompt).strip()
    suitability = _validate_foleycrafter_suitability(prompt)

    used_signals = [f"action={action}", f"intensity={ev['intensity']}"]
    if ev["objects"]:
        used_signals.append(
            "objects=" + ", ".join(f"{o['label']}({o.get('motion_state', 'seen')})" for o in ev["objects"])
        )
    if ev["surface"]:
        used_signals.append(f"surface={ev['surface']}")
    if ev["environment"] != "neutral":
        used_signals.append(f"env={ev['environment']}")
    if ev["cadence_word"]:
        used_signals.append(f"cadence={ev['cadence_hz']:.2f}Hz")
    if ev["uncertainty_level"] != "low":
        used_signals.append(f"uncertainty={ev['uncertainty_level']}")

    rationale = (
        f"Domain '{domain}' via strategy '{strategy}' using {', '.join(used_signals)}."
    )

    prompt_details = {
        "domain": domain,
        "strategy": strategy,
        "event_mode": refined_mode,
        "surface_inferred": ev["surface"] or "neutral (not fabricated)",
        "environment_inferred": ev["environment"],
        "intensity_used": ev["intensity"],
        "uncertainty_guarded": domain in ("high_uncertainty", "near_static"),
        "rationale": rationale,
        "suitability": suitability,
    }
    return prompt, refined_mode, prompt_details
