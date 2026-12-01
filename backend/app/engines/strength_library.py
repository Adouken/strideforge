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
    steps: list[str] | None = None,
    common_mistake: str = "",
    target_muscles: list[str] | None = None,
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
        "steps": steps or [],
        "common_mistake": common_mistake,
        "target_muscles": target_muscles or [muscle_group],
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
                target_muscles=["Quads", "Gluteus Maximus", "Hip Stabilisers"],
                steps=[
                    "Stand two steps ahead of a bench/sofa and place your back laces flat behind you.",
                    "Lower your back knee vertically toward the floor over 2 seconds with a slight forward torso lean.",
                    "Drive evenly through your front heel and midfoot to stand tall without locking out hard.",
                ],
                common_mistake="Letting the front knee cave inward or standing too close so the front heel lifts.",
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
                target_muscles=["Hamstrings", "Glute Medius", "Foot Tripod"],
                steps=[
                    "Root your standing foot tripod firmly into the floor with a slight 15-degree knee bend.",
                    "Push hips straight back as your torso lowers and back leg extends in one rigid line.",
                    "Stop at mid-shin hamstring tension, squeeze your standing glute, and pull hips forward to upright.",
                ],
                common_mistake="Rotating the lifted hip open toward the ceiling or rounding the lower back.",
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
                target_muscles=["Gastrocnemius", "Achilles Tendon", "Foot Intrinsics"],
                steps=[
                    "Place the ball of one foot on a step edge with fingertips lightly balanced on a wall/rail.",
                    "Lower your heel slowly below the step over 2–3 seconds and pause 1 second in a deep stretch.",
                    "Drive straight up onto the ball of your big toe as high as possible with knee straight.",
                ],
                common_mistake="Bouncing through the bottom or rolling outward onto the pinky-toe side.",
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
                target_muscles=["Gluteus Medius", "Tensor Fasciae Latae", "Pelvis Control"],
                steps=[
                    "Set up with steady pelvic alignment (side-lying with wall behind, or athletic quarter-squat with band).",
                    "Lead with the heel and turn toes slightly inward as you lift or step laterally.",
                    "Control the return slowly without letting the pelvis drop or knees collapse inward.",
                ],
                common_mistake="Turning toes skyward and letting front hip flexors take over from the side glute.",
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
                target_muscles=["Obliques", "Quadratus Lumborum", "Glute Medius"],
                steps=[
                    "Stack forearm directly under your shoulder with ankles, hips, and shoulders in one line.",
                    "Press ribs and hips upward away from the floor to form a straight side bridge.",
                    "Tap the bottom hip gently down with control and drive back up without twisting forward.",
                ],
                common_mistake="Letting top shoulder sag forward or hiking bottom shoulder toward the ear.",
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
                target_muscles=["Gluteus Maximus", "Hamstrings", "Core"],
                steps=[
                    "Rest shoulder blades evenly across bench edge (or lie supine for floor bridge) with shins vertical at top.",
                    "Tuck chin slightly, brace ribs down, and drive hips upward through your heels.",
                    "Hold peak glute squeeze for 1 full second before lowering smoothly under control.",
                ],
                common_mistake="Over-arching the lower back at lockout instead of rotating from the pelvis.",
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
                target_muscles=["Quads", "Glutes", "Hip Flexors (Drive)"],
                steps=[
                    "Plant one full foot flat on a knee-height step or sturdy box with slight forward lean.",
                    "Press downward through the elevated heel to pull yourself tall without bounding off the floor.",
                    "Drive the opposite knee to hip height, pause briefly on balance, and lower slowly for 2 seconds.",
                ],
                common_mistake="Pushing explosively off the back calf instead of loading the top working leg.",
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
                target_muscles=["Soleus", "Achilles Tendon"],
                steps=[
                    "Sit with knee bent near 90 degrees and load the thigh above the knee (or hold a bent-knee wall sit).",
                    "Drop heel all the way down until you feel a clear lower-calf stretch.",
                    "Press high onto the forefoot with bent knee, pause 1 second at top, and lower in 3 seconds.",
                ],
                common_mistake="Rushing short bouncy reps or letting the knee angle straighten.",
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
                target_muscles=["Hamstrings", "Glutes"],
                steps=[
                    "Lift hips into a glute bridge with heels resting on sliders, stability ball, or machine pad.",
                    "Extend knees slowly while fighting to keep hips level and high off the floor.",
                    "Pull heels firmly back toward glutes without jerking through the lower back.",
                ],
                common_mistake="Dropping hips toward the mat mid-rep to ease tension off the hamstrings.",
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
                target_muscles=["Transverse Abdominis", "Pelvic Floor", "Hip Control"],
                steps=[
                    "Lie on your back with knees over hips at 90 degrees and hands pointing straight toward ceiling.",
                    "Exhale to flatten your lower back snugly against the floor.",
                    "Reach opposite heel and arm out slowly just above the floor while keeping your back flat, then return.",
                ],
                common_mistake="Letting the lower back arch off the mat when lowering the leg.",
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
                target_muscles=["Quads", "Glutes", "Adductors"],
                steps=[
                    "Set feet just outside hip width, toes angled out slightly, weight balanced mid-foot.",
                    "Break simultaneously at hips and knees to lower for a steady 3-second count until thighs pass parallel.",
                    "Drive floor away evenly with both feet to stand tall without knees kissing inward.",
                ],
                common_mistake="Heels rising off the floor or knees collapsing inward on the ascent.",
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
                target_muscles=["Glutes", "Quads", "Single-Leg Balance"],
                steps=[
                    "Stand tall with hip-width stance and take a controlled step back onto the ball of your rear foot.",
                    "Lower both knees toward 90 degrees, keeping 75% of your weight over the front midfoot.",
                    "Push cleanly through the front heel back to standing (or float straight into a high knee drive).",
                ],
                common_mistake="Stepping on a tightrope directly behind the front foot and wobbling sideways.",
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
                target_muscles=["Achilles Tendon", "Soleus", "Gastrocnemius"],
                steps=[
                    "Stand on one foot holding fingertips lightly to a wall, slight bend in the knee.",
                    "Raise heel cleanly to mid-high position with steady pressure through the big toe mound.",
                    "Hold completely still for the full 35s count without bobbing up and down.",
                ],
                common_mistake="Letting the heel slowly sink down or shifting weight to the other leg.",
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
                target_muscles=["Tibialis Anterior", "Ankle Dorsiflexors"],
                steps=[
                    "Lean hips and upper back flat against a wall with heels planted 30–50cm out front.",
                    "Keeping legs straight, pull toes and forefeet forcefully up toward your shins.",
                    "Pause 1 second at peak contraction, then lower feet smoothly down without slamming.",
                ],
                common_mistake="Bending knees or bending forward at the waist instead of pivoting strictly from the ankles.",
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
                target_muscles=["Multifidus", "Obliques", "Posterior Chain"],
                steps=[
                    "Start on all fours with wrists under shoulders, knees under hips, and neutral flat spine.",
                    "Brace core and simultaneously reach right arm forward and push left heel straight back.",
                    "Pause 3 full seconds with level hips before smoothly switching sides.",
                ],
                common_mistake="Kicking the back leg high into low-back extension instead of reaching straight back.",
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
                target_muscles=["Achilles Tendon", "Calves", "Plantar Spring"],
                steps=[
                    "Stand tall with ribs stacked over hips and knees softly unlocked (~5 degrees).",
                    "Pull toes up mid-air so you strike on the balls of your feet like a bouncy pogo stick.",
                    "Rebound immediately upward with minimal ground contact time and quiet rhythmic landings.",
                ],
                common_mistake="Deeply bending the knees like a squat jump or landing hard onto flat heels.",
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
                target_muscles=["Hamstrings", "Gluteus Maximus"],
                steps=[
                    "Place 85% weight on your front foot and tuck the back foot lightly beside/behind the heel as a kickstand.",
                    "Push hips straight back while keeping your spine long and weights grazing the front shin.",
                    "Squeeze front glute and drive hips cleanly back under shoulders.",
                ],
                common_mistake="Reaching arms downward by rounding the upper back instead of hinging hips back.",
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
                target_muscles=["Adductors", "Obliques", "Hip Stabilisers"],
                steps=[
                    "Set up on one elbow perpendicular to a sofa/bench and place your top inner knee (short lever) or ankle on top.",
                    "Press downward with the top leg and lift your hips off the floor into a straight line.",
                    "Hold the bottom leg just hovering underneath while breathing calmly for the full 30s.",
                ],
                common_mistake="Dropping hips out of alignment or rotating torso toward the floor.",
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
                target_muscles=["Gastrocnemius", "Soleus", "Ankle Power"],
                steps=[
                    "Stand balanced on one leg holding light support or a dumbbell at your side.",
                    "Push briskly onto your forefoot over 1 second, rising straight above the first/second toes.",
                    "Lower heel slowly for 2 full seconds without collapsing inward.",
                ],
                common_mistake="Cutting the range short at the top or wobbling ankle outward.",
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
                target_muscles=["Deep Core", "Obliques", "Shoulder Girdle"],
                steps=[
                    "Hold a strong high plank with hands under shoulders and feet spaced wider than hip width.",
                    "Brace glutes and abs to lock your pelvis level before lifting one hand.",
                    "Tap opposite shoulder (or drag weight cleanly across) with zero side-to-side hip sway.",
                ],
                common_mistake="Hiking or rotating hips toward one side on each tap.",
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
                target_muscles=["Psoas / Hip Flexors", "Rectus Femoris"],
                steps=[
                    "Place back knee on a cushion with back foot resting up on a wall or sofa behind you.",
                    "Step the front leg forward into a 90-degree lunge and slowly raise torso tall.",
                    "Tuck tailbone under and squeeze back glute gently until you feel the front hip lengthen.",
                ],
                common_mistake="Arching lower back forward to force chest upright instead of keeping pelvis tucked.",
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
                target_muscles=["Hip Rotators", "Glute Medius", "Hip Capsule"],
                steps=[
                    "Sit on the floor with front shin across you at 90 degrees and back thigh angled out at 90 degrees.",
                    "Keep heels pinned on the floor and spine tall (fingertips behind for light support if needed).",
                    "Lift knees through center smoothly like windshield wipers to mirror on the opposite side.",
                ],
                common_mistake="Slumping lower back or dragging feet along the mat instead of rotating the hip joints.",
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
                target_muscles=["Ankle Joint Capsule", "Soleus", "Achilles"],
                steps=[
                    "Kneel in a half-kneeling stance facing a wall with front big toe ~10cm away.",
                    "Keeping the entire front heel glued flat to the floor, drive your front knee straight forward toward the wall.",
                    "Pause 1–2 seconds at end range, rock back cleanly, and repeat smoothly.",
                ],
                common_mistake="Letting the front heel pop off the floor or collapsing the arch inward.",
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
                target_muscles=["Hip Flexors", "Thoracic Spine", "Hamstrings"],
                steps=[
                    "Step one foot outside your matching hand into a long runner's lunge with back knee strong.",
                    "Drop your inside elbow down toward your front ankle and hold one calm breath.",
                    "Sweep that same hand skyward while turning your chest toward the front knee.",
                ],
                common_mistake="Twisting only the arm back without actually rotating through the upper back.",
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
                target_muscles=["Piriformis", "Gluteus Medius", "External Rotators"],
                steps=[
                    "Slide one front shin diagonally across the mat (or elevated bench) while extending the back leg straight.",
                    "Keep both hip bones pointing squarely forward—place a cushion under the front hip if hovering.",
                    "Hinge chest forward gently and take 6 slow nasal breaths to let deep glute tension release.",
                ],
                common_mistake="Forcing the shin flat at 90 degrees if the front knee feels pinched.",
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
                target_muscles=["Hamstrings", "Sciatic Nerve Glide"],
                steps=[
                    "Lie on your back, interlace fingers behind one thigh perpendicular to the floor, opposite leg resting flat.",
                    "Keep your thigh completely vertical while extending lower leg smoothly toward straight.",
                    "Hold 1 second at gentle tension (never pain), relax calf/knee down, and repeat rhythmically.",
                ],
                common_mistake="Letting the thigh fall away from vertical or lifting head/neck off the mat.",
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
                target_muscles=["Thoracic Spine", "Pecs", "Rib Cage Rotation"],
                steps=[
                    "Lie on your side with bottom leg straight and top knee tucked onto a cushion/roller at hip height.",
                    "Extend arms straight out in front with palms touching.",
                    "Sweep top arm in a wide rainbow arc across to the opposite side while following it with your eyes.",
                ],
                common_mistake="Letting the pinned top knee lift off the pillow so the lower back twists instead.",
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
                target_muscles=["Adductors", "Inner Hamstrings", "Pelvis"],
                steps=[
                    "Start on hands and knees, then shoot one leg straight out to the side with foot planted flat.",
                    "Keep lower back neutral as you sit your hips smoothly backward toward your kneeling heel.",
                    "Pause 1–2s at a comfortable inner-thigh stretch, then rock forward smoothly.",
                ],
                common_mistake="Rounding the lower back under instead of hinging cleanly at the hips.",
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
                target_muscles=["Hip Flexors", "Groin", "Ankles"],
                steps=[
                    "Hold a doorframe or light weight at chest height and lower into a comfortable deep squat.",
                    "Plant elbows inside your knees and gently pry knees outward while shifting weight left to right.",
                    "Keep chest open and breathe calmly into your lower ribs.",
                ],
                common_mistake="Letting heels roll off the ground—elevate heels on a thin mat/book if tight.",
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
                target_muscles=["Gastrocnemius", "Soleus", "Plantar Fascia"],
                steps=[
                    "Place hands on wall and step one foot straight back, keeping rear toes pointed directly forward.",
                    "Lean hips forward with rear knee locked straight for 25s (targets upper gastroc calf).",
                    "Keep rear heel down and gently bend the rear knee for the remaining 20s (targets deep soleus).",
                ],
                common_mistake="Turning the back foot outward, which shifts tension away from the Achilles.",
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
                target_muscles=["Thoracic Spine", "Lumbar Spine", "Pelvis Tilt"],
                steps=[
                    "Set up on hands and knees with wrists directly under shoulders and knees under hips.",
                    "Exhale slowly while pressing the floor away and arching spine skyward one vertebra at a time.",
                    "Inhale softly while letting belly sink toward floor and lifting breastbone gently forward.",
                ],
                common_mistake="Moving too fast or hinging only in the neck and lower back.",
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
                target_muscles=["Latissimus Dorsi", "Quadratus Lumborum", "Thoracic Ribs"],
                steps=[
                    "Kneel with knees wide and big toes touching, sinking hips comfortably back toward heels.",
                    "Walk both hands forward and ~30 degrees to the left until the right side-body lengthens.",
                    "Breathe 4 slow cycles into your right rib cage before walking hands cleanly to the opposite side.",
                ],
                common_mistake="Letting the opposite hip float up when reaching across.",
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
                target_muscles=["Gluteus Maximus", "Piriformis"],
                steps=[
                    "Lie comfortably flat with knees bent and cross one outer ankle onto the opposite thigh.",
                    "Reach arms behind the supporting thigh (or shin) and draw knees lightly toward chest.",
                    "Keep head resting heavy on the floor and hold smooth nasal breaths.",
                ],
                common_mistake="Curving upper back/neck off the mat to pull legs harder.",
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
                target_muscles=["Gastrocnemius", "Soleus", "Achilles"],
                steps=[
                    "Press hips up and back into an inverted V (Downward Dog) or rest calf atop a foam roller.",
                    "Slowly pedal one heel down toward the floor for 2–3 seconds while bending the opposite knee.",
                    "Alternate fluidly leg-to-leg without forcing cramped calves.",
                ],
                common_mistake="Dumping weight onto wrists by letting shoulders shift too far over hands.",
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
                target_muscles=["Parasympathetic Recovery", "Venous Return", "Lower Spine"],
                steps=[
                    "Scoot hips near a wall or sofa edge and swing legs vertically upward with relaxed knees.",
                    "Let arms fall open palms-up beside your torso and soften shoulders into the mat.",
                    "Breathe smoothly on a 4-second nasal inhale and slow 6-second exhale for 2 minutes.",
                ],
                common_mistake="Forcing knees rigidly locked straight if hamstrings are tight—stay comfortable.",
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
                "steps": list(item["steps"]),
                "common_mistake": item["common_mistake"],
                "target_muscles": list(item["target_muscles"]),
                "video_query": f"{ex_name} proper form tutorial",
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
