from sqlalchemy import select

from app.db import SessionLocal
from app.models import Goals, Profile, WorkoutPlan
from app.services import exlib, preset_plan


def test_install_once(client):
    db_session = SessionLocal()
    assert preset_plan.install(db_session)
    assert not preset_plan.install(db_session)
    plan = db_session.scalar(select(WorkoutPlan).where(WorkoutPlan.active))
    assert plan.weeks == 13 and [d["weekday"] for d in plan.days][0] == "Mon"
    g = db_session.scalar(select(Goals))
    # a muscle-group split: two groups a day, each exercise 3 sets
    assert [d["title"] for d in plan.days if d["type"] == "strength"] == ["Chest & triceps", "Back & biceps", "Legs & glutes", "Shoulders"]
    for d in plan.days:
        if d["type"] == "strength":
            pats = [e["pattern"] for e in d["exercises"]]
            assert sum(p.startswith("abs_") for p in pats) == 2 and pats[-1] == "cardio"
    from app.services.cardio import workout_kcal
    assert workout_kcal(plan.days[0], 105.5) > 250
    assert (g.calorie_target, g.protein_target_g, g.target_weight_kg) == (2100, 180, 95)
    assert db_session.scalar(select(Profile)).birth_year == 1984


def test_every_exercise_has_a_photo():
    if not exlib.available():
        return
    for d in preset_plan.DAYS:
        for x in d["exercises"]:
            if x.get("pattern") == "cardio":
                continue
            m = exlib.match(x["exercise"])
            if x["exercise"] in preset_plan.NO_EXACT_PHOTO or x["exercise"] == "Dumbbell Romanian deadlift" or "multi-gym" in x["exercise"]:
                assert m and m.get("similar"), x["exercise"]  # honestly marked: no exact picture
            else:
                assert m and m["images"] and not m.get("similar"), x["exercise"]  # the exact exercise


def test_checkins(client):
    r = client.post("/api/plans/checkins/all", json={"day": "2026-11-18", "done": True})
    assert r.json() == {"2026-11-18": True}
    client.post("/api/plans/checkins/all", json={"day": "2026-11-19", "done": False})
    client.post("/api/plans/checkins/all", json={"day": "2026-11-18", "done": None})
    assert client.get("/api/plans/checkins/all").json() == {"2026-11-19": False}


def test_water(client):
    r = client.post("/api/water", json={"day": "2026-11-18", "change": 1}).json()
    assert r["glasses"] == 1 and 8 <= r["goal"] <= 12
    client.post("/api/water", json={"day": "2026-11-18", "change": -5})
    assert client.get("/api/water?day=2026-11-18").json()["glasses"] == 0


def test_steps_typed(client):
    client.post("/api/steps", json={"day": "2026-11-18", "steps": 8500})
    assert client.get("/api/steps?day=2026-11-18").json()["typed"] == 8500
    d = client.get("/api/dashboard?day=2026-11-18").json()
    assert d["goals"]["steps"]["value"] == 8500


def test_day_log(client):
    client.post("/api/day-log", json={"day": "2026-11-18", "sleep_h": 7})
    client.post("/api/day-log", json={"day": "2026-11-18", "burned": 3100})
    d = client.get("/api/dashboard?day=2026-11-18").json()
    assert d["burned"] == 3100 and d["goals"]["sleep_h"]["value"] == 7
    client.post("/api/plans/checkins/all", json={"day": "2026-11-18", "done": True})
    d = client.get("/api/dashboard?day=2026-11-18").json()
    assert d["today_done"] and d["goals"]["workouts_week"]["value"] >= 1


def test_remove_garmin_data(client):
    from datetime import date, datetime

    from app.models import Activity, DailyStats, StoredSecret, WeightEntry
    from app.services.remove_garmin import remove_garmin_data
    db = SessionLocal()
    db.query(StoredSecret).filter(StoredSecret.key == "garmin-removed-v1").delete()
    db.add_all([DailyStats(day=date(2026, 11, 1), steps=5000), StoredSecret(key="garmin_tokens", value="x"),
                WeightEntry(day=date(2026, 11, 1), weight_kg=106, source="garmin"),
                WeightEntry(day=date(2026, 11, 2), weight_kg=105.5, source="manual"),
                Activity(name="run", activity_type="running", start_time=datetime(2026, 11, 1, 8), duration_s=600, source="garmin")])
    db.commit()
    assert remove_garmin_data(db)
    assert db.query(DailyStats).count() == 0 and db.get(StoredSecret, "garmin_tokens") is None
    assert [w.source for w in db.query(WeightEntry)] == ["manual"] and db.query(Activity).count() == 0
    db.close()


def test_latest_typed_value_wins(client):
    for steps in (1200, 8000, 7000):
        client.post("/api/steps", json={"day": "2026-11-18", "steps": steps})
    assert client.get("/api/dashboard?day=2026-11-18").json()["goals"]["steps"]["value"] == 7000
    for h in (8, 6.5):
        client.post("/api/day-log", json={"day": "2026-11-18", "sleep_h": h})
    assert client.get("/api/dashboard?day=2026-11-18").json()["goals"]["sleep_h"]["value"] == 6.5


def test_weekly_review_lowers_calories_when_stuck(client):
    from datetime import date, timedelta

    from app.services import weekly
    db = SessionLocal()
    from app.models import Goals
    g = db.query(Goals).first() or Goals()
    g.calorie_target = 2100
    db.add(g); db.commit()
    today = date(2026, 11, 30)  # Monday
    last = weekly.week_start(today) - timedelta(days=7)
    for i in range(7):
        d = last + timedelta(days=i)
        client.post("/api/weights", json={"day": (d - timedelta(days=7)).isoformat(), "weight_kg": 105})
        client.post("/api/weights", json={"day": d.isoformat(), "weight_kg": 105})
        client.post("/api/foods", json={"day": d.isoformat(), "name": "x", "calories": 2100})
    r = weekly.run_weekly(db, today)
    assert r["weight_change"] == 0 and r["new_calorie_target"] == 2000
    db.expire_all()
    assert db.query(Goals).first().calorie_target == 2000
    assert weekly.run_weekly(db, today)["week_start"] == r["week_start"]  # only once per week
    plan = weekly.meal_plan(db, today)
    assert len(plan) == 7 and all(abs(d["calories"] - 2000) < 400 for d in plan)
    db.close()


def test_cardio_choice(client):
    assert client.post("/api/plans/cardio/all", json={"day": "default", "activity": "bike"}).json() == {"default": "bike"}
    client.post("/api/plans/cardio/all", json={"day": "2026-11-20", "activity": "elliptical"})
    assert client.post("/api/plans/cardio/all", json={"day": "2026-11-20", "activity": "skiing"}).status_code == 422
    assert client.get("/api/plans/cardio/all").json() == {"default": "bike", "2026-11-20": "elliptical"}


def test_several_cardio_activities(client):
    body = {"day": "2026-11-21", "activity": [{"activity": "bike", "minutes": 30}, {"activity": "elliptical", "minutes": 25}]}
    r = client.post("/api/plans/cardio/all", json=body).json()
    assert r["2026-11-21"] == body["activity"]
    assert client.post("/api/plans/cardio/all", json={"day": "2026-11-21", "activity": [{"activity": "ski", "minutes": 5}]}).status_code == 422



def test_cardio_log_adds_to_burned(client):
    base = client.get("/api/dashboard?day=2026-11-18").json()["burned"]
    r = client.post("/api/cardio-log", json={"day": "2026-11-18", "activity": "bike", "minutes": 30}).json()
    r = client.post("/api/cardio-log", json={"day": "2026-11-18", "activity": "walk", "minutes": 20}).json()
    assert len(r["items"]) == 2 and r["total_minutes"] == 50 and r["total_calories"] > 0
    assert client.get("/api/dashboard?day=2026-11-18").json()["burned"] == base + r["total_calories"]
    r = client.delete(f"/api/cardio-log/{r['items'][0]['id']}").json()
    assert len(r["items"]) == 1
    client.post("/api/day-log", json={"day": "2026-11-18", "burned": 3000})  # a watch total wins
    assert client.get("/api/dashboard?day=2026-11-18").json()["burned"] == 3000



def test_calendar_marks_itself_from_logs(client):
    from datetime import date, timedelta

    from app.services.insights import workout_status
    client.post("/api/plans/checkins/all", json={"day": "2026-11-18", "done": None})
    today = date.today().isoformat()
    client.post("/api/cardio-log", json={"day": today, "activity": "bike", "minutes": 20})
    assert client.get("/api/plans/checkins/all").json()[today] is True
    client.post("/api/plans/checkins/all", json={"day": today, "done": False})  # the user's answer wins
    assert client.get("/api/plans/checkins/all").json()[today] is False
    db = SessionLocal()
    assert workout_status(db, date.today() + timedelta(days=1)).get(today) is False
    db.close()
