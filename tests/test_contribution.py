"""F7 How Much Should I Invest. Run: python -m pytest -q
"Today" is fixed at 2026-12-20 and goals are stored in a temporary file."""
from datetime import date

import pytest

import app as m
import goal_tracker as gt
import scenario_engine as scen

NOW = date(2026, 12, 20)
MONEY = {"income": 75000, "expenses": 53000, "commitments": 2000, "essential": 35000, "emergency_savings": 50000}
TRIP = {"name": "Goa trip", "type": "vacation", "target": 60000, "saved": 10000, "target_date": "2027-12-20", "monthly": 4000}
COLLEGE = {"name": "Daughter college", "type": "higher_education", "target": 1000000, "saved": 50000,
           "target_date": "2036-12-20", "monthly": 3000}
RAINY = {"name": "Rainy day", "type": "emergency", "target": 100000, "saved": 40000, "target_date": "2027-12-20", "monthly": 0}


@pytest.fixture(autouse=True)
def fixed(monkeypatch, tmp_path):
    monkeypatch.setattr(gt, "today", lambda: NOW)
    monkeypatch.setattr(gt, "STORE", gt.GoalStore(str(tmp_path / "goals.json")))


def c():
    return m.app.test_client()


# ---------------------------------------------------------------- affordable range (code)
def test_afford_known_values_with_safety_fund_missing():
    a = gt.afford(**gt.parse_money(MONEY))
    assert a["surplus"] == 20000 and a["safety_target"] == 105000 and a["safety_shortfall"] == 55000
    assert a["safety_monthly"] == 4584                       # ceil(55,000 / 12), under half the surplus
    assert a["keep_free"] == 6000                            # 30% of the surplus always stays free
    assert a["goal_budget"] == {"low": 4708, "high": 9416}   # 20,000 - 6,000 - 4,584


def test_afford_with_safety_fund_complete():
    a = gt.afford(**gt.parse_money({**MONEY, "emergency_savings": 200000}))
    assert a["safety_monthly"] == 0 and a["goal_budget"] == {"low": 7000, "high": 14000}


def test_safety_fund_never_takes_more_than_half():
    a = gt.afford(**gt.parse_money({**MONEY, "emergency_savings": 0, "essential": 50000}))
    assert a["safety_monthly"] == 10000 and a["goal_budget"]["high"] == 4000


@pytest.mark.parametrize("inc,exp,ess,em", [(30000, 10000, 8000, 0), (75000, 53000, 35000, 999999), (200000, 20000, 20000, 0), (40000, 39000, 30000, 0)])
def test_never_the_whole_surplus(inc, exp, ess, em):
    a = gt.afford(income=inc, expenses=exp, essential=ess, emergency_savings=em)
    assert a["goal_budget"]["high"] + a["safety_monthly"] <= 0.7 * a["surplus"] + 1
    assert a["goal_budget"]["low"] <= a["goal_budget"]["high"]


def test_no_surplus_means_no_room():
    a = gt.afford(**gt.parse_money({"income": 30000, "expenses": 32000}))
    assert a["surplus"] == 0 and a["goal_budget"] == {"low": 0, "high": 0}
    fit = gt.goal_fit(gt.project_goal(gt.clean_goal(TRIP)), a, gt.parse_rates({}))
    assert fit["fit"] == "no_room" and fit["gap"] == fit["required"]


def test_trimming_adds_to_the_surplus():
    base = gt.afford(**gt.parse_money(MONEY))
    more = gt.afford(**gt.parse_money({**MONEY, "extra": 3000}))
    assert more["surplus"] == base["surplus"] + 3000 and more["goal_budget"]["high"] > base["goal_budget"]["high"]


def test_essential_defaults_to_all_spending():
    assert gt.parse_money({"income": 50000, "expenses": 30000})["essential"] == 30000


# ---------------------------------------------------------------- one goal against the range
def test_goal_fit_levels_and_plain_gap():
    rates = gt.parse_rates({})
    budget = gt.afford(**gt.parse_money(MONEY))                # 4,708 to 9,416
    trip = gt.goal_fit(gt.project_goal(gt.clean_goal(TRIP)), budget, rates)
    assert trip["required"] == scen.required_monthly(60000, 10000, 12, gt.SAVINGS_RATE_PCT) and trip["fit"] == "comfortable"
    college = gt.goal_fit(gt.project_goal(gt.clean_goal(COLLEGE)), budget, rates)
    assert college["required"] == 4921 and college["fit"] == "stretch" and college["gap"] == 0   # between 4,708 and 9,416
    big = gt.goal_fit(gt.project_goal(gt.clean_goal({**COLLEGE, "target": 5000000})), budget, rates)
    assert big["fit"] == "hard" and big["gap"] == big["required"] - 9416
    assert big["at_budget"]["months"] > 120                    # reachable later at the budget's top


def test_projection_endpoint_inline_and_stored():
    r = c().post("/api/goals/projection", json={**MONEY, "goal": {"target": 400000, "saved": 0, "target_date": "2029-06-20"}})   # 30 months: savings
    j = r.get_json()
    assert r.status_code == 200 and j["goal_budget"]["high"] == 9416 and j["goal"]["track"] == "savings"
    assert j["fit"]["required"] == j["goal"]["monthly_needed"]["savings"] and j["fit"]["fit"] == "hard"
    gid = c().post("/api/goals", json=COLLEGE).get_json()["id"]
    j = c().post("/api/goals/projection", json={**MONEY, "goal_id": gid}).get_json()
    assert j["fit"]["name"] == "Daughter college"
    assert c().post("/api/goals/projection", json={**MONEY, "goal_id": "nope"}).status_code == 404


@pytest.mark.parametrize("body", [{}, {"income": 0}, {"income": "x"}, {"income": 50000, "expenses": -1},
                                  {"income": 50000, "commitments": "lots"}, {"income": 50000, "rates": {"neutral": 99}}])
def test_bad_money_inputs_get_a_plain_400(body):
    r = c().post("/api/goals/contribution-plan", json=body)
    assert r.status_code == 400 and r.get_json()["error"]


# ---------------------------------------------------------------- plan across goals
def test_contribution_plan_order_and_limits():
    for g in (COLLEGE, TRIP, RAINY):
        c().post("/api/goals", json=g)
    j = c().post("/api/goals/contribution-plan", json=MONEY).get_json()
    assert [g["name"] for g in j["goals"]] == ["Rainy day", "Goa trip", "Daughter college"]   # emergency, then nearest date
    assert sum(g["suggested"] for g in j["goals"]) == j["planned_total"] <= j["goal_budget"]["high"]
    assert j["planned_total"] + j["unplanned"] == j["goal_budget"]["high"]
    for g in j["goals"]:
        assert g["suggested"] + g["short"] == g["required"]
    rainy = j["goals"][0]
    assert rainy["track"] == "savings" and rainy["suggested"] == min(rainy["required"], 9416)


def test_plan_works_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    c().post("/api/goals", json=TRIP)
    assert c().post("/api/goals/contribution-plan", json=MONEY).status_code == 200
