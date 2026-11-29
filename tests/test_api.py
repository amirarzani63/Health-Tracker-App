from datetime import date

from app.services.garmin import GarminService, MemoryTokenStore
from app.routers import garmin as garmin_router
from app.main import app

TODAY = date.today().isoformat()


def test_profile_roundtrip(client):
    r = client.get("/api/profile")
    assert r.status_code == 200
    body = r.json() | {"name": "Amir", "goal": "lose", "diet_type": "vegetarian", "allergies": ["nuts"]}
    r = client.put("/api/profile", json=body)
    assert r.json()["goal"] == "lose"
    assert client.get("/api/profile").json()["allergies"] == ["nuts"]


def test_food_logging_and_summary(client):
    client.post("/api/foods", json={"day": TODAY, "meal": "breakfast", "name": "Oats", "calories": 300, "protein_g": 10, "carbs_g": 50, "fat_g": 5})
    r = client.get(f"/api/nutrition/summary?day={TODAY}").json()
    assert r["consumed"]["calories"] == 300
    s = client.get(f"/api/nutrition/suggestions?day={TODAY}").json()
    assert "breakfast" not in s["meals"] and "dinner" in s["meals"]
    foods = client.get(f"/api/foods?day={TODAY}").json()
    assert client.delete(f"/api/foods/{foods[0]['id']}").status_code == 200
    assert client.get(f"/api/foods?day={TODAY}").json() == []


def test_food_validation(client):
    r = client.post("/api/foods", json={"day": TODAY, "name": "", "calories": -5})
    assert r.status_code == 422


def test_activity_and_dashboard(client):
    client.post("/api/activities", json={"start_time": f"{TODAY}T07:00:00", "activity_type": "strength_training",
                                         "name": "Upper A", "duration_s": 3600,
                                         "sets": [{"exercise": "Bench", "reps": 8, "weight_kg": 80}]})
    acts = client.get("/api/activities").json()
    assert acts[0]["sets"][0]["exercise"] == "Bench"
    client.post("/api/plans/generate", json={"goal": "strength", "days_per_week": 3})
    d = client.get(f"/api/dashboard?day={TODAY}").json()
    assert d["week"]["count"] == 1 and d["week"]["duration_min"] == 60
    assert d["today_session"] is not None and len(d["trend"]) == 14


def test_plans_activate(client):
    a = client.post("/api/plans/generate", json={"goal": "general"}).json()
    b = client.post("/api/plans/generate", json={"goal": "fat_loss"}).json()
    assert client.get("/api/plans/active").json()["id"] == b["id"]
    client.post(f"/api/plans/{a['id']}/activate")
    assert client.get("/api/plans/active").json()["id"] == a["id"]
    assert len(client.get("/api/plans").json()) == 2


def test_weight_updates_profile(client):
    client.post("/api/weights", json={"day": TODAY, "weight_kg": 78.4})
    assert client.get("/api/profile").json()["weight_kg"] == 78.4


# ------------------------------------------------------------------ garmin
class FakeInner:
    def dumps(self):
        return '{"di_token": "tok"}'


class FakeGarmin:
    mfa = False

    def __init__(self, **kw):
        self.client = FakeInner()

    def login(self, tokenstore=None):
        return ("needs_mfa", {"s": 1}) if FakeGarmin.mfa else (None, None)

    def resume_login(self, state, code):
        if code != "123456":
            raise ValueError("bad code")
        return None, None

    def get_activities_by_date(self, start, end):
        return [{
            "activityId": 111, "activityName": "Morning Run", "startTimeLocal": f"{TODAY} 06:30:00",
            "activityType": {"typeKey": "running"}, "duration": 2700.0, "distance": 8000.0,
            "calories": 620.0, "averageHR": 148.0, "maxHR": 171.0, "elevationGain": 55.0,
            "aerobicTrainingEffect": 3.4, "anaerobicTrainingEffect": 1.2, "activityTrainingLoad": 120.0,
        }]

    full_name = "Test Runner"

    def get_user_profile(self):
        return {"userData": {"gender": "MALE", "weight": 86400.0, "height": 181.0, "birthDate": "1987-05-02"},
                "userSleep": {"sleepTime": 81000, "wakeTime": 23400}}  # 22:30 -> 06:30 = 8 h

    def get_latest_weight(self, d):
        return {"date": d, "weight": 85900.0}

    def get_weight_goal(self, start, end):
        return {"weightGoal": {"goalValue": 80000.0}}

    def get_user_summary(self, d):
        return {"dailyStepGoal": 11000, "intensityMinutesGoal": 180, "totalSteps": 12000, "totalKilocalories": 2900, "activeKilocalories": 900,
                "bmrKilocalories": 1800, "restingHeartRate": 48, "minHeartRate": 44, "maxHeartRate": 172, "averageStressLevel": 25,
                "bodyBatteryHighestValue": 85, "bodyBatteryLowestValue": 20,
                "moderateIntensityMinutes": 10, "vigorousIntensityMinutes": 30}

    def get_sleep_data(self, d):
        return {"dailySleepDTO": {"sleepTimeSeconds": 27000, "sleepScores": {"overall": {"value": 82}}}}

    def get_body_composition(self, s, e):
        return {"dateWeightList": [{"calendarDate": TODAY, "weight": 79200.0, "bodyFat": 15.5}]}


def _use_fake(tmp_path):
    svc = GarminService(factory=FakeGarmin, store=MemoryTokenStore(), legacy_token_dir=tmp_path / "tokens")
    app.dependency_overrides[garmin_router.service] = lambda: svc
    return svc


def test_garmin_login_sync_and_idempotency(client, tmp_path):
    FakeGarmin.mfa = False
    svc = _use_fake(tmp_path)
    try:
        assert client.get("/api/garmin/status").json()["connected"] is False
        assert client.post("/api/garmin/login", json={"email": "a@b.c", "password": "x"}).json() == {"status": "ok"}
        assert svc.store.get() == '{"di_token": "tok"}'
        svc._client = None  # simulate a restart: must reconnect from the saved tokens
        assert client.get("/api/garmin/status").json()["connected"] is True

        r = client.post("/api/garmin/sync", json={"days": 2}).json()
        assert r["activities_added"] == 1 and r["days_synced"] == 2 and r["weights"] == 1 and not r["errors"]
        r = client.post("/api/garmin/sync", json={"days": 2}).json()
        assert r["activities_added"] == 0 and r["activities_updated"] == 1

        act = client.get("/api/activities").json()[0]
        assert act["source"] == "garmin" and act["activity_type"] == "running" and act["aerobic_te"] == 3.4

        stats = client.get("/api/daily-stats?days=1").json()[0]
        assert stats["steps"] == 12000 and stats["sleep_score"] == 82 and stats["intensity_minutes"] == 70

        t = client.get(f"/api/nutrition/summary?day={TODAY}").json()["targets"]
        assert t["source"] == "garmin" and t["tdee"] == round((1800 + 900) * 1.1)

        tips = client.get(f"/api/nutrition/suggestions?day={TODAY}").json()["tips"]
        assert any("protein" in tip for tip in tips)

        client.post("/api/garmin/logout")
        assert client.get("/api/garmin/status").json()["connected"] is False
    finally:
        app.dependency_overrides.clear()


def test_garmin_mfa_flow(client, tmp_path):
    FakeGarmin.mfa = True
    _use_fake(tmp_path)
    try:
        assert client.post("/api/garmin/login", json={"email": "a@b.c", "password": "x"}).json()["status"] == "needs_mfa"
        assert client.get("/api/garmin/status").json()["mfa_pending"] is True
        assert client.post("/api/garmin/mfa", json={"code": "000000"}).status_code == 401
        assert client.post("/api/garmin/mfa", json={"code": "123456"}).json() == {"status": "ok"}
        assert client.get("/api/garmin/status").json()["connected"] is True
    finally:
        FakeGarmin.mfa = False
        app.dependency_overrides.clear()


def test_sync_without_login_is_400(client, tmp_path):
    _use_fake(tmp_path)
    try:
        assert client.post("/api/garmin/sync", json={"days": 1}).status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_move_plan_session(client):
    plan = client.post("/api/plans/generate", json={"goal": "strength", "days_per_week": 3, "include_cardio": False}).json()
    days = {d["weekday"]: d["title"] for d in plan["days"]}
    assert days == {"Mon": "Full Body A", "Wed": "Full Body B", "Fri": "Full Body C"}
    # move to an empty day
    p = client.post(f"/api/plans/{plan['id']}/move", json={"from_day": "Mon", "to_day": "Sun"}).json()
    assert {d["weekday"]: d["title"] for d in p["days"]} == {"Wed": "Full Body B", "Fri": "Full Body C", "Sun": "Full Body A"}
    # move onto a busy day swaps them
    p = client.post(f"/api/plans/{plan['id']}/move", json={"from_day": "Sun", "to_day": "Wed"}).json()
    assert {d["weekday"]: d["title"] for d in p["days"]} == {"Wed": "Full Body A", "Fri": "Full Body C", "Sun": "Full Body B"}
    assert client.post(f"/api/plans/{plan['id']}/move", json={"from_day": "Xyz", "to_day": "Mon"}).status_code == 400


def test_exercise_picker(client):
    r = client.get("/api/exercises").json()
    assert "Chest" in r["body_parts"] and "Goblet Squat" in r["groups"]["Legs"]
    assert "Dumbbell Floor Press" in r["groups"]["Chest"] and r["plan_sessions"] == []
    client.post("/api/plans/generate", json={"goal": "strength", "days_per_week": 3, "equipment": "home", "include_cardio": False})
    r = client.get("/api/exercises").json()
    assert r["plan_sessions"] == ["Full Body A", "Full Body B", "Full Body C"]
    assert "Goblet Squat" in r["plan_exercises"]["Legs"]


SARA = {"name": "Sara", "sex": "female", "birth_year": 1990, "height_cm": 165, "weight_kg": 70,
        "activity_level": "light", "weight_goal": "lose", "target_weight_kg": 64, "goal_weeks": 12,
        "muscle_goal": "tone", "focus_areas": ["core", "shoulders"], "training_days": 3, "session_minutes": 45,
        "experience": "beginner", "equipment": "home", "equipment_list": ["dumbbells", "bench"], "split_style": "auto", "injuries": ["knees"], "diet_type": "vegetarian"}


def test_people_have_separate_data(client):
    r = client.get("/api/users").json()
    assert [u["id"] for u in r["users"]] == [1]
    client.post("/api/weights", json={"day": "2026-11-19", "weight_kg": 105.5})
    new = client.post("/api/users", json=SARA).json()
    assert new["id"] == 2
    # the new person is now selected and sees only their own data and targets
    p = client.get("/api/profile").json()
    assert (p["name"], p["sex"], p["weight_kg"], p["diet_type"], p["equipment"]) == ("Sara", "female", 70, "vegetarian", "home")
    assert [w["weight_kg"] for w in client.get("/api/weights").json()] == [70]
    assert client.get("/api/goals").json()["target_weight_kg"] == 64
    client.post("/api/users/select", json={"id": 1})
    assert [w["weight_kg"] for w in client.get("/api/weights").json()] == [105.5]
    assert client.get("/api/profile").json()["name"] != "Sara"
    assert len(client.get("/api/users").json()["users"]) == 2
    assert client.post("/api/users/select", json={"id": 99}).status_code == 404



def test_new_person_targets_are_worked_out_exactly(client):
    from datetime import date
    r = client.post("/api/users", json=SARA).json()
    age = date.today().year - 1990
    bmr = 10 * 70 + 6.25 * 165 - 5 * age - 161
    workouts = 5.0 * 3.5 * 70 / 200 * 45 * 3 / 7  # 3 × 45 min a week
    want = bmr * 1.3 + workouts - 6 * 7700 / (12 * 7)  # light everyday life; lose 6 kg in 12 weeks
    t = client.get(f"/api/dashboard?day={date.today()}").json()["targets"]
    assert abs(t["calories"] - want) < 1
    assert any("× 1.3 " in line for line in r["summary"])
    active = client.get("/api/plans/active").json()
    strength = [d for d in active["days"] if d["type"] == "strength"]
    names = [e["exercise"].lower() for d in strength for e in d["exercises"]]
    assert any("plank" in n or "dead bug" in n for n in names) and any("lateral" in n or "rear-delt" in n for n in names)
    assert not any("lunge" in n or "split squat" in n for n in names)  # knees
    # missing answers are refused, nothing is guessed
    bad = {k: v for k, v in SARA.items() if k != "activity_level"}
    assert client.post("/api/users", json=bad).status_code == 422
    assert client.post("/api/users", json={**SARA, "goal_weeks": None}).status_code == 422


def test_each_person_has_their_own_colour_scheme(client):
    client.post("/api/users", json=SARA)                       # a woman: pink
    client.post("/api/users", json={**SARA, "name": "Ali", "sex": "male"})  # orange is taken by profile 1
    users = client.get("/api/users").json()["users"]
    schemes = [u["scheme"] for u in users]
    assert schemes[:2] == ["orange", "pink"] and len(set(schemes)) == 3
    assert client.put("/api/users/me/scheme", json={"scheme": "pink"}).status_code == 409  # Sara's
    assert client.put("/api/users/me/scheme", json={"scheme": "gold"}).json()["scheme"] == "gold"


def test_people_picker_can_switch():
    """Tapping a name in "Who's tracking?" must switch person (this handler was once lost in a refactor)."""
    from app.paths import STATIC
    js = (STATIC / "app.js").read_text()
    assert '$("#whoList").addEventListener("click"' in js and '"/api/users/select"' in js


def test_person_can_be_chosen_by_header(client):
    client.post("/api/users", json=SARA)
    client.cookies.clear()
    assert client.get("/api/profile", headers={"X-HT-User": "2"}).json()["name"] == "Sara"
    assert client.get("/api/profile", headers={"X-HT-User": "1"}).json()["name"] != "Sara"
    assert client.get("/api/profile", headers={"X-HT-User": "99"}).json()["name"] != "Sara"  # unknown -> profile 1


def test_sports_can_be_logged_on_any_day_and_count_as_burn(client):
    client.put("/api/profile", json={**client.get("/api/profile").json(), "weight_kg": 80})
    for act, met in (("yoga_vinyasa", 3.3), ("tennis_singles", 8.0), ("ski_downhill", 5.3), ("swim_freestyle", 5.8), ("padel", 6.0)):
        r = client.post("/api/cardio-log", json={"day": "2026-11-10", "activity": act, "minutes": 60}).json()
        assert r["items"][-1]["calories"] == round((met - 1) * 3.5 * 80 / 200 * 60)
    r = client.get("/api/cardio-log?day=2026-11-10").json()
    assert r["total_minutes"] == 300
    assert client.post("/api/cardio-log", json={"day": "2026-11-10", "activity": "made_up", "minutes": 10}).status_code == 422


def test_beginner_at_full_gym_starts_with_machines_and_dumbbells(client):
    from app.routers.users import refresh_beginner_plans
    client.post("/api/users", json={**SARA, "equipment_list": ["dumbbells", "barbell", "bench", "cable", "machines", "pullup"], "injuries": ["none"]})
    names = [e["exercise"] for d in client.get("/api/plans/active").json()["days"] for e in d["exercises"]]
    assert names and not any("barbell" in n.lower() or n in ("Front squat", "Conventional deadlift") for n in names)
    refresh_beginner_plans()
    assert refresh_beginner_plans() == 0  # runs only once per person


def test_foods_people_add_are_shared_by_everyone(client):
    client.post("/api/users", json=SARA)  # now Sara
    client.post("/api/my-foods", json={"name": "Sara's zrazy bake", "calories": 300, "protein_g": 20, "fat_g": 10, "carbs_g": 30})
    client.post("/api/users/select", json={"id": 1})
    found = client.get("/api/food-library?q=zrazy").json()
    assert found and found[0]["calories"] == 300


def test_weekly_shopping_list_matches_the_menu(client):
    r = client.get("/api/weekly").json()
    assert r["shopping_list"] and r["meal_plan"]
    items = {i["item"] for s in r["shopping_list"] for i in s["items"]}
    assert not any("tofu" in i.lower() or "tempeh" in i.lower() for i in items)
    from app.services import nutrition
    names = {m["name"] for d in r["meal_plan"] for m in d["meals"]}
    needed = {ing[0] for m in nutrition.MEAL_IDEAS if m["name"] in names for ing in m["ingredients"]}
    assert needed == items


def test_app_script_has_no_syntax_errors():
    """A broken app.js stops the whole app on the phone, so check it parses."""
    import shutil
    import subprocess

    import pytest
    from app.paths import STATIC
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    r = subprocess.run([node, "-e", "new Function(require('fs').readFileSync(process.argv[1], 'utf8'))", str(STATIC / "app.js")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_finished_strength_workout_counts_as_exercise_burn(client):
    from datetime import date, timedelta
    client.post("/api/users", json={**SARA, "injuries": ["none"]})
    plan = client.get("/api/plans/active").json()
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    strength = {d["weekday"]: d for d in plan["days"] if d["type"] == "strength"}
    day = next(date.today() - timedelta(days=i) for i in range(7) if names[(date.today() - timedelta(days=i)).weekday()] in strength)
    before = client.get(f"/api/dashboard?day={day}").json()
    client.post("/api/plans/checkins/all", json={"day": day.isoformat(), "done": True})
    after = client.get(f"/api/dashboard?day={day}").json()
    sd = strength[names[day.weekday()]]
    mins = sd["minutes"]
    cardio_min = sum(int(e["reps"].split()[0]) for e in sd["exercises"] if e.get("pattern") == "cardio")
    # lifting at 3.5 METs, the cardio part at 4.3, only what's above resting (MET - 1); 70 kg
    expected = round(2.5 * 3.5 * 70 / 200 * (mins - cardio_min) + 3.3 * 3.5 * 70 / 200 * cardio_min)
    assert sd["est_kcal"] == expected  # the plan shows the same number the dashboard adds
    assert after["cardio_kcal"] - before["cardio_kcal"] == expected > 0
    assert after["burned"] - before["burned"] == expected


def test_steps_and_every_exercise_add_up_in_the_burn(client):
    from datetime import date
    day = date.today().isoformat()
    client.put("/api/profile", json={**client.get("/api/profile").json(), "weight_kg": 80, "height_cm": 180, "sex": "male"})
    d0 = client.get(f"/api/dashboard?day={day}").json()["burn_parts"]
    assert d0["movement"] > 0 and d0["steps"] == 0  # no steps logged: an estimate
    client.post("/api/steps", json={"day": day, "steps": 10000})
    client.post("/api/cardio-log", json={"day": day, "activity": "treadmill_walk", "minutes": 30})
    d = client.get(f"/api/dashboard?day={day}").json()
    bp = d["burn_parts"]
    assert bp["steps_counted"] == 10000 - 30 * 110             # treadmill steps not counted twice
    assert abs(bp["steps"] - 0.5 * 80 * (10000 - 3300) * 1.80 * 0.415 / 1000) < 1
    assert bp["cardio"] == round(4.0 * 3.5 * 80 / 200 * 30)  # on top of resting: MET − 1
    assert d["burned"] == bp["total"] == bp["resting"] + bp["digestion"] + bp["steps"] + bp["workouts"] + bp["cardio"] + bp["other"]
    assert bp["exercise"] == bp["steps"] + bp["workouts"] + bp["cardio"] + bp["other"]


def test_past_days_count_steps_and_activity_everywhere(client):
    """Yesterday's (or any past day's) steps and workouts show in the dashboard, the trends and the weekly review."""
    from datetime import date, timedelta
    client.put("/api/profile", json={**client.get("/api/profile").json(), "weight_kg": 90, "height_cm": 175, "sex": "male"})
    for back in (1, 3, 6):
        day = (date.today() - timedelta(days=back)).isoformat()
        client.post("/api/steps", json={"day": day, "steps": 10000})
        client.post("/api/cardio-log", json={"day": day, "activity": "tennis_singles", "minutes": 45})
        d = client.get(f"/api/dashboard?day={day}").json()
        bp = d["burn_parts"]
        assert bp["steps_counted"] == 10000 and bp["steps"] > 300 and bp["cardio"] > 400
        assert bp["exercise"] == bp["steps"] + bp["workouts"] + bp["cardio"] + bp["other"] > 700
        assert d["burned"] == bp["total"]
    trend = {r["day"]: r for r in client.get("/api/nutrition/trends?days=14").json()}
    for back in (1, 3, 6):
        r = trend[(date.today() - timedelta(days=back)).isoformat()]
        assert r["burn_parts"]["exercise"] > 700 and r["burned"] == r["burn_parts"]["total"]


def test_favourite_colour_themes_each_person(client):
    # a new person says their favourite colour when answering the questions
    client.post("/api/users", json={**SARA, "favorite_color": "Lavender"})
    me = next(u for u in client.get("/api/users").json()["users"] if u["current"])
    assert (me["scheme"], me["color"], me["favorite_color"]) == ("custom", "#b59cff", "Lavender")
    # the first person can choose theirs too, from the same questionnaire
    client.post("/api/users/select", json={"id": 1})
    body = {**SARA, "name": "Amir", "sex": "male", "favorite_color": "dark red", "rebuild_plan": False}
    assert client.put("/api/users/me", json=body).status_code == 200
    users = {u["id"]: u for u in client.get("/api/users").json()["users"]}
    assert users[1]["scheme"] == "custom" and users[1]["color"] == "#bf2c2c"
    assert users[2]["color"] == "#b59cff"                     # Sara keeps hers
    # two people may share a favourite colour; unknown words are explained, not guessed
    assert client.put("/api/users/me/favorite-color", json={"color": "lavender"}).json()["color"] == "#b59cff"
    assert client.put("/api/users/me", json={**body, "favorite_color": "blorple"}).status_code == 422
    assert client.get("/api/users/color", params={"name": "#3fa"}).json()["color"] == "#33ffaa"
    # picking a ready-made scheme in Settings replaces it
    client.put("/api/users/me/scheme", json={"scheme": "gold"})
    assert next(u for u in client.get("/api/users").json()["users"] if u["current"])["favorite_color"] == ""


def test_colour_words():
    from app.services.colors import resolve
    assert resolve("Teal") == "#14b8a6" and resolve("light-blue") == "#6fcfff" and resolve("ocean blue") == "#3d7bff"
    assert resolve("My favourite colour is purple") == "#9b5cff" and resolve("قرمز") == "#ff3b3b"


def test_weekly_menu_has_recipes(client):
    plan = client.get("/api/weekly").json()["meal_plan"]
    m = plan[0]["meals"][0]
    assert m["ingredients"] and all(i["item"] and i["amount"] for i in m["ingredients"])


def test_meals_have_their_own_tab():
    from app.paths import STATIC
    html = (STATIC / "index.html").read_text()
    assert 'data-view="meals"' in html
    meals = html[html.index('id="view-meals"'):html.index('id="view-exercise"')]
    assert 'id="mealPlanCard"' in meals and 'id="shoppingCard"' in meals
    food = html[html.index('id="view-diet"'):html.index('id="view-meals"')]
    assert "mealPlanCard" not in food and "shoppingCard" not in food


def test_outdoor_activities_can_be_logged(client):
    from app.services import cardio
    for k in ("walk_easy", "walk", "run", "hike", "cycle", "trail_run"):
        assert k in cardio.ACTIVITIES
    from app.paths import STATIC
    js = (STATIC / "app.js").read_text()
    assert 'group: "Outdoors"' in js and "walk_easy:" in js and "hike:" in js
    assert "walk: \"treadmill" not in js   # an outdoor walk stays an outdoor walk


def test_outdoor_walk_counts_in_burn(client):
    from datetime import date
    r = client.post("/api/cardio-log", json={"day": str(date.today()), "activity": "walk_easy", "minutes": 40})
    assert r.status_code == 200
    items = client.get(f"/api/cardio-log?day={date.today()}").json()["items"]
    assert items[0]["label"].startswith("Outdoor walk")


def test_steps_and_outdoor_walk_are_not_counted_twice():
    from datetime import date
    from types import SimpleNamespace as NS
    from app.services import cardio
    me = NS(sex="male", weight_kg=105, height_cm=180, birth_year=1984)
    walk = NS(activity="walk", minutes=60, calories=cardio.calories("walk", 60, 105))
    d = date(2026, 11, 23)
    steps_only = cardio.day_parts(me, d, 10000, [], 0, 0)
    both = cardio.day_parts(me, d, 10000, [walk], 0, 0)
    # the hour's walk was about 6,600 of the 10,000 steps: only the other 3,400 count as steps
    assert both["steps_counted"] == 10000 - 110 * 60
    assert both["steps"] == round(cardio.steps_kcal(me, 3400))
    # the walk adds only its burn above resting (resting is already in the day's total)
    assert both["cardio"] == round(walk.calories * 3.3 / 4.3)  # only the burn on top of resting
    # a walk logged with no steps: the walk counts once, the daily-movement allowance stays
    walk_only = cardio.day_parts(me, d, None, [walk], 0, 0)
    assert walk_only["steps"] == 0 and walk_only["cardio"] == both["cardio"]
    # steps all inside the walk: no extra steps burn at all
    assert cardio.day_parts(me, d, 5000, [walk], 0, 0)["steps"] == 0


def test_counted_food_logs_the_total():
    """Countable foods (e.g. strawberries) are logged by count, and the app shows the total."""
    from pathlib import Path
    js = (Path(__file__).parents[1] / "app/static/app.js").read_text(encoding="utf-8")
    assert "function pieceName(food)" in js and '"Count" : "Servings"' in js and "Total for" in js


def test_changing_the_portion_rescales_the_numbers():
    """In 'Find the foods', changing the portion (1 strawberry -> 2) scales calories and macros with it."""
    from pathlib import Path
    js = (Path(__file__).parents[1] / "app/static/app.js").read_text(encoding="utf-8")
    assert 'if (k === "portion") return;' in js and "function leadNum(t)" in js
    assert "for (const k of AI_NUMS) item[k] = (Number(item[k]) || 0) * f;" in js


def test_dashboard_uses_three_equal_watch_faces():
    from pathlib import Path
    root = Path(__file__).parents[1] / "app/static"
    js = (root / "app.js").read_text(encoding="utf-8")
    assert "function watchFace(" in js and js.count("${watchFace({") == 6 and "Gauge.dial({ id: \"eat\"" not in js
    assert "grid-template-columns: repeat(3, minmax(0, 1fr))" in (root / "styles.css").read_text(encoding="utf-8")


def test_watch_faces_warn_in_red_when_behind():
    from pathlib import Path
    root = Path(__file__).parents[1] / "app/static"
    js = (root / "app.js").read_text(encoding="utf-8")
    assert "const behind = (v, goal)" in js and "behind(c.protein_g, protGoal)" in js and "behind(burned, t.tdee)" in js
    assert ".wf.bad .wf-num { color: var(--bad)" in (root / "styles.css").read_text(encoding="utf-8")


def test_describing_word_does_not_replace_the_dish():
    """'pistachio cake' is cake (a bakery slice), not a handful of pistachios."""
    from app.services.food_ai import parse_item
    cake = parse_item("1 amadeus slice of pistachio cake")
    assert cake["calories"] >= 450 and "slice" in cake["portion"]
    assert parse_item("apple pie")["portion"].startswith("1 slice")
    assert parse_item("pistachios")["calories"] < 200


def test_every_food_adds_up():
    """Calories in the food list match protein*4 + carbs*4 + fat*9 (within 25%, alcohol and fibre aside)."""
    from app.services import food_db
    for f in food_db.builtin_foods():
        if f.calories > 40 and f.fat_g + f.carbs_g + f.protein_g > 0 and not set(f.tags) & {"alcohol"}:
            at = 4 * f.protein_g + 4 * f.carbs_g - 2 * f.fiber_g + 9 * f.fat_g  # fibre gives ~2 kcal/g, not 4
            assert abs(at - f.calories) / f.calories < 0.25 or any(w in f.names[0] for w in ("beer", "wine", "spirit", "cocktail", "prosecco")), f.names[0]


def test_search_box_finds_dish_with_extra_words():
    from app.services import food_db
    for q in ("amadeus pistachio cake", "slice of pistachio cake", "cake pistachio"):
        assert food_db.search(q)[0]["name"].startswith("Pistachio cake"), q


def test_start_weight_shows_kg_and_lb():
    from pathlib import Path
    js = (Path(__file__).parents[1] / "app/static/app.js").read_text(encoding="utf-8")
    assert "kg (${fmt(x.load.lb, 1)} lb)" in js and "lb (${fmt(x.load.kg, 1)} kg)" in js


def test_plan_follows_the_sets_you_do(client):
    """Logged 3 sets of an exercise the plan says 2 of: the plan now shows 3."""
    r = client.put("/api/profile", json=client.get("/api/profile").json() | {"experience": "beginner"})
    client.post("/api/plans/generate", json={"goal": "fat_loss", "days_per_week": 3})
    plan = client.get("/api/plans/active").json()
    ex = next(e for d in plan["days"] for e in d["exercises"] if e.get("pattern") != "cardio")
    planned = ex["sets"]
    assert planned >= 3  # beginners get 3 sets too
    did = planned + 1
    client.post("/api/activities", json={"start_time": f"{TODAY}T07:00:00", "activity_type": "strength_training", "name": "Gym",
                                         "duration_s": 1800, "sets": [{"exercise": ex["exercise"], "reps": 10, "weight_kg": 20}] * did})
    again = next(e for d in client.get("/api/plans/active").json()["days"] for e in d["exercises"] if e["exercise"] == ex["exercise"])
    assert again["sets"] == did and again["sets_note"]


def test_no_pull_up_negatives_in_the_plan(client):
    """Pull-up negatives are too hard to start with: plans use an easier lat exercise instead."""
    from app.services.workout_planner import generate_plan
    for eq, lst in [("gym", []), ("home", ["dumbbells", "bench", "pullup"]), ("home", ["pullup"]), ("bodyweight", [])]:
        for st in ("auto", "full_body", "upper_lower", "body_part"):
            p = generate_plan(goal="general", days_per_week=4, experience="intermediate", equipment=eq, equipment_list=lst, split_style=st)
            assert all(e["exercise"] != "Pull-up / negative" for d in p["days"] for e in d["exercises"]), (eq, lst, st)
    # a plan saved earlier with it shows an easier one that works the same muscles
    from sqlalchemy.orm import Session
    from app.db import engine
    from app.routers.plans import _easier_pulls
    client.get("/api/profile")
    fake = [{"type": "strength", "exercises": [{"exercise": "Pull-up / negative", "sets": 3, "reps": "5"}]}]
    with Session(engine) as db:
        swapped = _easier_pulls(fake, db)[0]["exercises"][0]
    assert swapped["exercise"] != "Pull-up / negative" and swapped["swapped_from"] == "Pull-up / negative"


def test_plan_only_uses_equipment_you_have(client):
    """Dumbbells, bench and a cable station only: barbell / EZ-bar moves become dumbbell ones (same muscles)."""
    from sqlalchemy.orm import Session
    from app.db import engine
    from app.routers.plans import _easier_pulls
    prof = client.get("/api/profile").json()
    client.put("/api/profile", json={**prof, "equipment": "gym", "equipment_list": ["dumbbells", "bench", "cable", "pullup", "cardio"]})
    day = [{"type": "strength", "exercises": [{"exercise": n, "sets": 3, "reps": "10"} for n in
                                              ("EZ-bar curl", "Barbell row", "Hip thrust", "Barbell bench press", "Leg press", "Dumbbell curl")]}]
    with Session(engine) as db:
        got = [e["exercise"] for e in _easier_pulls(day, db)[0]["exercises"]]
    assert got[0] != "EZ-bar curl" and "Dumbbell" in got[0] or "Hammer" in got[0]  # a dumbbell curl (Dumbbell curl is already in the day)
    assert got[1] in ("Chest-supported row", "One-arm dumbbell row")
    assert got[2] == "Dumbbell hip thrust" and got[3].startswith(("Dumbbell", "Incline dumbbell"))
    assert got[4] in ("Goblet squat", "Dumbbell split squat") and got[5] == "Dumbbell curl"
    assert len(set(got)) == len(got)


def test_new_plan_uses_only_your_equipment(client):
    prof = client.get("/api/profile").json()
    client.put("/api/profile", json={**prof, "equipment": "gym", "equipment_list": ["dumbbells", "bench", "cable", "pullup", "cardio"]})
    for goal in ("fat_loss", "strength", "hypertrophy", "general"):
        plan = client.post("/api/plans/generate", json={"goal": goal, "days_per_week": 4}).json()
        names = [e["exercise"].lower() for d in plan["days"] for e in d["exercises"]]
        assert not [n for n in names if "barbell" in n or "ez-bar" in n or "leg press" in n or "machine" in n], (goal, names)


def test_building_gym_has_no_barbell_and_no_towel_curl(client):
    """Dumbbells, benches, the multi-gym and the tower: no towel curl, barbell or EZ bar; every gym day uses the multi-gym."""
    from sqlalchemy.orm import Session
    from app.db import engine
    from app.routers.plans import _easier_pulls, BUILDING_GYM
    from app.services.preset_plan import DAYS
    from app.services.workout_planner import generate_plan
    assert "barbell" not in BUILDING_GYM and "pullup" in BUILDING_GYM
    prof = client.get("/api/profile").json()
    client.put("/api/profile", json={**prof, "equipment": "gym", "equipment_list": BUILDING_GYM})
    day = [{"type": "strength", "exercises": [{"exercise": n, "sets": 3, "reps": "10"} for n in ("Towel curl", "EZ-bar curl", "Barbell row")]}]
    with Session(engine) as db:
        got = [e["exercise"] for e in _easier_pulls(day, db)[0]["exercises"]]
    assert got[0] in ("Dumbbell curl", "Hammer curl", "Concentration curl") and got[1] in ("Dumbbell curl", "Hammer curl", "Concentration curl")
    assert got[2] in ("Chest-supported row", "One-arm dumbbell row") and len(set(got)) == 3
    for d in DAYS:
        if d["type"] == "strength":
            assert any(w in e["exercise"].lower() for e in d["exercises"] for w in ("cable", "multi-gym", "pulldown")), d["weekday"]
            assert all(e["sets"] >= 3 for e in d["exercises"] if e.get("pattern") != "cardio"), d["weekday"]
    for goal in ("fat_loss", "general", "hypertrophy"):
        for st in ("auto", "full_body", "upper_lower", "ppl", "body_part"):
            p = generate_plan(goal=goal, days_per_week=4, equipment="gym", equipment_list=BUILDING_GYM, split_style=st)
            names = [e["exercise"].lower() for d in p["days"] for e in d["exercises"]]
            assert not [n for n in names if any(w in n for w in ("towel", "barbell", "ez-bar"))], (goal, st)


def test_building_gym_hours_only_for_its_plan(client):
    """The building gym (open 6 am - 11 pm, cardio 30 min) applies only to the building-gym plan's owner."""
    from sqlalchemy.orm import Session
    from app.db import engine
    from app.services.preset_plan import install
    client.get("/api/profile")
    with Session(engine) as db:
        install(db)
    plan = client.get("/api/plans/active").json()
    g = plan["gym"]
    assert g["open"] == "06:00" and g["close"] == "23:00" and g["cardio_max_min"] == 30
    assert g["latest_start"] <= "22:00"
    rem = [r | {"enabled": r["key"] == "workout"} for r in client.get("/api/reminders").json()]
    late = [r | ({"time": "22:45"} if r["key"] == "workout" else {}) for r in rem]
    assert client.put("/api/reminders", json=late).status_code == 422
    early = [r | ({"time": "05:30"} if r["key"] == "workout" else {}) for r in rem]
    assert client.put("/api/reminders", json=early).status_code == 422
    ok = [r | ({"time": "18:00"} if r["key"] == "workout" else {}) for r in rem]
    assert client.put("/api/reminders", json=ok).status_code == 200
    # someone else with their own plan: no building-gym hours, any reminder time
    client.post("/api/plans/generate", json={"goal": "general", "days_per_week": 3})
    assert client.get("/api/plans/active").json().get("gym") is None
    assert client.put("/api/reminders", json=late).status_code == 200


def test_owner_keeps_building_gym_plan_after_saving_about(client):
    """Saving About used to swap the 13-week building-gym plan for a generated one; now it's kept, and a plan that
    was already swapped comes back once (with every exercise from the latest version)."""
    from sqlalchemy.orm import Session
    from app.db import engine
    from app.services import preset_plan
    client.get("/api/profile")
    with Session(engine) as db:
        preset_plan.install(db)
    # what happened before the fix: a generated plan replaced it
    client.post("/api/plans/generate", json={"goal": "general", "days_per_week": 4})
    with Session(engine) as db:
        from app.models import StoredSecret
        db.query(StoredSecret).filter(StoredSecret.key == "preset:fatloss-95-active-v5").delete()
        db.commit()
    fri = lambda: next(d for d in client.get("/api/plans/active").json()["days"] if d["weekday"] == "Fri")
    want = [e["exercise"] for e in next(d for d in preset_plan.DAYS if d["weekday"] == "Fri")["exercises"]]
    assert [e["exercise"] for e in fri()["exercises"]] == want and "building gym" in client.get("/api/plans/active").json()["name"]
    # saving About keeps it
    r = client.put("/api/users/me", json={**SARA, "name": "Amir", "sex": "male", "favorite_color": "navy"})
    assert r.status_code == 200, r.text
    assert [e["exercise"] for e in fri()["exercises"]] == want
    # the dashboard shows the same exercises
    from datetime import date, timedelta
    nxt = date.today() + timedelta(days=(4 - date.today().weekday()) % 7)
    sess = client.get(f"/api/dashboard?day={nxt}").json()["today_session"]
    assert [e["exercise"] for e in sess["exercises"]] == want
