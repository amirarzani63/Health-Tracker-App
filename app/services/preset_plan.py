"""The 13-week fat-loss plan agreed with the user (Nov 2026): 105.5 kg -> 95 kg, home dumbbells + bands.

Installed once at start-up (guarded by a marker), then it is an ordinary plan the user can move or replace.
"""

from datetime import date

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Goals, Profile, StoredSecret, WeightEntry, WorkoutPlan

MARKER = "preset:fatloss-95-v5"
PLAN_NAME = "Lose 10.5 kg in 13 weeks · home"
PLAN_NAME_GYM = "Lose 10.5 kg in 13 weeks · building gym"


def ex(name, sets, reps, rest=75, pattern=""):
    return {"exercise": name, "pattern": pattern, "sets": sets, "reps": reps, "rest_s": rest}


# Beginner-friendly: 3 sets, simple moves, 60-75 s rest, then a steady cardio block so every
# session burns ~500+ kcal at ~105 kg (weights ~3.5 MET, brisk walk/bike ~4.5-6.5 MET).
CARDIO_FINISH = ex("Treadmill walk or bike (no stopping)", 1, "25 minutes", 0, "cardio")


def gx(name, photo, sets, reps, rest=75, pattern=""):
    """An exercise done with the user's gym equipment; ``photo`` is the matching library photo."""
    return {**ex(name, sets, reps, rest, pattern), "photo": photo}


# Only equipment in the user's building gym (photos, Nov 2026): dumbbell rack, adjustable benches, an Inspire
# multi-gym ("cable station": seated chest press arms, lat pulldown, seated low row, leg extension / leg curl,
# high and low pulleys with a rope), a Hoist pull-up / dip / knee-raise tower, an ab-crunch bench,
# back-extension bench, stability ball, 2 treadmills, upright + recumbent bike, elliptical.
# No barbell or EZ bar ("halter" = barbell, user Nov 27). Every gym day uses the multi-gym.
PRESET_VERSION = 5  # bump when DAYS change, so saved copies of this plan are refreshed
# Gym rule: cardio machines max 30 minutes at a time.
FINISH_15 = ex("Treadmill walk or bike (no stopping)", 1, "15 minutes", 0, "cardio")

# The user's own exercise list (Nov 29), mostly dumbbells and bodyweight, plus the gym's simple machines where they
# cover a part the list doesn't. Each day has only the muscles in its name, every part of each muscle, then
# 2 ab exercises and cardio of the user's choice. No resistance bands in this gym (band moves -> the multi-gym cable).
# gx(...) = an exact library photo; ex(...) = no exact photo in the library (the app says so instead of guessing).
DAYS = [
    {"weekday": "Mon", "type": "strength", "title": "Chest & triceps", "exercises": [
        gx("Dumbbell floor press (or on the flat bench)", "Dumbbell Floor Press", 3, "10-12", 75, "chest_mid"),
        gx("Decline push-up (feet on the bench)", "Decline Push-Up", 3, "8-12", 60, "chest_upper"),
        gx("Incline push-up (hands on the bench)", "Incline Push-Up", 3, "10-15", 60, "chest_lower"),
        ex("Dumbbell squeeze press (dumbbells pressed together)", 3, "10-12", 60, "chest_inner"),
        ex("Dumbbell floor fly", 3, "12", 60, "chest_fly"),
        ex("Chest press (multi-gym, seated press arms)", 3, "10-12", 75, "chest_machine"),
        gx("Dumbbell overhead triceps extension (both hands, one dumbbell)", "Standing Dumbbell Triceps Extension", 3, "10-12", 60, "tri_long"),
        gx("Lying dumbbell triceps extension (on the bench)", "Lying Dumbbell Tricep Extension", 3, "10-12", 60, "tri_long2"),
        gx("Dumbbell triceps kickback (hand on bench)", "Tricep Dumbbell Kickback", 3, "12", 60, "tri_lateral"),
        gx("Chair dip (on the bench)", "Bench Dips", 3, "8-12", 60, "tri_all"),
        gx("Cable crunch (kneeling, rope on the cable station)", "Cable Crunch", 3, "12-15", 45, "abs_upper"),
        gx("Knee raise (on the dip / knee-raise tower)", "Knee/Hip Raise On Parallel Bars", 3, "10-12", 45, "abs_lower"),
        FINISH_15,
    ]},
    {"weekday": "Tue", "type": "strength", "title": "Back & biceps", "exercises": [
        gx("Lat pulldown (cable station)", "Wide-Grip Lat Pulldown", 3, "10-12", 75, "lats"),
        gx("One-arm dumbbell row (hand on bench)", "One-Arm Dumbbell Row", 3, "10-12", 75, "lats_row"),
        gx("Chest-supported dumbbell row (chest on the incline bench)", "Dumbbell Incline Row", 3, "10-12", 75, "midback"),
        gx("Dumbbell pullover (across the bench)", "Straight-Arm Dumbbell Pullover", 3, "12", 60, "lats_stretch"),
        ex("Prone reverse snow angel (lying face down)", 3, "10-12", 45, "upper_back"),
        ex("Dumbbell deadlift", 3, "10", 75, "lowerback"),
        gx("Standing dumbbell curl", "Dumbbell Bicep Curl", 3, "10-12", 60, "bi_long"),
        gx("Concentration curl (dumbbell, seated on the bench)", "Concentration Curls", 3, "12", 60, "bi_short"),
        gx("Dumbbell hammer curl", "Hammer Curls", 3, "12", 60, "brachialis"),
        gx("Zottman curl", "Zottman Curl", 3, "10", 60, "forearm"),
        gx("Side plank", "Side Bridge", 3, "hold 20-30 seconds each side", 45, "abs_side"),
        gx("Plank", "Plank", 3, "hold 30-45 seconds", 45, "abs_deep"),
        FINISH_15,
    ]},
    {"weekday": "Wed", "type": "cardio", "title": "Cardio machines", "zone": "Zone 2", "minutes": 60, "exercises": []},
    {"weekday": "Thu", "type": "strength", "title": "Legs & glutes", "exercises": [
        gx("Goblet squat (one dumbbell)", "Goblet Squat", 3, "10-12", 75, "legs_squat"),
        ex("Dumbbell Romanian deadlift", 3, "10-12", 75, "legs_hinge"),
        ex("Bulgarian split squat (back foot on the bench)", 3, "8-10 each leg", 75, "legs_single"),
        gx("Dumbbell step-up (onto the bench)", "Dumbbell Step Ups", 3, "10 each leg", 60, "legs_step"),
        gx("Dumbbell sumo squat", "Plie Dumbbell Squat", 3, "12", 60, "inner_thigh"),
        gx("Glute bridge (single-leg once it's easy)", "Butt Lift (Bridge)", 3, "12-15", 45, "glutes"),
        gx("Standing calf raise (holding dumbbells)", "Standing Dumbbell Calf Raise", 3, "15", 45, "calves"),
        gx("Leg extension (cable station)", "Leg Extensions", 3, "12-15", 60, "quads"),
        gx("Leg curl (cable station)", "Seated Leg Curl", 3, "12-15", 60, "hamstrings"),
        gx("Cable crunch (kneeling, rope on the cable station)", "Cable Crunch", 3, "12-15", 45, "abs_upper"),
        gx("Knee raise (on the dip / knee-raise tower)", "Knee/Hip Raise On Parallel Bars", 3, "10-12", 45, "abs_lower"),
        FINISH_15,
    ]},
    {"weekday": "Fri", "type": "strength", "title": "Shoulders", "exercises": [
        gx("Seated dumbbell press (bench upright)", "Seated Dumbbell Press", 3, "10-12", 75, "delt_press"),
        gx("Arnold press (seated)", "Arnold Dumbbell Press", 3, "10", 75, "delt_press2"),
        gx("Dumbbell front raise", "Front Dumbbell Raise", 3, "12", 60, "delt_front"),
        gx("Dumbbell lateral raise", "Side Lateral Raise", 3, "12-15", 60, "delt_side"),
        ex("Leaning lateral raise (hold the rack, one arm)", 3, "12 each arm", 60, "delt_side2"),
        gx("Bent-over reverse fly (forehead on the incline bench)", "Bent Over Dumbbell Rear Delt Raise With Head On Bench", 3, "12-15", 60, "delt_rear"),
        gx("Face pull (cable with rope)", "Face Pull", 3, "12-15", 60, "delt_rear2"),
        ex("Dumbbell Y-raise (chest on the incline bench)", 3, "10-12", 45, "traps"),
        gx("Side plank", "Side Bridge", 3, "hold 20-30 seconds each side", 45, "abs_side"),
        gx("Dead bug", "Dead Bug", 3, "8 each side (left + right = 1)", 45, "abs_deep"),
        FINISH_15,
    ]},
    {"weekday": "Sat", "type": "cardio", "title": "Cardio machines (longer)", "zone": "Zone 2", "minutes": 70, "exercises": []},
    {"weekday": "Sun", "type": "rest", "title": "Rest day", "exercises": []},
]

# Photos: exact library photo for gx(...) moves; ex(...) moves have none, so they're marked "no exact picture"
# (the "~" name is only a nearby library entry for the muscle map; its photo is never shown).
NO_EXACT_PHOTO = {
    "Dumbbell squeeze press (dumbbells pressed together)": "Dumbbell Bench Press", "Dumbbell floor fly": "Dumbbell Flyes",
    "Prone reverse snow angel (lying face down)": "Lying Rear Delt Raise", "Dumbbell deadlift": "Stiff-Legged Dumbbell Deadlift",
    "Bulgarian split squat (back foot on the bench)": "Split Squat with Dumbbells",
    "Leaning lateral raise (hold the rack, one arm)": "One-Arm Side Laterals", "Dumbbell Y-raise (chest on the incline bench)": "Lying Rear Delt Raise",
}


def _register_photos():
    from app.services.workout_planner import PHOTO
    for d in DAYS:
        for x in d["exercises"]:
            if x.get("photo"):
                PHOTO.setdefault(x["exercise"], x["photo"])
    for n, near in NO_EXACT_PHOTO.items():
        PHOTO[n] = "~" + near


_register_photos()


PROGRESSION = [
    {"week": w, "note": n} for w, n in [
        (1, "Use light weights and learn each move. Stop each set when you could still do 3 more. Weigh yourself 3 mornings this week. Goal: about 104.5 kg."),
        (2, "Same weights as last week. Try to reach the higher number of times in each set. Goal: about 104 kg."),
        (3, "If every set felt easy, use slightly heavier dumbbells or a stronger band. Goal: about 103 kg."),
        (4, "Keep going a little heavier or a few more times. Goal: about 102 kg."),
        (5, "Easy week: do only 2 sets of each exercise, same weights. Keep walking."),
        (6, "Back to normal sets. Try to beat what you did in week 4. Goal: about 101 kg."),
        (7, "A little heavier again. Make the walk or bike ride after your exercises 30 minutes. Goal: about 100 kg."),
        (8, "Goal: about 98.5 kg. If you lost less than half a kilo a week for 2 weeks, eat a little less (150 calories, e.g. one slice of bread) or walk 2,000 more steps a day."),
        (9, "If you feel strong, add a 4th set to squats, rows and presses. Goal: about 98 kg."),
        (10, "Easy week: 2 sets of each exercise. Goal: about 97.5 kg."),
        (11, "Back to normal sets with your heaviest weights so far. Goal: about 96.5 kg."),
        (12, "Keep eating 180 g of protein a day and sleep 7 to 8 hours. Goal: about 95.5 kg."),
        (13, "Goal week: 95 kg! After this, eat 200 to 300 calories more per day to stay at your new weight."),
    ]
]


def is_owner(db: Session) -> bool:
    """The person this 13-week building-gym plan was made for (their data holds its install marker)."""
    return db.scalar(select(StoredSecret.key).where(StoredSecret.key.like("preset:fatloss-95-%")).limit(1)) is not None


def make_active(db: Session) -> WorkoutPlan:
    """Make the building-gym plan the active one with its current days (keeps its start date and week count)."""
    from sqlalchemy.orm.attributes import flag_modified
    plans = db.scalars(select(WorkoutPlan).where(WorkoutPlan.name.in_([PLAN_NAME, PLAN_NAME_GYM]))
                       .order_by(WorkoutPlan.created_at)).all()
    plan = plans[0] if plans else WorkoutPlan(name=PLAN_NAME_GYM, goal="fat_loss", weeks=13)
    db.execute(update(WorkoutPlan).values(active=False))
    days = [dict(d) for d in DAYS]
    days[0]["preset_version"] = PRESET_VERSION
    plan.name, plan.goal, plan.weeks, plan.days, plan.progression, plan.active = PLAN_NAME_GYM, "fat_loss", 13, days, PROGRESSION, True
    flag_modified(plan, "days")
    db.add(plan)
    prof = db.scalar(select(Profile))
    if prof:
        from app.routers.plans import BUILDING_GYM
        prof.equipment, prof.equipment_list = "gym", list(BUILDING_GYM)
    db.commit()
    return plan


def ensure_active(db: Session) -> None:
    """One-time (Nov 29): the owner's plan had been replaced by a generated one when About was saved; bring it back."""
    key = "preset:fatloss-95-active-v5"
    if is_owner(db) and not db.get(StoredSecret, key):
        make_active(db)
        db.add(StoredSecret(key=key, value=date.today().isoformat()))
        db.commit()


def install(db: Session, today: date | None = None) -> bool:
    if db.get(StoredSecret, MARKER):
        return False
    today = today or date.today()
    db.execute(update(WorkoutPlan).values(active=False))
    old = db.scalar(select(WorkoutPlan).where(WorkoutPlan.name.in_([PLAN_NAME, PLAN_NAME_GYM])))  # update in place
    plan = old or WorkoutPlan(name=PLAN_NAME_GYM, goal="fat_loss", weeks=13)
    plan.name = PLAN_NAME_GYM
    plan.days, plan.progression, plan.active = DAYS, PROGRESSION, True
    db.add(plan)
    first_time = not db.get(StoredSecret, "preset:fatloss-95-v1")
    if db.get(StoredSecret, "preset:fatloss-95-v2"):  # goals/profile already set; only refresh the plan
        prof = db.scalar(select(Profile))
        if prof:
            prof.equipment = "gym"
            db.add(prof)
        db.add(StoredSecret(key=MARKER, value=today.isoformat()))
        db.commit()
        return True

    p = db.scalar(select(Profile)) or Profile()
    p.birth_year, p.height_cm, p.weight_kg = 1984, p.height_cm or 180, 105.5
    p.goal, p.equipment, p.training_days, p.setup_done = "lose", "gym", 4, True
    p.experience = "beginner"
    db.add(p)

    g = db.scalar(select(Goals)) or Goals()
    g.calorie_target, g.protein_target_g, g.carbs_target_g, g.fat_target_g = 2100, 180, 200, 65
    g.fiber_target_g, g.steps_target, g.workouts_per_week, g.target_weight_kg = 35, 10000, 4, 95
    g.active_minutes_per_week, g.saved, g.follow_garmin = 300, True, False
    db.add(g)

    if first_time:
        _first_install(db, today)
    db.add(StoredSecret(key=MARKER, value=today.isoformat()))
    db.commit()
    return True


def _first_install(db: Session, today: date):
    w = db.scalar(select(WeightEntry).where(WeightEntry.day == today, WeightEntry.source == "manual"))
    db.add(w or WeightEntry(day=today, weight_kg=105.5, source="manual"))
    if w:
        w.weight_kg = 105.5

    # The old Garmin-based plan's workouts are cleared from the watch calendar on the next sync.
    from app.services import garmin_workouts as gw
    state = gw.load_state(db)
    if state.get("push"):
        state["clear_on_sync"] = True
        gw.save_state(db, state)
