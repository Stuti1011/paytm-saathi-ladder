"""F6 Personal Goal Tracker. Run: python -m pytest -q
"Today" is fixed at 2026-12-20 and goals are stored in a temporary file."""
import os
import types
from datetime import date

os.environ["OPENAI_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""
import pytest  # noqa: E402

import app as m  # noqa: E402
import goal_tracker as gt  # noqa: E402
import investment_simulator as sim  # noqa: E402
import scenario_engine as scen  # noqa: E402

NOW = date(2026, 12, 20)
TRIP = {"name": "Goa trip", "type": "vacation", "target": 60000, "saved": 10000, "target_date": "2027-12-20", "monthly": 4000}
COLLEGE = {"name": "Daughter college", "type": "higher_education", "target": 1000000, "saved": 50000,
           "target_date": "2036-12-20", "monthly": 3000, "comfort": 2}
HOME = {"name": "First home", "type": "house", "target": 5000000, "saved": 20000, "target_date": "2031-12-20", "monthly": 500}


@pytest.fixture(autouse=True)
def fixed(monkeypatch, tmp_path):
    monkeypatch.setattr(gt, "today", lambda: NOW)
    monkeypatch.setattr(gt, "STORE", gt.GoalStore(str(tmp_path / "goals.json")))


def fake_client(fn):
    def create(**kw):
        text = fn(kw["messages"][0]["content"], kw["messages"][1:])
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=text))])
    return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))


def c():
    return m.app.test_client()


def proj(body, **rates):
    return gt.project_goal(gt.clean_goal(body), gt.parse_rates(rates), now=NOW)


# ---------------------------------------------------------------- progress maths
def test_progress_numbers():
    p = proj(TRIP)["progress"]
    assert p == {"target": 60000, "saved": 10000, "remaining": 50000, "completion_pct": 16.7, "months_left": 12, "days_left": 365}


def test_short_goal_is_projected_as_savings_not_market():
    p = proj(TRIP)
    assert p["track"] == "savings" and p["track_reason"] == "short" and list(p["paths"]) == ["savings"]
    assert p["projected_value"] == sim.project(10000, 4000, 12, gt.SAVINGS_RATE_PCT)["future_value"]
    assert p["status"] == "on_track" and p["education"] == [{"kind": "short_goal_savings"}]
    assert p["monthly_needed"]["savings"] == scen.required_monthly(60000, 10000, 12, gt.SAVINGS_RATE_PCT)


def test_emergency_fund_is_always_savings():
    p = proj({**COLLEGE, "type": "emergency", "name": "Rainy day"})
    assert p["track"] == "savings" and p["track_reason"] == "emergency" and "neutral" not in p["paths"]
    assert {"kind": "emergency_savings"} in p["education"]


def test_three_year_line_matches_the_ladder_rule():
    assert gt.MIN_MARKET_MONTHS == m.MIN_GOAL_YEARS * 12
    assert proj({**COLLEGE, "target_date": "2029-12-19"})["track"] == "savings"   # 35 months
    assert proj({**COLLEGE, "target_date": "2029-12-20"})["track"] == "market"    # 36 months


def test_long_goal_has_three_scenarios_and_a_known_projection():
    p = proj(COLLEGE)
    assert p["track"] == "market" and set(p["paths"]) == {"positive", "neutral", "negative"} and p["main"] == "neutral"
    assert p["projected_value"] == sim.project(50000, 3000, 120, 8)["future_value"]
    assert len(p["paths"]["neutral"]["values"]) == 121 and p["contributions"][-1] == 50000 + 3000 * 120
    n = p["monthly_needed"]
    assert n["positive"] < n["neutral"] < n["negative"]
    assert sim.project(50000, n["neutral"], 120, 8)["future_value"] >= 1000000


def test_projected_completion_date():
    p = proj(COLLEGE)
    mo = p["projected_completion"]["months"]
    assert sim.project(50000, 3000, mo, 8)["future_value"] >= 1000000 > sim.project(50000, 3000, mo - 1, 8)["future_value"]
    assert p["projected_completion"]["date"] == gt.add_months(NOW, mo).isoformat()
    assert proj(TRIP)["projected_completion"] == {"months": 12, "date": "2027-12-20"}


def test_reached_and_date_passed():
    assert proj({**TRIP, "saved": 60000})["status"] == "reached"
    stored = gt.clean_goal(TRIP)
    late = gt.project_goal(stored, now=date(2028, 1, 5))
    assert late["status"] == "date_passed" and late["progress"]["months_left"] == 0
    assert late["suggestions"] == [{"kind": "new_date"}] and late["paths"] == {}


def test_recalculates_when_assumptions_change():
    low, high = proj(COLLEGE, neutral=6), proj(COLLEGE, neutral=10, positive=12)
    assert low["projected_value"] < high["projected_value"]
    assert proj(TRIP, savings=4)["projected_value"] < proj(TRIP, savings=7)["projected_value"]


# ---------------------------------------------------------------- honest options for big goals
def test_behind_goal_gets_more_monthly_and_more_time():
    s = {x["kind"]: x for x in proj(COLLEGE)["suggestions"]}
    assert s["more_monthly"]["amount"] == proj(COLLEGE)["monthly_needed"]["neutral"]
    assert s["more_monthly"]["extra"] == s["more_monthly"]["amount"] - 3000
    assert s["more_time"]["months"] > 120


def test_property_on_500_a_month_is_honest():
    p = proj(HOME)
    kinds = [x["kind"] for x in p["suggestions"]]
    assert p["status"] == "behind" and "too_far" in kinds and "honest_big" in kinds
    dp = next(x for x in p["suggestions"] if x["kind"] == "down_payment")
    assert dp["target"] == 1000000 and dp["monthly"] == scen.required_monthly(1000000, 20000, 60, 8)
    assert p["projected_completion"] is None


def test_low_comfort_gets_a_gentle_note():
    assert {"kind": "low_comfort"} in proj(COLLEGE)["education"]
    assert {"kind": "low_comfort"} not in proj({**COLLEGE, "comfort": 4})["education"]


def test_date_helpers():
    assert gt.months_between(date(2026, 12, 20), date(2027, 12, 19)) == 11
    assert gt.add_months(date(2027, 1, 31), 1) == date(2027, 2, 28) and gt.add_months(date(2027, 1, 31), 13) == date(2028, 2, 29)


# ---------------------------------------------------------------- create, read, edit, delete
def test_crud_round_trip():
    r = c().post("/api/goals", json=TRIP)
    assert r.status_code == 201
    gid = r.get_json()["id"]
    assert [g["id"] for g in c().get("/api/goals").get_json()["goals"]] == [gid]
    assert c().get(f"/api/goals/{gid}").get_json()["progress"]["saved"] == 10000

    u = c().put(f"/api/goals/{gid}", json={"saved": 30000, "name": "Goa with family"}).get_json()
    assert u["name"] == "Goa with family" and u["progress"]["saved"] == 30000 and u["target"] == 60000

    assert c().delete(f"/api/goals/{gid}").get_json() == {"deleted": gid}
    assert c().get("/api/goals").get_json()["goals"] == []
    assert c().get(f"/api/goals/{gid}").status_code == 404
    assert c().put(f"/api/goals/{gid}", json={"saved": 1}).status_code == 404
    assert c().delete(f"/api/goals/{gid}").status_code == 404


def test_goals_survive_a_restart():
    gid = c().post("/api/goals", json=COLLEGE).get_json()["id"]
    again = gt.GoalStore(gt.STORE.path)
    assert again.get(gid)["name"] == "Daughter college"


def test_list_uses_given_rates():
    c().post("/api/goals", json=COLLEGE)
    a = c().get("/api/goals?neutral=6").get_json()["goals"][0]["projected_value"]
    b = c().get("/api/goals?neutral=10&positive=12").get_json()["goals"][0]["projected_value"]
    assert a < b and c().get("/api/goals?neutral=50").status_code == 400


def test_an_old_date_can_stay_but_a_new_date_must_be_ahead(monkeypatch):
    gid = c().post("/api/goals", json=TRIP).get_json()["id"]
    monkeypatch.setattr(gt, "today", lambda: date(2028, 3, 1))
    assert c().put(f"/api/goals/{gid}", json={"saved": 20000}).status_code == 200
    assert c().put(f"/api/goals/{gid}", json={"target_date": "2028-03-15"}).status_code == 400


@pytest.mark.parametrize("body", [
    {**TRIP, "name": ""}, {**TRIP, "name": "x" * 61}, {**TRIP, "type": "crypto"}, {**TRIP, "target": 0},
    {**TRIP, "target": "abc"}, {**TRIP, "saved": -1}, {**TRIP, "monthly": -5}, {**TRIP, "target_date": "next year"},
    {**TRIP, "target_date": "2027-01-10"}, {**TRIP, "target_date": "2070-01-01"}, {**TRIP, "comfort": 7},
    {**TRIP, "comfort": 2.5}, "not an object",
])
def test_bad_goals_get_a_plain_400(body):
    r = c().post("/api/goals", json=body)
    assert r.status_code == 400 and r.get_json()["error"]


def test_goal_limit():
    for i in range(gt.MAX_GOALS):
        assert c().post("/api/goals", json={**TRIP, "name": f"g{i}"}).status_code == 201
    assert c().post("/api/goals", json=TRIP).status_code == 400


# ---------------------------------------------------------------- the AI only explains
def test_tracker_works_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    assert c().post("/api/goals", json=COLLEGE).status_code == 201 and c().get("/api/goals").status_code == 200


def test_explanation_stops_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    gid = c().post("/api/goals", json=COLLEGE).get_json()["id"]
    r = c().post(f"/api/goals/{gid}/explain", json={"lang": "en"})
    assert r.status_code == 503 and r.get_json()["ai_unavailable"]


def test_explanation_uses_computed_numbers(monkeypatch):
    p = proj(COLLEGE)
    need = p["monthly_needed"]["neutral"]
    seen = {}
    def model(system, msgs):
        seen["prompt"] = msgs[0]["content"]
        return (f"You have saved Rs 50,000 of Rs 10,00,000. On the neutral path you would need Rs {need:,} a month, "
                "not Rs 3,000. These rates are assumptions, not a forecast.")
    monkeypatch.setattr(m, "client", fake_client(model))
    gid = c().post("/api/goals", json=COLLEGE).get_json()["id"]
    j = c().post(f"/api/goals/{gid}/explain", json={"lang": "en"}).get_json()
    assert f"Rs {need:,}" in j["explanation"] and "Daughter college" in seen["prompt"]


def test_explanation_with_invented_number_or_unsafe_words_is_blocked(monkeypatch):
    gid = c().post("/api/goals", json=COLLEGE).get_json()["id"]
    monkeypatch.setattr(m, "client", fake_client(lambda s, msgs: "You will have Rs 9,99,999 for sure."))
    assert c().post(f"/api/goals/{gid}/explain", json={}).status_code == 503
    monkeypatch.setattr(m, "client", fake_client(lambda s, msgs: "Guaranteed to grow, buy now."))
    assert c().post(f"/api/goals/{gid}/explain", json={}).status_code == 503


def test_numbers_in_the_goal_name_are_allowed(monkeypatch):
    gid = c().post("/api/goals", json={**TRIP, "name": "Trip 2027"}).get_json()["id"]
    monkeypatch.setattr(m, "client", fake_client(lambda s, msgs: "Your Trip 2027 goal is on track. Rates are assumed."))
    assert c().post(f"/api/goals/{gid}/explain", json={}).status_code == 200
