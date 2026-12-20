"""F1 Investment Calculator Engine. Run: python -m pytest -q
Known values are worked out independently of the engine (closed formulas or by hand)."""
import os
import types

os.environ["OPENAI_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""
import pytest  # noqa: E402

import app as m  # noqa: E402
import investment_simulator as sim  # noqa: E402


def fake_client(fn):
    def create(**kw):
        msgs = kw["messages"]
        text = fn(msgs[0]["content"], msgs[1:])
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=text))])
    return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))


def calc(**body):
    return m.app.test_client().post("/api/simulator/calculate", json=body)


# ---------------------------------------------------------------- known values
def test_lump_sum_500_over_1_year():
    r = sim.project(initial=500, months=12, annual_rate_pct=12)
    assert r["future_value"] == 560.00 and r["total_invested"] == 500 and r["profit"] == 60.00
    assert r["return_pct"] == 12.0
    assert sim.project(initial=500, months=12, annual_rate_pct=8)["future_value"] == 540.00


def test_sip_500_over_2_years():
    r = sim.project(monthly_sip=500, months=24, annual_rate_pct=12)
    i = 1.12 ** (1 / 12) - 1
    by_hand = sum(500 * (1 + i) ** k for k in range(1, 25))   # instalment k months before the end
    assert r["total_invested"] == 12000
    assert r["future_value"] == 13532.49 == round(by_hand, 2)
    assert r["future_value"] == round(sim.sip_value(500, 12, 24), 2)
    assert r["profit"] == 1532.49 and r["return_pct"] == 12.77


def test_zero_and_negative_rates():
    flat = sim.project(monthly_sip=500, months=24, annual_rate_pct=0)
    assert flat["future_value"] == flat["total_invested"] == 12000 and flat["profit"] == 0
    fall = sim.project(initial=500, months=12, annual_rate_pct=-10)
    assert fall["future_value"] == 450.00 and fall["profit"] == -50.00 and fall["return_pct"] == -10.0


def test_lump_sum_plus_sip_adds_up():
    both = sim.project(initial=10000, monthly_sip=1000, months=36, annual_rate_pct=10)
    expect = sim.lump_sum_value(10000, 10, 36) + sim.sip_value(1000, 10, 36)
    assert abs(both["future_value"] - expect) < 0.01 and both["total_invested"] == 46000


def test_growth_over_time_series():
    r = sim.project(initial=1000, monthly_sip=500, months=6, annual_rate_pct=8)
    s = r["series"]
    assert len(s) == 7 and s[0] == {"month": 0, "invested": 1000, "value": 1000}
    assert [p["invested"] for p in s] == [1000, 1500, 2000, 2500, 3000, 3500, 4000]
    assert all(b["value"] > a["value"] for a, b in zip(s, s[1:]))
    assert s[-1]["value"] == r["future_value"] and s[-1]["invested"] == r["total_invested"]


def test_goal_completion():
    r = sim.project(monthly_sip=500, months=24, annual_rate_pct=12, goal=20000)
    assert r["goal"] == {"target": 20000, "completion_pct": 67.7, "reached": False, "gap": 6467.51}
    done = sim.project(initial=500, months=12, annual_rate_pct=12, goal=500)
    assert done["goal"]["reached"] and done["goal"]["gap"] == 0 and done["goal"]["completion_pct"] == 112.0
    assert sim.project(initial=500)["goal"] is None


def test_assumptions_are_stored_with_every_projection():
    a = sim.project(initial=500, months=12, annual_rate_pct=12)["assumptions"]
    assert a["annual_rate_pct"] == 12 and a["model_version"] == "f1-v1" and a["calculated_at"]
    assert a["label"] == "Illustration with assumed rates. Not a forecast."
    assert "inflation" in a["excludes"].lower() and a["compounding"] and a["contributions"]


# ---------------------------------------------------------------- periods and inputs
@pytest.mark.parametrize("period,months", [("1m", 1), ("3m", 3), ("6m", 6), ("1y", 12), ("2y", 24), ("3y", 36), ("5y", 60)])
def test_standard_periods(period, months):
    j = calc(monthly_sip=500, period=period, annual_rate_pct=8).get_json()
    assert j["inputs"]["months"] == months and len(j["series"]) == months + 1
    assert j["total_invested"] == 500 * months


def test_custom_period_and_default_rate():
    j = calc(initial="1,000", period="custom", months=18).get_json()
    assert j["inputs"]["months"] == 18 and j["assumptions"]["rate_source"] == "default"
    assert j["assumptions"]["annual_rate_pct"] == sim.DEFAULT_RATE_PCT
    assert calc(initial=500, months=12, annual_rate_pct=12).get_json()["assumptions"]["rate_source"] == "user"


@pytest.mark.parametrize("body", [
    {},                                                         # nothing to invest
    {"initial": 0, "monthly_sip": 0, "months": 12},
    {"initial": -500, "months": 12},
    {"monthly_sip": "abc", "months": 12},
    {"monthly_sip": True, "months": 12},
    {"monthly_sip": "nan", "months": 12},
    {"initial": 500, "period": "custom"},                       # custom without months
    {"initial": 500, "months": 0},
    {"initial": 500, "months": 481},
    {"initial": 500, "months": 2.5},
    {"initial": 500, "period": "10y"},
    {"initial": 500, "months": 12, "annual_rate_pct": 45},
    {"initial": 500, "months": 12, "goal": -1},
])
def test_bad_inputs_get_a_plain_400(body):
    r = calc(**body)
    assert r.status_code == 400 and r.get_json()["error"]


def test_non_json_body_is_400():
    r = m.app.test_client().post("/api/simulator/calculate", data="x", content_type="text/plain")
    assert r.status_code == 400


def test_hindi_label():
    assert calc(initial=500, months=12, lang="hi").get_json()["assumptions"]["label"] == sim.LABEL["hi"]


# ---------------------------------------------------------------- the calculation needs no AI; the explanation does
def test_calculation_works_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    r = calc(initial=500, months=12, annual_rate_pct=12)
    assert r.status_code == 200 and r.get_json()["future_value"] == 560 and "explanation" not in r.get_json()


def test_explanation_stops_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    r = calc(initial=500, months=12, annual_rate_pct=12, explain=True)
    assert r.status_code == 503 and r.get_json()["ai_unavailable"]


def test_explanation_uses_computed_numbers(monkeypatch):
    seen = {}
    def model(system, msgs):
        seen["prompt"] = msgs[0]["content"]
        return ("If you put in Rs 12,000 over 2 years, at an assumed 12% a year it could show about Rs 13,532. "
                "That is Rs 1,532 more, or 12.77%. This is an illustration, not a forecast.")
    monkeypatch.setattr(m, "client", fake_client(model))
    j = calc(monthly_sip=500, period="2y", annual_rate_pct=12, explain=True).get_json()
    assert "Rs 13,532" in j["explanation"] and "Rs 13,532" in seen["prompt"]
    assert "lump sum" not in seen["prompt"] and "monthly SIP Rs 500" in seen["prompt"]


def test_explanation_with_invented_number_is_blocked(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(lambda s, msgs: "You could end up with Rs 20,000. Not a forecast."))
    assert calc(monthly_sip=500, period="2y", annual_rate_pct=12, explain=True).status_code == 503


def test_unsafe_explanation_is_blocked(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(lambda s, msgs: "Returns are guaranteed, buy now!"))
    assert calc(monthly_sip=500, period="2y", annual_rate_pct=12, explain=True).status_code == 503


def test_numbers_check_handles_commas_and_hindi_digits():
    allowed = {12000.0, 13532.49, 24}
    assert sim.numbers_ok("Rs 12,000 in 24 months becomes Rs 13,532.", allowed)
    assert sim.numbers_ok("₹१२,००० का निवेश", allowed)
    assert not sim.numbers_ok("Rs 12,000 could double to Rs 24,000.", allowed)
