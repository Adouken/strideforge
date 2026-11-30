"""Curated runner strength & mobility routines across bodyweight, home dumbbells, and gym modes."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from ..models import StrengthLog

EQUIPMENT_MODES: dict[str, str] = {
    "bodyweight": "At Home (No Equipment)",
    "dumbbells": "At Home (Dumbbells & Bands)",
    "gym": "Full Gym",
}


def _ex(
    exercise_id: str,
    muscle_group: str,
    sets: int,
    reps: str,
    rest_sec: int,
    names: dict[str, str],
    cues: str,
    *,
    weighted_modes: set[str] | None = None,
    hold_sec: int | None = None,
) -> dict[str, Any]:
    return {
        "exercise_id": exercise_id,
        "muscle_group": muscle_group,
        "sets": sets,
        "reps": reps,
        "rest_sec": rest_sec,
        "hold_sec": hold_sec,
        "names": names,
        "weighted_modes": weighted_modes if weighted_modes is not None else {"dumbbells", "gym"},
        "cues": cues,
    }


STRENGTH_TEMPLATES: list[dict[str, Any]] = [
    {
        "key": "single_leg_stability",
        "title": "Strength: Single-Leg Power & Stability",
        "duration_min": 30,
        "focus": "Quads, glutes, calves & pelvis control",
        "exercises": [
            _ex(
                "split_squat",
                "Quads & Glutes",
                3,
                "8/leg",
                75,
                {
                    "bodyweight": "Rear-Foot-Elevated Split Squat (Bodyweight)",
                    "dumbbells": "Dumbbell Bulgarian Split Squat",
                    "gym": "Barbell / Dumbbell Bulgarian Split Squat",
                },
                "Back foot on sofa/bench; lower knee vertically for 2s and drive cleanly through front midfoot.",
            ),
            _ex(
                "single_leg_rdl",
                "Hamstrings & Balance",
                3,
                "10/leg",
                60,
                {
                    "bodyweight": "Single-Leg Hip Hinge (Bodyweight Reach)",
                    "dumbbells": "Single-Leg Dumbbell RDL",
                    "gym": "Landmine / Dumbbell Single-Leg RDL",
                },
                "Keep hips square to the floor, soft micro-bend in standing knee, hinge until hamstring tension.",
            ),
            _ex(
                "calf_raise",
                "Gastroc & Achilles",
                3,
                "15/leg",
                45,
                {
                    "bodyweight": "Single-Leg Step Calf Raise (Bodyweight)",
                    "dumbbells": "Single-Leg Calf Raise (Holding Dumbbell)",
                    "gym": "Standing Calf Raise Machine / Smith Single-Leg",
                },
                "Full 2s lower below step level, 1s pause at bottom, explode tall onto big toe.",
            ),
            _ex(
                "lateral_hip",
                "Glute Medius",
                3,
                "12/side",
                45,
                {
                    "bodyweight": "Side-Lying Hip Abduction Raises",
                    "dumbbells": "Mini-Band Lateral Monster Walks",
                    "gym": "Cable / Banded Hip Abduction",
                },
                "Keep toes pointing slightly inward and avoid rocking torso backward.",
                weighted_modes={"gym"},
            ),
            _ex(
                "side_plank_dip",
                "Lateral Core",
                3,
                "12/side",
                30,
                {
                    "bodyweight": "Side Plank Hip Dips",
                    "dumbbells": "Weighted Side Plank Hold / Dips",
                    "gym": "Side Plank Hip Dips (Plate Optional)",
                },
                "Stack hips and shoulders; lower hip smoothly to floor tap and press back tall.",
                weighted_modes=set(),
                hold_sec=40,
            ),
        ],
    },
    {
        "key": "posterior_chain_drive",
        "title": "Strength: Posterior Chain & Glute Drive",
        "duration_min": 30,
        "focus": "Glutes, hamstrings, soleus & trunk stiffness",
        "exercises": [
            _ex(
                "hip_thrust",
                "Glutes & Hip Extension",
                3,
                "10",
                75,
                {
                    "bodyweight": "Single-Leg Glute Bridge (Floor / Sofa)",
                    "dumbbells": "Dumbbell Single-Leg / Bench Hip Thrust",
                    "gym": "Barbell Hip Thrust",
                },
                "Ribs tucked down, drive through heels, squeeze glutes hard for 1s at full hip extension.",
            ),
            _ex(
                "step_up",
                "Quads & Running Drive",
                3,
                "10/leg",
                60,
                {
                    "bodyweight": "Explosive Step-Up with Knee Drive",
                    "dumbbells": "Dumbbell High Step-Up",
                    "gym": "Weighted Box Step-Up",
                },
                "Pull yourself up with the top leg without pushing off the trailing toe.",
            ),
            _ex(
                "soleus_calf_raise",
                "Soleus & Tendon",
                3,
                "15/leg",
                45,
                {
                    "bodyweight": "Wall-Sit Single-Leg Bent-Knee Calf Raise",
                    "dumbbells": "Seated Dumbbell Knee-Loaded Calf Raise",
                    "gym": "Seated Calf Raise Machine",
                },
                "Keep knee bent ~70–90 deg to isolate the deep soleus muscle that absorbs running impact.",
            ),
            _ex(
                "hamstring_curl",
                "Hamstrings",
                3,
                "12",
                60,
                {
                    "bodyweight": "Towel / Slider Hamstring Bridge Walkouts",
                    "dumbbells": "Stability Ball / Banded Hamstring Curl",
                    "gym": "Seated / Lying Leg Curl Machine",
                },
                "Keep hips elevated throughout the eccentric slide out so hamstrings stay under load.",
                weighted_modes={"gym"},
            ),
            _ex(
                "dead_bug",
                "Deep Core",
                3,
                "10/side",
                30,
                {
                    "bodyweight": "Slow Tempo Dead Bug",
                    "dumbbells": "Weighted Dead Bug (Light DB Overhead)",
                    "gym": "Cable / Plate Dead Bug",
                },
                "Press lower back flat into floor before extending opposite arm and heel.",
                weighted_modes={"dumbbells", "gym"},
            ),
        ],
    },
    {
        "key": "ankle_resilience",
        "title": "Strength: Knee, Shin & Tendon Resilience",
        "duration_min": 25,
        "focus": "Quads, reverse lunges, tibialis & foot stiffness",
        "exercises": [
            _ex(
                "squat",
                "Full Lower Body",
                3,
                "10",
                75,
                {
                    "bodyweight": "3-Second Tempo Bodyweight Squat",
                    "dumbbells": "Dumbbell Goblet Squat",
                    "gym": "Barbell Back / Goblet Squat",
                },
                "Sit evenly between hips, knees tracking over second toe, steady 3s descent.",
            ),
            _ex(
                "reverse_lunge",
                "Glutes & Hip Stability",
                3,
                "10/leg",
                60,
                {
                    "bodyweight": "Reverse Lunge to High Knee",
                    "dumbbells": "Dumbbell Reverse Lunge",
                    "gym": "Barbell / Dumbbell Reverse Lunge",
                },
                "Step straight back on train tracks, light tap on rear knee, snap forward to balance.",
            ),
            _ex(
                "bent_calf_hold",
                "Achilles Isometric",
                3,
                "35s/leg",
                45,
                {
                    "bodyweight": "Single-Leg Isometric Calf Hold (Wall Support)",
                    "dumbbells": "Dumbbell Single-Leg Calf Isometric Hold",
                    "gym": "Weighted Single-Leg Calf Hold",
                },
                "Hold mid-range heel raise steady for tendon stiffness without bouncing.",
                hold_sec=35,
            ),
            _ex(
                "tibialis_raise",
                "Shin & Ankle",
                3,
                "20",
                30,
                {
                    "bodyweight": "Wall-Lean Tibialis Raises",
                    "dumbbells": "Wall-Lean Tibialis Raises (Heels Further Out)",
                    "gym": "Tib Bar / Kettlebell Toe Raises",
                },
                "Back against wall, feet 30–50cm forward, pull toes hard toward shins and pause at top.",
                weighted_modes={"gym"},
            ),
            _ex(
                "bird_dog",
                "Anti-Rotation Core",
                3,
                "8/side",
                30,
                {
                    "bodyweight": "Bird-Dog Hold (3s Pause)",
                    "dumbbells": "Band-Resisted Bird-Dog",
                    "gym": "Pallof Press / Cable Anti-Rotation",
                },
                "Resist torso twist; imagine balancing a cup of water on your lower back.",
                weighted_modes={"gym"},
            ),
        ],
    },
    {
        "key": "runner_power_core",
        "title": "Strength: Elastic Power & Pelvis Control",
        "duration_min": 25,
        "focus": "Reactive stiffness, adductors & rotational control",
        "exercises": [
            _ex(
                "pogo_hop",
                "Elastic Stiffness",
                3,
                "20",
                60,
                {
                    "bodyweight": "Double-Leg Pogo Hops (Soft Ankle Bounce)",
                    "dumbbells": "Low Step-Downs + Quick Ankle Hops",
                    "gym": "Low Box Drops / Pogo Hops",
                },
                "Spend minimal time on the ground; spring from ankles with tall posture.",
                weighted_modes=set(),
            ),
            _ex(
                "split_stance_rdl",
                "Glute & Hamstring",
                3,
                "10/leg",
                60,
                {
                    "bodyweight": "B-Stance Bodyweight Good Morning",
                    "dumbbells": "B-Stance Dumbbell RDL",
                    "gym": "B-Stance Dumbbell / Barbell RDL",
                },
                "85% weight on front foot, back toes acting purely as a kickstand behind heel.",
            ),
            _ex(
                "adductor_plank",
                "Groin & Pelvis",
                3,
                "30s/side",
                45,
                {
                    "bodyweight": "Short-Lever Copenhagen Plank (Knee on Sofa)",
                    "dumbbells": "Full Copenhagen Adductor Plank",
                    "gym": "Bench Copenhagen Adductor Plank",
                },
                "Lift hips into a straight line; strengthens inner thigh muscles that stabilise stride.",
                weighted_modes=set(),
                hold_sec=30,
            ),
            _ex(
                "single_leg_calf_pow",
                "Calves",
                3,
                "12/leg",
                45,
                {
                    "bodyweight": "Single-Leg Calf Raises",
                    "dumbbells": "Dumbbell Single-Leg Calf Raises",
                    "gym": "Leg Press / Standing Calf Raises",
                },
                "Smooth controlled lower, strong vertical push over big toe.",
            ),
            _ex(
                "plank_tap",
                "Trunk Stability",
                3,
                "16",
                30,
                {
                    "bodyweight": "High Plank Slow Shoulder Taps",
                    "dumbbells": "Plank Dumbbell Pull-Through",
                    "gym": "Cable Anti-Rotation / Plank Pull-Through",
                },
                "Widen feet slightly and keep hips completely still as each hand moves.",
                weighted_modes={"dumbbells", "gym"},
            ),
        ],
    },
]

MOBILITY_TEMPLATES: list[dict[str, Any]] = [
    {
        "key": "hip_ankle_flow",
        "title": "Mobility: Hip Flexor & Ankle Flow",
        "duration_min": 15,
        "focus": "Stride extension, ankle dorsiflexion & hip rotation",
        "exercises": [
            _ex(
                "couch_stretch",
                "Hip Flexors & Quads",
                2,
                "45s/side",
                15,
                {
                    "bodyweight": "Half-Kneeling Couch / Wall Hip Flexor Stretch",
                    "dumbbells": "Half-Kneeling Hip Flexor Stretch (Overhead Reach)",
                    "gym": "Bench Couch Stretch",
                },
                "Squeeze back glute gently and tuck tailbone under rather than arching lower back.",
                weighted_modes=set(),
                hold_sec=45,
            ),
            _ex(
                "hip_90_90",
                "Hip Internal/External Rotation",
                2,
                "10 switches",
                15,
                {
                    "bodyweight": "90/90 Seated Hip Switches",
                    "dumbbells": "90/90 Seated Hip Switches",
                    "gym": "90/90 Seated Hip Switches",
                },
                "Sit tall; rotate smoothly through both hips keeping knees bent at 90 degrees.",
                weighted_modes=set(),
                hold_sec=45,
            ),
            _ex(
                "ankle_wall_mob",
                "Ankle Dorsiflexion",
                2,
                "12/side",
                15,
                {
                    "bodyweight": "Knee-to-Wall Ankle Rocks",
                    "dumbbells": "Weighted Knee-Over-Toe Ankle Rocks",
                    "gym": "Banded / Plate Ankle Dorsiflexion Rocks",
                },
                "Keep front heel glued flat to the floor as your knee glides forward over toes.",
                weighted_modes=set(),
                hold_sec=35,
            ),
            _ex(
                "worlds_greatest",
                "Full Body & Thoracic",
                2,
                "6/side",
                15,
                {
                    "bodyweight": "World's Greatest Stretch with Reach",
                    "dumbbells": "World's Greatest Stretch with Reach",
                    "gym": "World's Greatest Stretch with Reach",
                },
                "Drop inside elbow toward instep, then rotate chest toward sky and breathe.",
                weighted_modes=set(),
                hold_sec=40,
            ),
            _ex(
                "pigeon_hold",
                "Glutes & Piriformis",
                2,
                "45s/side",
                15,
                {
                    "bodyweight": "Pigeon / Elevated Figure-4 Glute Stretch",
                    "dumbbells": "Pigeon / Elevated Figure-4 Glute Stretch",
                    "gym": "Bench Elevated Pigeon Stretch",
                },
                "Slow nasal exhales to let outer glute soften into stretch.",
                weighted_modes=set(),
                hold_sec=45,
            ),
        ],
    },
    {
        "key": "hamstring_thoracic_unwind",
        "title": "Mobility: Hamstring & Thoracic Unwind",
        "duration_min": 15,
        "focus": "Posterior chain glide, posture & calves",
        "exercises": [
            _ex(
                "hamstring_floss",
                "Hamstrings",
                2,
                "12/leg",
                15,
                {
                    "bodyweight": "Supine Active Hamstring Flossing",
                    "dumbbells": "Strap / Banded Hamstring Flossing",
                    "gym": "Band-Assisted Hamstring Flossing",
                },
                "Hold back of thigh at 90 deg and gently straighten knee to light stretch, then bend.",
                weighted_modes=set(),
                hold_sec=40,
            ),
            _ex(
                "thoracic_book",
                "Upper Back & Posture",
                2,
                "8/side",
                15,
                {
                    "bodyweight": "Side-Lying Thoracic Open Books",
                    "dumbbells": "Side-Lying Thoracic Open Books",
                    "gym": "Foam Roller Thoracic Extensions + Open Books",
                },
                "Pin top knee onto floor or pillow so rotation comes strictly from upper back.",
                weighted_modes=set(),
                hold_sec=35,
            ),
            _ex(
                "adductor_rock",
                "Groin & Hips",
                2,
                "10/side",
                15,
                {
                    "bodyweight": "Half-Kneeling Adductor Rock-Backs",
                    "dumbbells": "Half-Kneeling Adductor Rock-Backs",
                    "gym": "Half-Kneeling Adductor Rock-Backs",
                },
                "Extend one leg straight to the side, foot flat, and sit hips smoothly back to heel.",
                weighted_modes=set(),
                hold_sec=40,
            ),
            _ex(
                "deep_squat_pry",
                "Hips & Ankles",
                2,
                "45s",
                15,
                {
                    "bodyweight": "Supported Deep Squat Hip Pry",
                    "dumbbells": "Counterweight Light DB Squat Hold",
                    "gym": "Plate Counterweight Squat Pry",
                },
                "Hold doorframe/light weight in front and gently press knees out with elbows.",
                weighted_modes=set(),
                hold_sec=45,
            ),
            _ex(
                "calf_wall_stretch",
                "Calves & Plantar",
                2,
                "45s/side",
                15,
                {
                    "bodyweight": "Straight + Bent-Knee Wall Calf Stretch",
                    "dumbbells": "Straight + Bent-Knee Wall Calf Stretch",
                    "gym": "Slant Board / Step Calf Stretch",
                },
                "25s with back knee locked straight, then 20s with knee bent.",
                weighted_modes=set(),
                hold_sec=45,
            ),
        ],
    },
    {
        "key": "recovery_flush_flow",
        "title": "Mobility: Recovery & Flush Flow",
        "duration_min": 15,
        "focus": "Down-regulation, spine & lower-leg recovery",
        "exercises": [
            _ex(
                "cat_cow_wave",
                "Spine & Pelvis",
                2,
                "10",
                15,
                {
                    "bodyweight": "Slow Spinal Cat-Cow Waves",
                    "dumbbells": "Slow Spinal Cat-Cow Waves",
                    "gym": "Slow Spinal Cat-Cow Waves",
                },
                "Coordinate each segment with slow breathing; unstick lower back stiffness.",
                weighted_modes=set(),
                hold_sec=40,
            ),
            _ex(
                "childs_reach",
                "Lats & Lower Back",
                2,
                "35s/side",
                15,
                {
                    "bodyweight": "Child's Pose Lateral Side Reach",
                    "dumbbells": "Child's Pose Lateral Side Reach",
                    "gym": "Child's Pose Lateral Side Reach",
                },
                "Walk hands left then right while keeping hips heavy toward heels.",
                weighted_modes=set(),
                hold_sec=35,
            ),
            _ex(
                "figure_four",
                "Glutes & Hips",
                2,
                "45s/side",
                15,
                {
                    "bodyweight": "Supine Figure-4 Glute Release",
                    "dumbbells": "Supine Figure-4 Glute Release",
                    "gym": "Supine Figure-4 Glute Release",
                },
                "Relax head and shoulders on floor while gently hugging opposite shin.",
                weighted_modes=set(),
                hold_sec=45,
            ),
            _ex(
                "calf_flush",
                "Calves & Quads",
                2,
                "45s/side",
                15,
                {
                    "bodyweight": "Downward Dog Alternating Calf Pedals",
                    "dumbbells": "Foam Roll Calves & Quads",
                    "gym": "Foam Roll / Lacross Ball Calves & Quads",
                },
                "Spend 10 slow breaths lingering on any tight calf or quad spots.",
                weighted_modes=set(),
                hold_sec=45,
            ),
            _ex(
                "legs_up_wall",
                "Parasympathetic Reset",
                1,
                "120s",
                0,
                {
                    "bodyweight": "Legs-Up-the-Wall Recovery Breathing",
                    "dumbbells": "Legs-Up-the-Wall Recovery Breathing",
                    "gym": "Legs-Up-the-Wall Recovery Breathing",
                },
                "4s nasal inhale, 6s exhale to bring nervous system and legs down after hard days.",
                weighted_modes=set(),
                hold_sec=120,
            ),
        ],
    },
]


def _resolve_template(category: str, week_num: int, template_key: str | None = None) -> dict[str, Any]:
    pool = MOBILITY_TEMPLATES if category == "mobility" else STRENGTH_TEMPLATES
    if template_key:
        match = next((t for t in pool if t["key"] == template_key), None)
        if match:
            return match
    idx = max(0, week_num - 1) % len(pool)
    return pool[idx]


def build_strength_or_mobility_spec(
    category: str,
    week_num: int,
    phase: str,
    equipment_mode: str = "dumbbells",
    template_key: str | None = None,
) -> dict[str, Any]:
    """Build structured exercises & metadata for a Strength or Mobility session."""
    eq = equipment_mode if equipment_mode in EQUIPMENT_MODES else "dumbbells"
    tpl = _resolve_template(category, week_num, template_key=template_key)
    is_light_week = phase in {"deload", "taper", "race"}

    exercises: list[dict[str, Any]] = []
    summary_parts: list[str] = []
    for item in tpl["exercises"]:
        sets_count = max(1, item["sets"] - (1 if is_light_week and item["sets"] >= 3 else 0))
        ex_name = item["names"].get(eq) or item["names"]["bodyweight"]
        weighted = eq in item["weighted_modes"]
        exercises.append(
            {
                "exercise_id": item["exercise_id"],
                "name": ex_name,
                "muscle_group": item["muscle_group"],
                "sets": sets_count,
                "reps": item["reps"],
                "rest_sec": item["rest_sec"],
                "hold_sec": item["hold_sec"],
                "weighted": weighted,
                "cues": item["cues"],
            }
        )
        summary_parts.append(f"{ex_name} {sets_count}x{item['reps']}")

    dur = tpl["duration_min"] - (5 if is_light_week and tpl["duration_min"] >= 25 else 0)
    return {
        "template_key": tpl["key"],
        "equipment_mode": eq,
        "title": tpl["title"],
        "subtitle": f"{dur} min · {tpl['focus']}" + (" (Light Taper)" if is_light_week else ""),
        "description": " · ".join(f"{i + 1}) {p}" for i, p in enumerate(summary_parts)),
        "duration_min": dur,
        "exercises": exercises,
    }


def list_library_templates(equipment_mode: str = "dumbbells") -> dict[str, list[dict[str, Any]]]:
    eq = equipment_mode if equipment_mode in EQUIPMENT_MODES else "dumbbells"
    return {
        "strength": [
            build_strength_or_mobility_spec("strength", idx + 1, "build", eq, t["key"])
            for idx, t in enumerate(STRENGTH_TEMPLATES)
        ],
        "mobility": [
            build_strength_or_mobility_spec("mobility", idx + 1, "build", eq, t["key"])
            for idx, t in enumerate(MOBILITY_TEMPLATES)
        ],
    }


def get_exercise_history_map(db: Session) -> dict[str, dict[str, Any]]:
    """Aggregate latest weight, reps, and personal best per exercise_id across StrengthLog rows."""
    logs = db.query(StrengthLog).order_by(StrengthLog.local_date.asc(), StrengthLog.created_at.asc()).all()
    history: dict[str, dict[str, Any]] = {}

    for log in logs:
        try:
            items = json.loads(log.exercises_json or "[]")
        except json.JSONDecodeError:
            continue
        if not isinstance(items, list):
            continue

        for ex in items:
            if not isinstance(ex, dict) or not ex.get("exercise_id"):
                continue
            ex_id = str(ex["exercise_id"])
            sets = [s for s in (ex.get("sets") or []) if isinstance(s, dict) and s.get("done", True)]
            if not sets:
                continue

            weights = [float(s["weight_kg"]) for s in sets if s.get("weight_kg") is not None and float(s["weight_kg"]) > 0]
            reps_list = [int(s["reps"]) for s in sets if s.get("reps") is not None and int(s["reps"]) > 0]
            last_w = max(weights) if weights else None
            last_r = reps_list[-1] if reps_list else None

            prev = history.get(ex_id, {"exercise_id": ex_id, "name": ex.get("name", ex_id), "best_weight_kg": None, "sessions": 0})
            best_w = prev["best_weight_kg"]
            if last_w is not None:
                best_w = last_w if best_w is None else max(float(best_w), last_w)

            history[ex_id] = {
                "exercise_id": ex_id,
                "name": ex.get("name") or prev["name"],
                "last_weight_kg": last_w if last_w is not None else prev.get("last_weight_kg"),
                "last_reps": last_r if last_r is not None else prev.get("last_reps"),
                "best_weight_kg": best_w,
                "last_date": log.local_date,
                "sessions": int(prev.get("sessions", 0)) + 1,
            }

    return history
