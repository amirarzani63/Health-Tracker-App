"""Rule-based workout plan generator.

Builds a weekly split from the number of training days, picks exercises
per movement pattern for the available equipment, and sets sets/reps/rest
from the goal. Each week adds a simple progression note, with a deload in
the final week of plans that are 4+ weeks long.
"""
import re

EXERCISES = {
    "squat": {"gym": ["Barbell back squat", "Front squat", "Leg press"],
              "home": ["Goblet squat", "Dumbbell split squat"],
              "bodyweight": ["Bodyweight squat", "Bulgarian split squat"]},
    "hinge": {"gym": ["Romanian deadlift", "Conventional deadlift", "Hip thrust"],
              "home": ["Dumbbell Romanian deadlift", "Single-leg RDL"],
              "bodyweight": ["Glute bridge", "Single-leg hip hinge"]},
    "h_push": {"gym": ["Barbell bench press", "Incline dumbbell press", "Machine chest press"],
               "home": ["Dumbbell floor press", "Dumbbell bench press"],
               "bodyweight": ["Push-up", "Decline push-up"]},
    "v_push": {"gym": ["Overhead barbell press", "Seated dumbbell shoulder press"],
               "home": ["Dumbbell shoulder press", "Arnold press"],
               "bodyweight": ["Pike push-up", "Handstand hold (wall)"]},
    "h_pull": {"gym": ["Barbell row", "Seated cable row", "Chest-supported row"],
               "home": ["One-arm dumbbell row", "Band row"],
               "bodyweight": ["Inverted row (table)", "Towel door row"]},
    "v_pull": {"gym": ["Pull-up", "Lat pulldown"],
               "home": ["Band lat pulldown", "Pull-up (doorway bar)"],
               "bodyweight": ["Superman pull", "Pull-up / negative"]},
    "lunge": {"gym": ["Walking lunge", "Step-up"],
              "home": ["Dumbbell reverse lunge", "Step-up"],
              "bodyweight": ["Reverse lunge", "Lateral lunge"]},
    "calf": {"gym": ["Standing calf raise"], "home": ["Single-leg calf raise"], "bodyweight": ["Single-leg calf raise"]},
    "biceps": {"gym": ["EZ-bar curl", "Cable curl"], "home": ["Dumbbell curl", "Hammer curl"], "bodyweight": ["Chin-up hold"]},
    "triceps": {"gym": ["Cable pushdown", "Skull crusher"], "home": ["Overhead dumbbell extension"], "bodyweight": ["Bench dip", "Diamond push-up"]},
    "core": {"gym": ["Cable crunch", "Hanging knee raise"], "home": ["Dead bug", "Plank"], "bodyweight": ["Plank", "Hollow hold"]},
    "carry": {"gym": ["Farmer's carry"], "home": ["Suitcase carry"], "bodyweight": ["Bear crawl"]},
}

# ---- Equipment-aware exercise catalog: (exercise, equipment it needs, type)
# type: bar = barbell lift, mach = machine/cable, db = dumbbell, bw = bodyweight, hard = hard bodyweight
EQUIPMENT_ITEMS = ["dumbbells", "barbell", "bench", "cable", "machines", "pullup", "bands", "kettlebell", "cardio"]
EQUIPMENT_PRESETS = {"gym": set(EQUIPMENT_ITEMS), "home": {"dumbbells", "bench", "bands"}, "bodyweight": set()}
CATALOG = {
    "squat": [("Barbell back squat", {"barbell"}, "bar"), ("Front squat", {"barbell"}, "bar"), ("Leg press", {"machines"}, "mach"),
              ("Goblet squat", {"dumbbells"}, "db"), ("Dumbbell split squat", {"dumbbells"}, "db"),
              ("Bulgarian split squat", {"bench"}, "bw"), ("Bodyweight squat", set(), "bw")],
    "hinge": [("Romanian deadlift", {"barbell"}, "bar"), ("Conventional deadlift", {"barbell"}, "bar"),
              ("Hip thrust", {"barbell", "bench"}, "bar"), ("Dumbbell Romanian deadlift", {"dumbbells"}, "db"),
              ("Dumbbell hip thrust", {"dumbbells", "bench"}, "db"), ("Back extension", {"machines"}, "mach"),
              ("Single-leg RDL", {"dumbbells"}, "db"), ("Glute bridge", set(), "bw"), ("Single-leg hip hinge", set(), "bw")],
    "h_push": [("Barbell bench press", {"barbell", "bench"}, "bar"), ("Dumbbell bench press", {"dumbbells", "bench"}, "db"),
               ("Machine chest press", {"machines"}, "mach"), ("Incline dumbbell press", {"dumbbells", "bench"}, "db"),
               ("Dumbbell floor press", {"dumbbells"}, "db"), ("Push-up", set(), "bw"), ("Decline push-up", set(), "hard")],
    "v_push": [("Overhead barbell press", {"barbell"}, "bar"), ("Seated dumbbell shoulder press", {"dumbbells", "bench"}, "db"),
               ("Dumbbell shoulder press", {"dumbbells"}, "db"), ("Arnold press", {"dumbbells"}, "db"), ("Pike push-up", set(), "hard")],
    "h_pull": [("Barbell row", {"barbell"}, "bar"), ("Seated cable row", {"cable"}, "mach"), ("Chest-supported row", {"dumbbells", "bench"}, "db"),
               ("One-arm dumbbell row", {"dumbbells"}, "db"), ("Band row", {"bands"}, "bw"), ("Inverted row (table)", set(), "hard")],
    "v_pull": [("Pull-up", {"pullup"}, "hard"), ("Lat pulldown", {"cable"}, "mach"), ("Pull-up / negative", {"pullup"}, "hard"),
               ("Band lat pulldown", {"bands"}, "bw"), ("Superman pull", set(), "bw")],
    "lunge": [("Walking lunge", {"dumbbells"}, "db"), ("Step-up", {"dumbbells", "bench"}, "db"), ("Dumbbell reverse lunge", {"dumbbells"}, "db"),
              ("Reverse lunge", set(), "bw"), ("Lateral lunge", set(), "bw")],
    "calf": [("Standing calf raise", {"machines"}, "mach"), ("Single-leg calf raise", set(), "bw")],
    "biceps": [("EZ-bar curl", {"barbell"}, "bar"), ("Cable curl", {"cable"}, "mach"), ("Dumbbell curl", {"dumbbells"}, "db"),
               ("Hammer curl", {"dumbbells"}, "db"), ("Chin-up hold", {"pullup"}, "hard"), ("Concentration curl", {"dumbbells"}, "db")],
    "triceps": [("Cable pushdown", {"cable"}, "mach"), ("Skull crusher", {"barbell", "bench"}, "bar"),
                ("Overhead dumbbell extension", {"dumbbells"}, "db"), ("Bench dip", {"bench"}, "bw"), ("Diamond push-up", set(), "hard")],
    "core": [("Cable crunch", {"cable"}, "mach"), ("Hanging knee raise", {"pullup"}, "bw"), ("Dead bug", set(), "bw"),
             ("Plank", set(), "bw"), ("Hollow hold", set(), "hard")],
    "oblique": [("Cable woodchop", {"cable"}, "mach"), ("Pallof press", {"cable"}, "mach"), ("Band Pallof press", {"bands"}, "bw"),
                ("Side plank", set(), "bw"), ("Russian twist", set(), "bw"), ("Bicycle crunch", set(), "bw")],
    "lower_abs": [("Hanging knee raise", {"pullup"}, "bw"), ("Reverse crunch", set(), "bw"), ("Cable crunch", {"cable"}, "mach"),
                  ("Mountain climbers", set(), "bw"), ("Dead bug", set(), "bw")],
    "carry": [("Farmer's carry", {"dumbbells"}, "db"), ("Suitcase carry", {"dumbbells"}, "db"), ("Bear crawl", set(), "bw")],
}
FOCUS_CATALOG = {
    "waist": [("Cable woodchop", {"cable"}), ("Pallof press", {"cable"}), ("Side plank", set()), ("Bicycle crunch", set()),
              ("Russian twist", set()), ("Reverse crunch", set()), ("Mountain climbers", set())],
    "core": [("Cable crunch", {"cable"}), ("Hanging knee raise", {"pullup"}), ("Dead bug", set()), ("Plank", set()), ("Side plank", set())],
    "shoulders": [("Dumbbell lateral raise", {"dumbbells"}), ("Face pull (cable with rope)", {"cable"}),
                  ("Dumbbell rear-delt fly", {"dumbbells"}), ("Seated dumbbell shoulder press", {"dumbbells", "bench"}),
                  ("Prone Y-T raise", set()), ("Wall slide", set())],
    "arms": [("Cable curl", {"cable"}), ("Rope triceps pushdown (cable)", {"cable"}), ("Hammer curl", {"dumbbells"}),
             ("Overhead dumbbell extension", {"dumbbells"}), ("Diamond push-up", set()), ("Bench dip", {"bench"})],
    "back": [("Face pull (cable with rope)", {"cable"}), ("Back extension", {"machines"}), ("Seated cable row", {"cable"}),
             ("Dumbbell rear-delt fly", {"dumbbells"}), ("One-arm dumbbell row", {"dumbbells"}), ("Superman hold", set()), ("Prone Y-T raise", set())],
    "legs": [("Leg extension", {"machines"}), ("Leg curl", {"machines"}), ("Goblet squat", {"dumbbells"}),
             ("Dumbbell reverse lunge", {"dumbbells"}), ("Bodyweight squat", set()), ("Reverse lunge", set())],
    "glutes": [("Hip thrust", {"barbell", "bench"}), ("Cable glute kickback", {"cable"}), ("Dumbbell hip thrust", {"dumbbells", "bench"}),
               ("Glute bridge", set()), ("Single-leg glute bridge", set())],
    "chest": [("Cable fly", {"cable"}), ("Incline dumbbell press", {"dumbbells", "bench"}), ("Dumbbell fly", {"dumbbells", "bench"}),
              ("Push-up", set()), ("Incline push-up", set())],
}


def equipment_set(equipment: str, equipment_list: list[str] | None = None) -> set[str]:
    if equipment_list:
        return set(equipment_list)
    return set(EQUIPMENT_PRESETS.get(equipment, EQUIPMENT_PRESETS["gym"]))


TOO_HARD_TO_START = {"Pull-up / negative"}  # needs the strength to lower yourself slowly from the bar


def ranked(pattern: str, have: set[str], experience: str, age: int, main: bool) -> list[str]:
    """Exercises for a movement the person can do with their equipment, best fit first.

    Beginners: machines and dumbbells first (easy to learn safely), hard bodyweight moves last.
    Experienced: barbell compound lifts first for the main lifts (the core of proven programs).
    55+: barbell squats/deadlifts moved down in favour of machines and dumbbells (joint-friendly).
    """
    opts = [(n, kind) for n, needs, kind in CATALOG[pattern] if needs <= have
            and (experience == "advanced" or n not in TOO_HARD_TO_START)]
    if experience == "beginner":
        order = {"mach": 0, "db": 1, "bw": 2, "bar": 3, "hard": 4}
    elif main:
        order = {"bar": 0, "db": 1, "mach": 2, "hard": 3, "bw": 4}
    else:
        order = {"mach": 0, "db": 1, "bar": 2, "hard": 3, "bw": 4}
    if age >= 55:
        order["bar"] = 3
    return [n for n, kind in sorted(opts, key=lambda o: order[o[1]])]


# Muscle-group ("body-part") split: each day trains one or two muscle groups. Slots are movement
# patterns from CATALOG or "f:<area>" picks from FOCUS_CATALOG; a day never repeats an exercise.
# Muscle-part slots for the muscle-group split: every part of a muscle gets its own exercise, and a day only
# holds the muscles in its name. Each slot lists (exercise, equipment needed), best first; bodyweight last.
MUSCLE_SLOTS = {
    # chest: upper (incline), middle (flat press), lower (high-to-low), and a stretch / squeeze (fly)
    "chest_upper": [("Incline dumbbell press", {"dumbbells", "bench"}), ("Incline push-up", set())],
    "chest_mid": [("Dumbbell bench press", {"dumbbells", "bench"}), ("Machine chest press", {"machines"}),
                  ("Dumbbell floor press", {"dumbbells"}), ("Push-up", set())],
    "chest_lower": [("Cable crossover (high to low)", {"cable"}), ("Decline dumbbell press", {"dumbbells", "bench"})],
    "chest_fly": [("Dumbbell fly", {"dumbbells", "bench"}), ("Cable fly", {"cable"})],
    # triceps: long head (arm overhead), lateral head (pushdown), medial head (kickback / reverse grip)
    "tri_long": [("Overhead dumbbell extension", {"dumbbells"}), ("Cable overhead triceps extension", {"cable"})],
    "tri_lateral": [("Rope triceps pushdown (cable)", {"cable"}), ("Diamond push-up", set())],
    "tri_medial": [("Dumbbell triceps kickback", {"dumbbells"}), ("Reverse-grip pushdown", {"cable"}), ("Bench dip", {"bench"})],
    # back: lats (width), middle back (thickness), lats again one arm at a time, lower back
    "lats": [("Lat pulldown", {"cable"}), ("Band lat pulldown", {"bands"}), ("Superman pull", set())],
    "midback": [("Seated cable row", {"cable"}), ("Chest-supported row", {"dumbbells", "bench"}), ("Band row", {"bands"}),
                ("Inverted row (table)", set())],
    "lats_row": [("One-arm dumbbell row", {"dumbbells"}), ("Chest-supported row", {"dumbbells", "bench"})],
    "lowerback": [("Back extension", {"machines"}), ("Superman", set())],
    # biceps: long head (arm behind you), short head (concentration), brachialis / forearm (hammer)
    "bi_long": [("Incline dumbbell curl", {"dumbbells", "bench"}), ("Dumbbell curl", {"dumbbells"}), ("Cable curl", {"cable"})],
    "bi_short": [("Concentration curl", {"dumbbells"}), ("Cable curl", {"cable"})],
    "brachialis": [("Hammer curl", {"dumbbells"}), ("Rope hammer curl (cable)", {"cable"})],
    # shoulders: all-round press, front, side, rear, and the traps on top
    "delt_press": [("Seated dumbbell shoulder press", {"dumbbells", "bench"}), ("Dumbbell shoulder press", {"dumbbells"})],
    "delt_front": [("Dumbbell front raise", {"dumbbells"}), ("Cable front raise", {"cable"})],
    "delt_side": [("Dumbbell lateral raise", {"dumbbells"}), ("Cable lateral raise", {"cable"})],
    "delt_rear": [("Dumbbell rear-delt fly", {"dumbbells"}), ("Prone Y-T raise", set())],
    "delt_rear2": [("Face pull (cable with rope)", {"cable"}), ("Band pull-apart", {"bands"})],
    "traps": [("Dumbbell shrug", {"dumbbells"})],
    # legs & glutes: squat, hip hinge, single leg, quads alone, hamstrings alone, glutes, calves
    "legs_squat": [("Goblet squat", {"dumbbells"}), ("Bodyweight squat", set())],
    "legs_hinge": [("Dumbbell Romanian deadlift", {"dumbbells"}), ("Single-leg hip hinge", set())],
    "legs_single": [("Dumbbell split squat", {"dumbbells"}), ("Reverse lunge", set())],
    "quads": [("Leg extension", {"cable"}), ("Leg extension", {"machines"}), ("Step-up", {"dumbbells", "bench"})],
    "hamstrings": [("Leg curl", {"cable"}), ("Leg curl", {"machines"}), ("Single-leg RDL", {"dumbbells"})],
    "glutes": [("Dumbbell hip thrust", {"dumbbells", "bench"}), ("Glute bridge", set())],
    "calves": [("Dumbbell calf raise", {"dumbbells"}), ("Single-leg calf raise", set())],
    # abs: upper, lower, sides (obliques), deep core
    "abs_upper": [("Cable crunch", {"cable"}), ("Crunch", set())],
    "abs_lower": [("Knee raise (tower)", {"pullup"}), ("Reverse crunch", set())],
    "abs_side": [("Side plank", set()), ("Russian twist", set())],
    "abs_deep": [("Plank", set()), ("Dead bug", set())],
}
BODY_PART_DAYS = {
    "chest_tri": ("Chest & triceps", ["m:chest_upper", "m:chest_mid", "m:chest_lower", "m:chest_fly", "m:tri_long", "m:tri_lateral", "m:tri_medial"]),
    "back_bi": ("Back & biceps", ["m:lats", "m:midback", "m:lats_row", "m:lowerback", "m:bi_long", "m:bi_short", "m:brachialis"]),
    "legs": ("Legs & glutes", ["m:legs_squat", "m:legs_hinge", "m:legs_single", "m:quads", "m:hamstrings", "m:glutes", "m:calves"]),
    "shoulders": ("Shoulders", ["m:delt_press", "m:delt_front", "m:delt_side", "m:delt_rear", "m:delt_rear2", "m:traps"]),
    "arms": ("Arms", ["m:bi_long", "m:bi_short", "m:brachialis", "m:tri_long", "m:tri_lateral", "m:tri_medial"]),
    "abs": ("Abs", ["m:abs_upper", "m:abs_lower", "m:abs_side", "m:abs_deep"]),
    "push": ("Chest, shoulders & triceps", ["h_push", "v_push", "f:chest", "f:shoulders", "triceps"]),
    "pull": ("Back & biceps", ["v_pull", "h_pull", "f:back", "biceps"]),
    "legs_abs": ("Legs & abs", ["squat", "hinge", "lunge", "calf", "oblique", "lower_abs"]),
}
BODY_PART_SPLITS = {
    2: ["push", "legs_abs"], 3: ["chest_tri", "back_bi", "legs"],
    4: ["chest_tri", "back_bi", "legs", "shoulders"],
    5: ["chest_tri", "back_bi", "legs", "shoulders", "arms"],
    6: ["chest_tri", "back_bi", "legs", "shoulders", "arms", "abs"],
}
NAMED_SPLITS = {
    "full_body": {2: ["full_a", "full_b"], 3: ["full_a", "full_b", "full_c"], 4: ["full_a", "full_b", "full_a", "full_c"],
                  5: ["full_a", "full_b", "full_c", "full_a", "full_b"], 6: ["full_a", "full_b", "full_c"] * 2},
    "upper_lower": {2: ["upper_a", "lower_a"], 3: ["upper_a", "lower_a", "upper_b"], 4: ["upper_a", "lower_a", "upper_b", "lower_b"],
                    5: ["upper_a", "lower_a", "upper_b", "lower_b", "upper_a"], 6: ["upper_a", "lower_a", "upper_b", "lower_b"] * 2},
    "ppl": {2: ["push", "legs"], 3: ["push", "pull", "legs"], 4: ["push", "pull", "legs", "upper_a"],
            5: ["push", "pull", "legs", "upper_a", "lower_a"], 6: ["push", "pull", "legs"] * 2},
}
SPLIT_BASIS = {
    "body_part": "Muscle-group split: each day focuses on one or two muscle groups (chest & triceps, back & biceps, legs, shoulders & abs), the classic bodybuilding 'bro split' used by most free muscle-building programs.",
    "full_body": "Full body each session (StrongLifts / GZCLP-style).",
    "upper_lower": "Upper/lower split (PHUL-style).",
    "ppl": "Push / pull / legs (Reddit PPL-style).",
}
CARDIO_FINISHER = {"exercise": "Cardio finisher: treadmill incline walk, bike or elliptical (steady, no stopping)",
                   "pattern": "cardio", "sets": 1, "reps": "20 minutes", "rest_s": 0}


PROGRAM_BASIS = {
    2: "Full body A/B twice a week: the minimum that trains every muscle twice weekly (ACSM guideline).",
    3: "Full body A/B/C three times a week: the structure used by popular free programs such as StrongLifts 5x5, Starting Strength and GZCLP.",
    4: "Upper/lower split, 4 days: the classic structure of free programs such as PHUL and the upper/lower templates used by most coaches.",
    5: "Push / pull / legs + upper / lower (PHAT-style), 5 days.",
    6: "Push / pull / legs twice a week: the structure of the popular free Reddit PPL program.",
}
BEGINNER_BASIS = {4: "Full body 4 days alternating A/B/C: beginners progress fastest training each muscle often (like GZCLP / Fierce 5)."}


# Beginners at a full gym: machine and dumbbell versions that are easy to learn safely without a coach.
BEGINNER_GYM = {
    "squat": ["Goblet squat", "Leg press"],
    "hinge": ["Dumbbell Romanian deadlift", "Back extension"],
    "h_push": ["Machine chest press", "Dumbbell bench press"],
    "v_push": ["Seated dumbbell shoulder press", "Dumbbell shoulder press"],
    "h_pull": ["Seated cable row", "One-arm dumbbell row"],
    "v_pull": ["Lat pulldown"],
    "lunge": ["Step-up", "Dumbbell reverse lunge"],
    "biceps": ["Dumbbell curl", "Cable curl"],
    "triceps": ["Cable pushdown", "Overhead dumbbell extension"],
}

DAY_TEMPLATES = {
    "full_a": ("Full Body A", ["squat", "h_push", "h_pull", "hinge", "core"]),
    "full_b": ("Full Body B", ["hinge", "v_push", "v_pull", "lunge", "core"]),
    "full_c": ("Full Body C", ["squat", "h_push", "v_pull", "carry", "core"]),
    "upper_a": ("Upper A", ["h_push", "h_pull", "v_push", "v_pull", "triceps", "biceps"]),
    "upper_b": ("Upper B", ["v_push", "v_pull", "h_push", "h_pull", "biceps", "triceps"]),
    "lower_a": ("Lower A", ["squat", "hinge", "lunge", "calf", "core"]),
    "lower_b": ("Lower B", ["hinge", "squat", "lunge", "calf", "core"]),
    "push": ("Push", ["h_push", "v_push", "h_push", "triceps", "core"]),
    "pull": ("Pull", ["v_pull", "h_pull", "hinge", "biceps", "core"]),
    "legs": ("Legs", ["squat", "hinge", "lunge", "calf", "core"]),
}

SPLITS = {
    2: ["full_a", "full_b"],
    3: ["full_a", "full_b", "full_c"],
    4: ["upper_a", "lower_a", "upper_b", "lower_b"],
    5: ["push", "pull", "legs", "upper_a", "lower_a"],
    6: ["push", "pull", "legs", "push", "pull", "legs"],
}

# Which weekdays to train on, spreading rest days out.
SCHEDULE = {
    2: ["Mon", "Thu"],
    3: ["Mon", "Wed", "Fri"],
    4: ["Mon", "Tue", "Thu", "Fri"],
    5: ["Mon", "Tue", "Wed", "Fri", "Sat"],
    6: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

WARMUP_MIN, SETUP_MIN = 5, 1  # warm-up at the start; walking to the next machine / setting the weight


def _set_seconds(reps) -> float:
    """Time under work for one set: ~3 s per rep (both sides for 'each side'), or the hold time."""
    t = str(reps or "").lower()
    m = re.search(r"(\d+(?:\.\d+)?)(?:\s*[-–]\s*(\d+(?:\.\d+)?))?", t)  # "10-12" or "8"
    avg = (float(m.group(1)) + float(m.group(2) or m.group(1))) / 2 if m else 10
    if "s" in t.replace("sets", "") and ("sec" in t or re.search(r"\d\s*s\b", t)):
        return avg
    return avg * 3 * (2 if "each" in t else 1)


def _minutes_in(reps) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)\s*min", str(reps or ""))
    return float(m.group(1)) if m else 0.0


def normalize_day(day: dict) -> dict:
    """A plan day as it's done now: at least 3 sets per strength exercise, and the session's real length
    from its sets, reps and rests (plus warm-up and any cardio), so time and calories match."""
    day = dict(day)
    if day.get("type") != "strength":
        return day
    exs, total = [], WARMUP_MIN
    for e in day.get("exercises") or []:
        e = dict(e)
        if e.get("pattern") == "cardio" or _minutes_in(e.get("reps")):
            total += _minutes_in(e.get("reps")) * max(1, e.get("sets") or 1)
        else:
            if 1 < (e.get("sets") or 0) < 3:
                e["sets"] = 3
            n = e.get("sets") or 3
            total += SETUP_MIN + (n * _set_seconds(e.get("reps")) + (n - 1) * (e.get("rest_s") or 60)) / 60
        exs.append(e)
    day["exercises"], day["minutes"] = exs, int(round(total / 5) * 5)
    return day


# (sets, reps, rest seconds) for main lifts and accessories
GOAL_SCHEME = {
    "strength": {"main": (5, "3-5", 180), "accessory": (3, "6-8", 120)},
    "hypertrophy": {"main": (4, "6-10", 120), "accessory": (3, "10-15", 75)},
    "fat_loss": {"main": (3, "8-12", 75), "accessory": (3, "12-15", 45)},
    "endurance": {"main": (3, "12-15", 60), "accessory": (2, "15-20", 45)},
    "general": {"main": (3, "8-10", 90), "accessory": (3, "10-12", 60)},
}
MAIN_PATTERNS = {"squat", "hinge", "h_push", "v_push", "h_pull", "v_pull"}
EXPERIENCE_SET_ADJUST = {"beginner": -1, "intermediate": 0, "advanced": 1}

# Cardio sessions keyed by HR zone – maps directly to fenix HR zones.
CARDIO = {
    "endurance": [
        {"name": "Easy aerobic run/ride", "zone": "Zone 2", "minutes": 45},
        {"name": "Tempo intervals 4×6 min", "zone": "Zone 3-4", "minutes": 40},
        {"name": "Long steady session", "zone": "Zone 2", "minutes": 75},
    ],
    "fat_loss": [
        {"name": "Fast walk, jog or bike ride", "zone": "Zone 2", "minutes": 40},
        {"name": "Intervals: 30 seconds hard, 90 seconds easy, 8 times", "zone": "Zone 4-5", "minutes": 25},
    ],
    "general": [{"name": "Easy cardio of choice", "zone": "Zone 2", "minutes": 30}],
    "hypertrophy": [{"name": "Light recovery cardio", "zone": "Zone 1-2", "minutes": 20}],
    "strength": [{"name": "Light recovery cardio", "zone": "Zone 1-2", "minutes": 20}],
}


# Extra exercises for the areas a person wants to work on (added to every strength day, by equipment).
FOCUS_EXTRAS = {
    "core": {"gym": ["Cable crunch", "Hanging knee raise", "Plank"], "home": ["Dead bug", "Plank", "Side plank"],
             "bodyweight": ["Plank", "Dead bug", "Side plank"]},
    "shoulders": {"gym": ["Dumbbell lateral raise", "Face pull (cable with rope)", "Seated dumbbell shoulder press"],
                  "home": ["Dumbbell lateral raise", "Dumbbell rear-delt fly", "Arnold press"],
                  "bodyweight": ["Pike push-up", "Prone Y-T raise", "Wall slide"]},
    "arms": {"gym": ["Cable curl", "Rope triceps pushdown (cable)"], "home": ["Hammer curl", "Overhead dumbbell extension"],
             "bodyweight": ["Diamond push-up", "Bench dip"]},
    "back": {"gym": ["Face pull (cable with rope)", "Back extension", "Seated cable row"],
             "home": ["Dumbbell rear-delt fly", "Superman hold", "One-arm dumbbell row"],
             "bodyweight": ["Superman hold", "Prone Y-T raise", "Inverted row (table)"]},
    "legs": {"gym": ["Leg extension", "Leg curl", "Goblet squat"], "home": ["Goblet squat", "Dumbbell reverse lunge"],
             "bodyweight": ["Bodyweight squat", "Reverse lunge"]},
    "glutes": {"gym": ["Hip thrust", "Cable glute kickback"], "home": ["Dumbbell hip thrust", "Glute bridge"],
               "bodyweight": ["Glute bridge", "Single-leg glute bridge"]},
    "chest": {"gym": ["Incline dumbbell press", "Cable fly"], "home": ["Dumbbell floor press", "Dumbbell fly"],
              "bodyweight": ["Push-up", "Incline push-up"]},
}
FOCUS_LABELS = {"waist": "belly & love handles", "core": "core", "shoulders": "shoulders", "arms": "arms", "back": "back & posture", "legs": "legs",
                "glutes": "glutes", "chest": "chest", "cardio": "stamina", "flexibility": "flexibility"}
# Movement patterns / words to leave out for a sore or injured area, and safer swaps.
INJURY_AVOID = {
    "knees": ({"lunge"}, ("lunge", "split squat", "step-up", "jump")),
    "lower_back": ({"carry"}, ("deadlift", "barbell row", "back squat", "good morning", "back extension", "superman")),
    "shoulders": ({"v_push"}, ("overhead", "shoulder press", "arnold", "pike", "handstand", "dip", "skull", "upright")),
    "wrists": (set(), ("push-up", "plank", "handstand", "crawl", "skull")),
    "neck": (set(), ("crunch", "handstand", "shrug")),
}
INJURY_SWAP = {
    "squat": "Box squat to a bench (pain-free depth)", "hinge": "Glute bridge", "h_push": "Machine chest press",
    "plank": "Dead bug", "push-up": "Dumbbell floor press", "crunch": "Dead bug",
}


# The exact photo (and step-by-step instructions) for every exercise a generated plan can contain.
# "~" = no photo of that exact exercise exists, so a photo of the closest movement is shown.
PHOTO = {
    # muscle-part slots
    "Incline push-up": "Incline Push-Up", "Cable crossover (high to low)": "Cable Crossover",
    "Decline dumbbell press": "Decline Dumbbell Bench Press", "Dumbbell fly": "Dumbbell Flyes", "Cable fly": "Flat Bench Cable Flyes",
    "Cable overhead triceps extension": "Cable Rope Overhead Triceps Extension", "Dumbbell triceps kickback": "Tricep Dumbbell Kickback",
    "Reverse-grip pushdown": "Reverse Grip Triceps Pushdown", "Superman": "Superman",
    "Incline dumbbell curl": "Incline Dumbbell Curl", "Rope hammer curl (cable)": "Cable Hammer Curls - Rope Attachment",
    "Dumbbell front raise": "Front Dumbbell Raise", "Cable front raise": "Front Cable Raise", "Cable lateral raise": "Cable Seated Lateral Raise",
    "Band pull-apart": "Band Pull Apart", "Dumbbell rear-delt fly (seated, lean forward)": "Seated Bent-Over Rear Delt Raise", "Dumbbell shrug": "Dumbbell Shrug", "Leg extension": "Leg Extensions", "Leg curl": "Seated Leg Curl",
    "Dumbbell calf raise": "Standing Dumbbell Calf Raise", "Crunch": "~Cable Crunch", "Knee raise (tower)": "Knee/Hip Raise On Parallel Bars",

    "Barbell back squat": "Barbell Squat", "Front squat": "Front Barbell Squat", "Leg press": "Leg Press",
    "Goblet squat": "Goblet Squat", "Dumbbell split squat": "Split Squat with Dumbbells",
    "Bodyweight squat": "Bodyweight Squat", "Bulgarian split squat": "~Split Squat with Dumbbells",
    "Box squat to a bench (pain-free depth)": "Box Squat",
    "Romanian deadlift": "Romanian Deadlift", "Conventional deadlift": "Barbell Deadlift", "Hip thrust": "Barbell Hip Thrust",
    "Dumbbell Romanian deadlift": "~Romanian Deadlift", "Single-leg RDL": "~Kettlebell One-Legged Deadlift",
    "Glute bridge": "Butt Lift (Bridge)", "Single-leg hip hinge": "~Kettlebell One-Legged Deadlift",
    "Barbell bench press": "Barbell Bench Press - Medium Grip", "Incline dumbbell press": "Incline Dumbbell Press",
    "Machine chest press": "Leverage Chest Press", "Dumbbell floor press": "Dumbbell Floor Press",
    "Dumbbell bench press": "Dumbbell Bench Press", "Push-up": "Pushups", "Decline push-up": "Decline Push-Up",
    "Incline push-up": "Incline Push-Up", "Overhead barbell press": "Barbell Shoulder Press",
    "Seated dumbbell shoulder press": "Dumbbell Shoulder Press", "Dumbbell shoulder press": "Dumbbell Shoulder Press",
    "Arnold press": "Arnold Dumbbell Press", "Pike push-up": "~Handstand Push-Ups", "Handstand hold (wall)": "~Handstand Push-Ups",
    "Barbell row": "Bent Over Barbell Row", "Seated cable row": "Seated Cable Rows", "Chest-supported row": "Dumbbell Incline Row",
    "One-arm dumbbell row": "One-Arm Dumbbell Row", "Band row": "~Seated Cable Rows", "Inverted row (table)": "Inverted Row",
    "Towel door row": "~Inverted Row with Straps", "Pull-up": "Pullups", "Lat pulldown": "Wide-Grip Lat Pulldown",
    "Band lat pulldown": "~Wide-Grip Lat Pulldown", "Pull-up (doorway bar)": "Pullups", "Pull-up / negative": "Pullups",
    "Superman pull": "~Superman", "Walking lunge": "Dumbbell Lunges", "Step-up": "Dumbbell Step Ups",
    "Dumbbell reverse lunge": "Dumbbell Rear Lunge", "Reverse lunge": "Dumbbell Rear Lunge", "Lateral lunge": "~Dumbbell Lunges",
    "Standing calf raise": "Standing Calf Raises", "Single-leg calf raise": "Standing Dumbbell Calf Raise",
    "EZ-bar curl": "EZ-Bar Curl", "Cable curl": "Standing Biceps Cable Curl", "Dumbbell curl": "Dumbbell Bicep Curl",
    "Hammer curl": "Hammer Curls", "Chin-up hold": "Chin-Up", "Concentration curl": "Concentration Curls", "Chest press (multi-gym, seated press arms)": "~Leverage Chest Press",
    "Cable pushdown": "Triceps Pushdown", "Skull crusher": "EZ-Bar Skullcrusher",
    "Overhead dumbbell extension": "Standing Dumbbell Triceps Extension", "Bench dip": "Bench Dips",
    "Diamond push-up": "~Close-Grip Push-Up off of a Dumbbell", "Rope triceps pushdown (cable)": "Triceps Pushdown - Rope Attachment",
    "Cable crunch": "Cable Crunch", "Hanging knee raise": "Hanging Leg Raise", "Dead bug": "Dead Bug", "Plank": "Plank",
    "Hollow hold": "~Flat Bench Lying Leg Raise", "Side plank": "Side Bridge", "Farmer's carry": "Farmer's Walk",
    "Suitcase carry": "~Farmer's Walk", "Bear crawl": "~Plank",
    "Dumbbell lateral raise": "Side Lateral Raise", "Face pull (cable with rope)": "Face Pull",
    "Dumbbell rear-delt fly": "Seated Bent-Over Rear Delt Raise", "Prone Y-T raise": "~Lying Rear Delt Raise",
    "Wall slide": "~Front Raise And Pullover", "Back extension": "Hyperextensions (Back Extensions)", "Superman hold": "Superman",
    "Leg extension": "Leg Extensions", "Leg curl": "Seated Leg Curl", "Cable glute kickback": "One-Legged Cable Kickback",
    "Dumbbell hip thrust": "~Barbell Hip Thrust", "Hip thrust (shoulders on bench, dumbbell on hips)": "~Barbell Hip Thrust", "Single-leg glute bridge": "Single Leg Glute Bridge",
    "Cable fly": "Flat Bench Cable Flyes", "Dumbbell fly": "Dumbbell Flyes",
    "Stretch: hips, hamstrings, chest and shoulders": "~Cat Stretch",
    "Cable woodchop": "Standing Cable Wood Chop", "Pallof press": "Pallof Press", "Band Pallof press": "Pallof Press",
    "Russian twist": "Russian Twist", "Bicycle crunch": "Air Bike", "Reverse crunch": "Reverse Crunch",
    "Mountain climbers": "Mountain Climbers",
    "Cardio finisher: treadmill incline walk, bike or elliptical (steady, no stopping)": "~Walking, Treadmill",
}


def _avoid(exercise: str, pattern: str, injuries: list[str]) -> bool:
    for inj in injuries:
        pats, words = INJURY_AVOID.get(inj, (set(), ()))
        if pattern in pats or any(w in exercise.lower() for w in words):
            return True
    return False


def _safe(exercise: str, pattern: str, injuries: list[str], options: list[str]) -> str | None:
    """The exercise, or a safe alternative for the person's injuries (None = leave it out)."""
    if not _avoid(exercise, pattern, injuries):
        return exercise
    for alt in options:
        if not _avoid(alt, pattern, injuries):
            return alt
    for key, alt in INJURY_SWAP.items():
        if (key == pattern or key in exercise.lower()) and not _avoid(alt, pattern, injuries):
            return alt
    return None


def _week_note(week: int, weeks: int, goal: str) -> str:
    if weeks >= 4 and week == weeks:
        return "Deload: cut sets roughly in half and use ~60% of usual loads. Let your Garmin recovery time come down."
    if week == 1:
        return "Find working weights: finish each set with 2–3 reps in reserve."
    if goal == "strength":
        return "Add 2.5 kg / 5 lb to upper-body lifts and 5 kg / 10 lb to lower-body lifts if all reps were hit last week."
    if goal in ("endurance", "fat_loss"):
        return "Add 1–2 reps per set or ~10% cardio duration versus last week."
    return "Add a rep to each set, or add load once you hit the top of the rep range."


def _pick(slot: str, have: set[str], experience: str, age: int, main: bool, used_day: set, usage: dict,
          injuries: list[str]) -> tuple[str, str] | None:
    """One exercise for a slot that isn't already in today's workout, rotating through the options over the week."""
    if slot.startswith("m:"):  # one part of one muscle (muscle-group split)
        part = slot[2:]
        pool, pattern = [n for n, needs in MUSCLE_SLOTS[part] if needs <= have][:1], part
        if pool and pool[0] in used_day:  # e.g. "Chest-supported row" already used for the middle back
            pool = [n for n, needs in MUSCLE_SLOTS[part] if needs <= have and n not in used_day][:1]
    elif slot.startswith("f:"):
        area = slot[2:]
        pool, pattern = [n for n, needs in FOCUS_CATALOG.get(area, []) if needs <= have], "focus_" + area
    else:
        pool, pattern = ranked(slot, have, experience, age, main), slot
    pool = [n for n in pool if n not in used_day and not _avoid(n, pattern, injuries)]
    if not pool:
        return None
    i = usage.get(slot, 0)
    usage[slot] = i + 1
    return pool[i % len(pool)], pattern


def _styled_plan(goal, days_per_week, weeks, have, experience, include_cardio, focus_areas, injuries,
                 session_minutes, age, bmi, style) -> dict:
    days_per_week = min(6, max(2, days_per_week))
    if style == "body_part":
        keys, templates = list(BODY_PART_SPLITS[days_per_week]), BODY_PART_DAYS
    else:
        keys, templates = NAMED_SPLITS[style][days_per_week], DAY_TEMPLATES
    upper_days = {"chest_tri", "back_bi", "push", "pull", "shoulders_abs", "arms_abs", "shoulders_arms",
                  "upper_a", "upper_b", "full_a", "full_b", "full_c"}
    priority = [a for a in ("arms", "shoulders") if a in focus_areas]
    scheme = GOAL_SCHEME.get(goal, GOAL_SCHEME["general"])
    set_adj = EXPERIENCE_SET_ADJUST.get(experience, 0) - (1 if age >= 60 else 0)
    finisher = goal == "fat_loss" or "waist" in focus_areas or "cardio" in focus_areas or style == "body_part"
    n_abs = 2 if "waist" in focus_areas else 1
    prio = {"arms", "shoulders"} & set(focus_areas)
    fin_min = 0 if not finisher else 15 if prio and session_minutes <= 60 else 20
    max_ex = max(3, min(7, (session_minutes - fin_min - 5 - 3 * n_abs) // 7))
    usage: dict = {}
    training_days = []
    for day_no, (weekday, key) in enumerate(zip(SCHEDULE[days_per_week], keys)):
        title, slots = templates[key]
        slots = list(slots)
        whole = style == "body_part" and any(x.startswith("m:") for x in slots)
        if whole:
            # muscle-group days: every part of each muscle stays; then 2 ab moves (rotating through upper,
            # lower, side and deep abs over the week) and cardio last, in every session
            if key != "abs":
                slots += ["m:abs_upper", "m:abs_lower"] if day_no % 2 == 0 else ["m:abs_side", "m:abs_deep"]
        elif key in upper_days:
            for a in priority:
                if key != "shoulders_arms":
                    slots.insert(min(len(slots), 3), "f:" + a)
        # belly & love handles: every day finishes with an oblique and a lower-ab move
        if "waist" in focus_areas and not whole:  # muscle-group days already end with 2 ab moves
            for extra in ("oblique", "lower_abs"):
                if extra not in slots:
                    slots.append(extra)
        exercises, used = [], set()
        for i, slot in enumerate(slots):
            got = _pick(slot, have, experience, age, i < 2, used, usage, injuries)
            if not got:
                continue
            name, pattern = got
            used.add(name)
            is_main = i < 2 and slot in MAIN_PATTERNS
            sets, reps, rest = scheme["main" if is_main else "accessory"]
            if pattern in ("core", "oblique", "lower_abs") or pattern.startswith(("focus_waist", "abs_")):
                sets, reps, rest = 3, "12-15 each side" if any(w in name.lower() for w in ("chop", "pallof", "twist", "bicycle")) else "12-15", 45
            if any(w in name.lower() for w in ("plank", "hold", "carry", "crawl")):
                reps = "30-45s"
            exercises.append({"exercise": name, "pattern": pattern, "sets": max(3, sets + set_adj), "reps": reps, "rest_s": rest})
        # fit the session: ab moves are quick (~4 min) and always stay; trim lifts, a repeated muscle first
        lifts = lambda: [j for j, e in enumerate(exercises) if e["pattern"] not in ("oblique", "lower_abs", "core")]
        lifts = (lambda: []) if whole else lifts  # muscle-group days: never drop a muscle part
        while len(lifts()) > max_ex:
            js = [j for j in lifts() if j >= 2]
            if not js:
                break
            pats = [exercises[j]["pattern"] for j in lifts()]
            dup = [j for j in js if pats.count(exercises[j]["pattern"]) > 1]
            keep = lambda j: exercises[j]["pattern"] in {"focus_" + a for a in priority} | {
                {"arms": "biceps", "shoulders": "v_push"}[a] for a in priority} | ({"triceps"} if "arms" in priority else set())
            js = [j for j in js if not keep(j)] or js
            dup = [j for j in js if pats.count(exercises[j]["pattern"]) > 1]
            extra = [j for j in js if exercises[j]["pattern"].startswith("focus_")]
            exercises.pop((dup or extra or js)[-1])
        if finisher:
            exercises.append(dict(CARDIO_FINISHER, reps="15 minutes" if whole or session_minutes <= 45 else f"{fin_min} minutes"))
        training_days.append({"weekday": weekday, "type": "strength", "title": title, "minutes": session_minutes, "exercises": exercises})
    days = list(training_days)
    if include_cardio:
        rest_days = [d for d in WEEKDAYS if d not in SCHEDULE[days_per_week] and d != "Sun"]
        sessions = CARDIO.get(goal, CARDIO["general"])
        n_cardio = 2 if goal == "fat_loss" else 1
        for weekday, session in zip(rest_days, (sessions * 3)[:n_cardio]):
            days.append({"weekday": weekday, "type": "cardio", "title": session["name"], "zone": session["zone"],
                         "minutes": min(session["minutes"], max(20, session_minutes)), "exercises": []})
    days.sort(key=lambda d: WEEKDAYS.index(d["weekday"]))
    progression = [{"week": w, "note": _week_note(w, weeks, goal)} for w in range(1, weeks + 1)]
    notes = [f"Program basis: {SPLIT_BASIS[style]} Sets and reps follow NSCA/ACSM ranges for your goal."]
    if "waist" in focus_areas:
        notes.append("Belly & love handles: fat can't be burned from one spot, so the plan combines a calorie deficit, "
                     "a cardio finisher every lifting day and 2 cardio days (to burn overall fat, which comes off the waist too) "
                     "with oblique and lower-ab work every session (to tighten the waist underneath).")
    if priority:
        notes.append("Arms & shoulders are a priority: a full shoulders & arms day plus an extra arm or shoulder move "
                     "on every upper-body day, so they're trained 2-3 times a week (what most muscle-building programs use "
                     "for a lagging area). Bigger, rounder delts and arms show much more as body fat drops.")
    if bmi >= 30:
        notes.append("Cardio is low-impact (incline walk, bike, elliptical) to protect knees and ankles.")
    progression[0]["note"] = " ".join(notes) + " " + progression[0]["note"]
    kit = ("full gym" if {"barbell", "machines", "cable"} <= have else "gym" if have & {"cable", "machines", "barbell"}
           else "home" if have else "no equipment")
    label = {"body_part": "muscle-group split", "full_body": "full body", "upper_lower": "upper/lower", "ppl": "push/pull/legs"}[style]
    name = f"{goal.replace('_', ' ').title()} · {label} · {days_per_week} days/week · {kit}"
    return {"name": name, "goal": goal, "weeks": weeks, "days": _fit(days, session_minutes), "progression": progression}


def _fit(days: list, session_minutes: int) -> list:
    """Every strength session at 3+ sets, trimmed (last extra exercise first, keeping 3) to fit the time you have."""
    out = []
    for d in days:
        d = normalize_day(d)
        while d.get("type") == "strength" and d["minutes"] > session_minutes * 1.1:
            lifts = [i for i, e in enumerate(d["exercises"]) if e.get("pattern") != "cardio" and not _minutes_in(e.get("reps"))]
            if len(lifts) <= 3:  # already the fewest exercises: take a set off the biggest (never below 3)
                big = max(lifts, key=lambda i: d["exercises"][i].get("sets") or 0)
                if (d["exercises"][big].get("sets") or 0) <= 3:
                    break
                exs = [dict(e) for e in d["exercises"]]
                exs[big]["sets"] -= 1
                d = normalize_day({**d, "exercises": exs})
                continue
            d = normalize_day({**d, "exercises": [e for i, e in enumerate(d["exercises"]) if i != lifts[-1]]})
        out.append(d)
    return out


def generate_plan(goal: str = "general", days_per_week: int = 4, weeks: int = 4,
                  equipment: str = "gym", experience: str = "intermediate",
                  include_cardio: bool = True, focus_areas: list[str] | None = None,
                  injuries: list[str] | None = None, session_minutes: int = 60,
                  equipment_list: list[str] | None = None, age: int = 35, sex: str = "male", bmi: float = 24,
                  split_style: str = "auto") -> dict:
    have = equipment_set(equipment, equipment_list)
    if split_style in ("body_part", "full_body", "upper_lower", "ppl"):
        p = _styled_plan(goal, days_per_week, weeks, have, experience, include_cardio, focus_areas or [],
                            [i for i in (injuries or []) if i != "none"], session_minutes, age, bmi, split_style)
        p["days"] = _fit(p["days"], session_minutes)
        return p
    focus_areas, injuries = focus_areas or [], [i for i in (injuries or []) if i != "none"]
    # roughly 8-10 minutes per exercise including rest; the warm-up takes the rest
    max_ex = max(3, min(8, (session_minutes - 5) // 8))
    days_per_week = min(6, max(2, days_per_week))
    if experience == "beginner" and days_per_week > 4:
        days_per_week = 4  # beginners progress best on full-body / upper-lower
    split = SPLITS[days_per_week]
    if experience == "beginner" and days_per_week == 4:
        split = ["full_a", "full_b", "full_a", "full_c"]

    beginner_gym = experience == "beginner" and "barbell" in have
    scheme = GOAL_SCHEME.get(goal, GOAL_SCHEME["general"])
    set_adj = EXPERIENCE_SET_ADJUST.get(experience, 0) - (1 if age >= 60 else 0)  # 60+: a little less volume
    usage: dict[str, int] = {}

    training_days = []
    for weekday, key in zip(SCHEDULE[days_per_week], split):
        title, patterns = DAY_TEMPLATES[key]
        exercises = []
        for i, pattern in enumerate(patterns):
            options = ranked(pattern, have, experience, age, i < 2 and pattern in MAIN_PATTERNS)
            if not options:  # nothing this person has equipment for (e.g. curls with no weights): skip, never guess
                continue
            idx = usage.get(pattern, 0)
            usage[pattern] = idx + 1
            is_main = i < 2 and pattern in MAIN_PATTERNS
            sets, reps, rest = scheme["main" if is_main else "accessory"]
            exercise = _safe(options[idx % len(options)], pattern, injuries, options)
            if exercise is None:
                continue
            if pattern == "carry" or any(w in exercise.lower() for w in ("plank", "hold", "crawl")):
                reps = "30-45s"
            exercises.append({
                "exercise": exercise,
                "pattern": pattern,
                "sets": max(3, sets + set_adj),
                "reps": reps,
                "rest_s": rest,
            })
        # the person's focus areas: one extra exercise each, rotating, most important first
        extra_n = 0
        for area in focus_areas:
            pool = [n for n, needs in FOCUS_CATALOG.get(area, []) if needs <= have]
            for k in range(len(pool)):
                ex = pool[(usage.get("focus:" + area, 0) + k) % len(pool)]
                if _avoid(ex, "", injuries) or any(e["exercise"] == ex for e in exercises):
                    continue
                usage["focus:" + area] = usage.get("focus:" + area, 0) + k + 1
                hold = any(w in ex.lower() for w in ("plank", "hold"))
                exercises.insert(min(len(exercises), 2 + extra_n), {"exercise": ex, "pattern": "focus_" + area,
                                  "sets": 3, "reps": "30-45s" if hold else "10-15", "rest_s": 60, "focus": area})
                extra_n += 1
                break
        # fit the session length: drop the least important accessories first (never the focus work)
        while len(exercises) > max_ex:
            drop = next((i for i in range(len(exercises) - 1, -1, -1) if not exercises[i].get("focus")
                         and exercises[i]["pattern"] not in MAIN_PATTERNS), None)
            if drop is None:
                drop = next((i for i in range(len(exercises) - 1, -1, -1) if not exercises[i].get("focus")), len(exercises) - 1)
            exercises.pop(drop)
        if focus_areas:
            title += " + " + " & ".join(FOCUS_LABELS.get(a, a) for a in focus_areas[:2] if a in FOCUS_CATALOG)
        if "flexibility" in focus_areas:
            exercises.append({"exercise": "Stretch: hips, hamstrings, chest and shoulders", "pattern": "mobility",
                              "sets": 1, "reps": "8 minutes", "rest_s": 0, "focus": "flexibility"})
        training_days.append({"weekday": weekday, "type": "strength", "title": title.replace(" + ", " + ", 1),
                              "minutes": session_minutes, "exercises": exercises})

    days = list(training_days)
    if include_cardio:
        rest_days = [d for d in WEEKDAYS if d not in SCHEDULE[days_per_week] and d != "Sun"]
        sessions = CARDIO.get(goal, CARDIO["general"])
        n_cardio = 3 if goal == "endurance" else 2 if goal == "fat_loss" else 1
        if "cardio" in focus_areas:
            n_cardio += 1
        for weekday, session in zip(rest_days, (sessions * 3)[:n_cardio]):
            days.append({"weekday": weekday, "type": "cardio", "title": session["name"],
                         "zone": session["zone"], "minutes": min(session["minutes"], max(20, session_minutes)), "exercises": []})
    days.sort(key=lambda d: WEEKDAYS.index(d["weekday"]))

    progression = [{"week": w, "note": _week_note(w, weeks, goal)} for w in range(1, weeks + 1)]
    if beginner_gym and weeks >= 4:
        progression[-2]["note"] += (" Moves feeling easy with good form? Next plan can use barbell versions "
                                    "(squat, bench press, deadlift): set your fitness level to 'Some experience' in About me.")
    basis = (BEGINNER_BASIS.get(days_per_week) if experience == "beginner" else None) or PROGRAM_BASIS[days_per_week]
    notes = [f"Program basis: {basis} Sets and reps follow NSCA/ACSM ranges for your goal "
             f"({'3-6 reps for strength' if goal == 'strength' else '6-12 reps for muscle' if goal == 'hypertrophy' else '8-15 reps'})."]
    if age >= 60:
        notes.append("Age 60+: one fewer round per exercise and machines/dumbbells first, to protect joints while building strength.")
    if bmi >= 30:
        notes.append("Cardio is low-impact (bike, elliptical, incline walking) to protect knees and ankles.")
    progression[0]["note"] = " ".join(notes) + " " + progression[0]["note"]
    kit = ("full gym" if {"barbell", "machines", "cable"} <= have else "gym" if have & {"cable", "machines", "barbell"}
           else "home" if have else "no equipment")
    name = f"{goal.replace('_', ' ').title()} · {days_per_week} days/week · {kit}"
    return {"name": name, "goal": goal, "weeks": weeks, "days": days, "progression": progression}


def readiness(stats) -> dict:
    """Simple training-readiness hint from Garmin daily stats."""
    if stats is None:
        return {"level": "unknown", "message": "Sync Garmin to get readiness hints from sleep and Body Battery."}
    signals = []
    level = "good"
    if stats.body_battery_high is not None and stats.body_battery_high < 40:
        level = "low"
        signals.append(f"Body Battery only peaked at {stats.body_battery_high}")
    if stats.sleep_s is not None and stats.sleep_s < 6 * 3600:
        level = "low" if level == "low" else "moderate"
        signals.append(f"{stats.sleep_s / 3600:.1f} h sleep")
    if stats.avg_stress is not None and stats.avg_stress > 50:
        level = "moderate" if level == "good" else level
        signals.append(f"high stress ({stats.avg_stress})")
    messages = {
        "good": "Recovered — go ahead with today's planned session.",
        "moderate": "Partly recovered — train, but keep 1–2 extra reps in reserve.",
        "low": "Low recovery — consider swapping today for Zone 1–2 cardio or mobility.",
    }
    msg = messages[level]
    if signals:
        msg += " (" + ", ".join(signals) + ")"
    return {"level": level, "message": msg}
