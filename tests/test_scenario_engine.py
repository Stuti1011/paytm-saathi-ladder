"""F4 Scenario engine and graph maths. Run: python -m pytest -q
The browser maths (static/scenarios.js) is run under Node and must match the Python engine."""
import json
import os
import shutil
import subprocess
import types

os.environ["OPENAI_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""
import pytest  # noqa: E402

import app as m  # noqa: E402
import investment_simulator as sim  # noqa: E402
import scenario_engine as scen  # noqa: E402

JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "scenarios.js")


def fake_client(fn):
    def create(**kw):
        text = fn(kw["messages"][0]["content"], kw["messages"][1:])
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=text))])
    return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))


def post(**body):
    return m.app.test_client().post("/api/simulator/scenarios", json=body)


def run(**kw):
    return scen.scenarios(**scen.parse_inputs(kw))


# ---------------------------------------------------------------- three scenarios from stated assumptions
def test_three_paths_use_the_stated_rates():
    r = run(monthly_sip=500, period="2y")
    sc = r["scenarios"]
    assert {k: sc[k]["annual_rate_pct"] for k in scen.KEYS} == scen.DEFAULT_RATES
    assert sc["positive"]["future_value"] > sc["neutral"]["future_value"] > sc["negative"]["future_value"] > 12000
    assert sc["neutral"]["future_value"] == sim.project(monthly_sip=500, months=24, annual_rate_pct=8)["future_value"]
    assert r["total_invested"] == 12000 and r["contributions"][0] == 0 and r["contributions"][-1] == 12000
    assert all(len(sc[k]["values"]) == 25 for k in (*scen.KEYS, "stress"))


def test_assumptions_are_documented():
    a = run(initial=1000, months=12, rates={"positive": 10, "neutral": 6, "negative": -2})["assumptions"]
    assert a["rates"] == {"positive": 10, "neutral": 6, "negative": -2}
    assert "10%" in a["definitions"]["positive"] and "-2%" in a["definitions"]["negative"]
    assert "30%" in a["definitions"]["stress"] and "month 6" in a["definitions"]["stress"]
    assert a["label"] == sim.LABEL["en"] and "market history" in a["rate_basis"]


def test_user_adjusted_rates():
    r = run(initial=1000, months=12, rates={"positive": 20, "neutral": 10, "negative": -10})
    assert [r["scenarios"][k]["future_value"] for k in scen.KEYS] == [1200.00, 1100.00, 900.00]


# ---------------------------------------------------------------- stress test: how a fall changes the value
def test_stress_fall_known_value():
    r = run(initial=10000, months=12, stress={"fall_pct": 30, "month": 6})
    s = r["scenarios"]["stress"]
    assert s["future_value"] == 7560.00                           # 10,000 x 1.08 x 0.70
    assert s["effect"] == -3240.00 and (s["fall_pct"], s["fall_month"]) == (30, 6)
    assert s["values"][5] == r["scenarios"]["neutral"]["values"][5]   # same path before the fall


def test_bigger_fall_means_lower_value_and_zero_fall_changes_nothing():
    vals = [run(monthly_sip=500, period="3y", stress={"fall_pct": f})["scenarios"]["stress"]["future_value"] for f in (0, 10, 30, 60)]
    assert vals == sorted(vals, reverse=True)
    r = run(monthly_sip=500, period="3y", stress={"fall_pct": 0})
    assert r["scenarios"]["stress"]["values"] == r["scenarios"]["neutral"]["values"] and r["scenarios"]["stress"]["effect"] == 0


def test_default_fall_month_is_mid_way():
    assert run(monthly_sip=500, months=7)["scenarios"]["stress"]["fall_month"] == 4
    assert run(monthly_sip=500, months=1)["scenarios"]["stress"]["fall_month"] == 1


# ---------------------------------------------------------------- goal: monthly amount and deadline
def test_required_monthly_known_value_and_it_really_reaches_the_goal():
    assert scen.required_monthly(12000, 0, 24, 0) == 500
    for goal, initial, months, rate in ((100000, 0, 36, 8), (50000, 10000, 24, 12), (250000, 5000, 60, 3), (20000, 0, 12, -5)):
        need = scen.required_monthly(goal, initial, months, rate)
        assert sim.project(initial, need, months, rate)["future_value"] >= goal - 0.005
        assert sim.project(initial, need - 1, months, rate)["future_value"] < goal


def test_lump_sum_already_enough_needs_nothing():
    assert scen.required_monthly(1000, 1000, 12, 8) == 0


def test_longer_deadline_needs_less_each_month():
    needs = [run(monthly_sip=500, months=mo, goal=100000)["scenarios"]["neutral"]["required_monthly"] for mo in (12, 24, 36, 60)]
    assert needs == sorted(needs, reverse=True) and needs[0] > needs[-1]


def test_more_each_month_covers_more_of_the_goal():
    pct = [run(monthly_sip=s, period="2y", goal=50000)["scenarios"]["neutral"]["goal"]["completion_pct"] for s in (500, 1000, 2000)]
    assert pct == sorted(pct) and pct[0] < pct[-1]
    assert run(monthly_sip=500, period="2y")["scenarios"]["neutral"]["goal"] is None


# ---------------------------------------------------------------- API and inputs
def test_endpoint_works_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    r = post(monthly_sip=500, period="2y", goal=20000)
    assert r.status_code == 200
    j = r.get_json()
    assert set(j["scenarios"]) == {"positive", "neutral", "negative", "stress"} and "explanation" not in j


@pytest.mark.parametrize("body", [
    {},
    {"monthly_sip": 500, "months": 12, "rates": {"positive": 5, "neutral": 8, "negative": 3}},   # out of order
    {"monthly_sip": 500, "months": 12, "rates": {"positive": 40}},
    {"monthly_sip": 500, "months": 12, "rates": {"neutral": "x"}},
    {"monthly_sip": 500, "months": 12, "rates": [1, 2, 3]},
    {"monthly_sip": 500, "months": 12, "stress": {"fall_pct": 95}},
    {"monthly_sip": 500, "months": 12, "stress": {"fall_pct": -5}},
    {"monthly_sip": 500, "months": 12, "stress": {"month": 13}},
    {"monthly_sip": 500, "months": 12, "stress": {"month": 0}},
    {"monthly_sip": 500, "months": 12, "stress": "big"},
])
def test_bad_inputs_get_a_plain_400(body):
    r = post(**body)
    assert r.status_code == 400 and r.get_json()["error"]


def test_explanation_stops_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    r = post(monthly_sip=500, period="2y", explain=True)
    assert r.status_code == 503 and r.get_json()["ai_unavailable"]


def test_explanation_uses_only_computed_numbers(monkeypatch):
    seen = {}
    def model(system, msgs):
        seen["prompt"] = msgs[0]["content"]
        return ("You put in Rs 12,000 over 2 years. With the assumed rates it could show Rs 13,532 on the positive path, "
                "Rs 13,014 on the neutral path or Rs 12,377 on the negative path. These are assumptions, not a forecast.")
    monkeypatch.setattr(m, "client", fake_client(model))
    r = run(monthly_sip=500, period="2y", rates={"positive": 12})
    sc = r["scenarios"]
    assert (round(sc["positive"]["future_value"]), round(sc["neutral"]["future_value"]), round(sc["negative"]["future_value"])) == (13532, 13014, 12377)
    j = post(monthly_sip=500, period="2y", rates={"positive": 12}, explain=True).get_json()
    assert "Rs 13,014" in j["explanation"] and "Stress test" in seen["prompt"]


def test_explanation_with_invented_number_is_blocked(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(lambda s, msgs: "It could reach Rs 50,000. Not a forecast."))
    assert post(monthly_sip=500, period="2y", explain=True).status_code == 503


def test_unsafe_explanation_is_blocked(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(lambda s, msgs: "This is risk-free, it will definitely go up."))
    assert post(monthly_sip=500, period="2y", explain=True).status_code == 503


def test_page_has_the_simulator_and_loads_the_maths():
    c = m.app.test_client()
    html = c.get("/").get_data(as_text=True)
    assert 'id="s6"' in html and "/static/scenarios.js" in html and 'id="simchart"' in html
    assert c.get("/static/scenarios.js").status_code == 200


# ---------------------------------------------------------------- browser maths == server maths
CASES = [
    {"initial": 0, "monthly_sip": 500, "months": 24, "goal": None},
    {"initial": 500, "monthly_sip": 0, "months": 12, "goal": 1000},
    {"initial": 10000, "monthly_sip": 2500, "months": 60, "goal": 250000,
     "rates": {"positive": 14, "neutral": 9.5, "negative": -4}, "fall_pct": 45, "fall_month": 7},
    {"initial": 0, "monthly_sip": 100, "months": 1, "goal": 50},
    {"initial": 123456, "monthly_sip": 789, "months": 360, "goal": 5000000,
     "rates": {"positive": 0, "neutral": 0, "negative": 0}, "fall_pct": 0, "fall_month": 360},
]


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_browser_maths_matches_python():
    cases = []
    for c in CASES:
        c = {"rates": dict(scen.DEFAULT_RATES), "fall_pct": scen.DEFAULT_FALL_PCT,
             "fall_month": scen.default_fall_month(c["months"]), **c}
        cases.append(c)
    code = ("const S=require(process.env.SIM_JS);let d='';process.stdin.on('data',c=>d+=c).on('end',()=>"
            "console.log(JSON.stringify(JSON.parse(d).map(c=>S.validate(c)||S.scenarios(c)))));")
    out = subprocess.run(["node", "-e", code], input=json.dumps(cases), capture_output=True, text=True,
                         env={**os.environ, "SIM_JS": JS}, check=True).stdout
    for c, js in zip(cases, json.loads(out)):
        assert not isinstance(js, str), js
        py = scen.scenarios(initial=c["initial"], monthly_sip=c["monthly_sip"], months=c["months"], goal=c["goal"],
                            rates=c["rates"], fall_pct=c["fall_pct"], fall_month=c["fall_month"])
        assert py["contributions"] == js["contributions"] and py["total_invested"] == js["total_invested"]
        for k in (*scen.KEYS, "stress"):
            p, j = py["scenarios"][k], js["scenarios"][k]
            assert all(abs(a - b) <= 0.011 for a, b in zip(p["values"], j["values"])) and len(p["values"]) == len(j["values"])
            assert abs(p["future_value"] - j["future_value"]) <= 0.011 and abs(p["return_pct"] - j["return_pct"]) <= 0.011
            assert p.get("required_monthly") == j.get("required_monthly")
            if c["goal"]:
                assert abs(p["goal"]["completion_pct"] - j["goal"]["completion_pct"]) <= 0.11
                assert p["goal"]["reached"] == j["goal"]["reached"]
        assert abs(py["scenarios"]["stress"]["effect"] - js["scenarios"]["stress"]["effect"]) <= 0.011


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_browser_rejects_what_the_server_rejects():
    bad = [{"initial": 0, "monthly_sip": 0, "months": 12},
           {"initial": 0, "monthly_sip": 500, "months": 12, "rates": {"positive": 5, "neutral": 8, "negative": 3}},
           {"initial": 0, "monthly_sip": 500, "months": 12, "fall_pct": 95},
           {"initial": 0, "monthly_sip": 500, "months": 12, "fall_month": 13}]
    cases = [{"goal": None, "rates": dict(scen.DEFAULT_RATES), "fall_pct": 30, "fall_month": 6, **b} for b in bad]
    code = ("const S=require(process.env.SIM_JS);let d='';process.stdin.on('data',c=>d+=c).on('end',()=>"
            "console.log(JSON.stringify(JSON.parse(d).map(c=>S.validate(c)))));")
    out = json.loads(subprocess.run(["node", "-e", code], input=json.dumps(cases), capture_output=True, text=True,
                                    env={**os.environ, "SIM_JS": JS}, check=True).stdout)
    assert all(isinstance(e, str) and e for e in out)
    for c in cases:
        body = {"initial": c["initial"], "monthly_sip": c["monthly_sip"], "months": c["months"], "rates": c["rates"],
                "stress": {"fall_pct": c["fall_pct"], "month": c["fall_month"]}}
        assert post(**body).status_code == 400
