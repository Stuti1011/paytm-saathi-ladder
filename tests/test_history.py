"""F4 with real history (F2 data): past SIP replay, volatility, drawdowns, history-sized assumptions, the Monte
Carlo range, and the F13 benchmark alert. Market data is replaced by small known NAV series here, so every
expected figure can be worked out by hand. Run: python -m pytest -q"""
import os
import types
from datetime import date

os.environ["OPENAI_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""

import pytest  # noqa: E402

import app as m  # noqa: E402
import investment_simulator as sim  # noqa: E402
import market_alerts as ma  # noqa: E402
import scenario_engine as scen  # noqa: E402


def months_series(navs, start=(2020, 1)):
    """One NAV on the 15th of each month."""
    y, mo = start
    out = []
    for nav in navs:
        out.append({"date": f"15-{mo:02d}-{y}", "nav": nav})
        mo += 1
        if mo == 13:
            y, mo = y + 1, 1
    return out


def feed(history, status="live"):
    return lambda code: {"history": history, "source": "MFAPI" if status != "sample" else "Synthetic sample backup",
                         "cache_status": status, "fetched_at": "2026-12-18T00:00:00Z", "category": "Broad index fund"}


STEADY = months_series([round(100 * 1.01 ** i, 6) for i in range(37)])   # exactly +1% every month for 3 years


def http():
    return m.app.test_client()


# ---------------------------------------------------------------- stats and past SIP
def test_steady_growth_has_no_volatility_and_known_rolling_return(monkeypatch):
    monkeypatch.setattr(scen, "get_nav_history", feed(STEADY))
    h = scen.real_history("119063", 0, 500, 12)
    st = h["stats"]
    assert st["volatility_pct"] == 0
    assert st["rolling_pct"]["median"] == st["rolling_pct"]["p25"] == st["rolling_pct"]["p75"] == 12.68  # 1.01^12
    assert st["max_drawdown"]["pct"] == 0 and st["max_drawdown"]["recovered_date"] is None
    assert h["label"] == "Replay of real past data. Not a forecast."
    assert "Past performance does not guarantee" in h["disclaimer"]


def test_past_sip_matches_the_projection_model_on_steady_growth(monkeypatch):
    """Same conventions as F1 (lump sum at start, SIP at the start of each month), so 1% a month of real NAV
    growth must give the F1 projection at the equivalent yearly rate."""
    monkeypatch.setattr(scen, "get_nav_history", feed(STEADY))
    past = scen.real_history("119063", 1000, 500, 24)["past"]
    proj = sim.project(1000, 500, 24, (1.01 ** 12 - 1) * 100)
    assert past["months"] == 24 and len(past["values"]) == 25
    assert past["total_invested"] == proj["total_invested"] == 13000
    assert abs(past["final_value"] - proj["future_value"]) < 0.05
    assert past["contributions"][0] == 1000 and past["contributions"][-1] == 13000


def test_past_sip_is_capped_at_the_history_available(monkeypatch):
    monkeypatch.setattr(scen, "get_nav_history", feed(STEADY))
    assert scen.real_history("119063", 0, 500, 120)["past"]["months"] == 36


def test_drawdown_dates_and_recovery():
    rows = [(date(2020, 1, d), n) for d, n in [(1, 100), (2, 120), (3, 60), (4, 90), (5, 130)]]
    dd = scen.max_drawdown(rows)
    assert dd == {"pct": 50.0, "peak_date": "2020-01-02", "trough_date": "2020-01-03", "recovered_date": "2020-01-05"}


def test_suggested_assumptions_are_ordered_rounded_and_clamped():
    st = {"rolling_pct": {"p25": 7.26, "median": 13.24, "p75": 41.0}, "max_drawdown": {"pct": 38.36},
          "volatility_pct": 16.0, "window_months": 24, "years": 13.9}
    sg = scen.suggested_assumptions(st)
    assert sg["rates"] == {"positive": 30.0, "neutral": 13.0, "negative": 7.5}   # 41 capped at the simulator max
    assert sg["fall_pct"] == 40 and sg["volatility_pct"] == 16.0
    assert "75th, 50th and 25th percentile" in sg["basis"]
    scen.scenarios(months=12, monthly_sip=500, rates=sg["rates"], fall_pct=sg["fall_pct"])   # accepted as inputs


# ---------------------------------------------------------------- history never changes with assumptions
def test_history_route_ignores_assumed_rates(monkeypatch):
    monkeypatch.setattr(scen, "get_nav_history", feed(STEADY))
    base = {"monthly_sip": 500, "months": 24, "scheme_code": "119063"}
    a = http().post("/api/simulator/history", json=base).get_json()
    b = http().post("/api/simulator/history", json={**base, "annual_rate_pct": -20,
                                                     "rates": {"positive": 30, "neutral": 1, "negative": -50}}).get_json()
    assert a["past"] == b["past"] and a["stats"] == b["stats"]


def test_history_refuses_sample_data_and_glitches(monkeypatch):
    monkeypatch.setattr(scen, "get_nav_history", feed(STEADY, status="sample"))
    r = http().post("/api/simulator/history", json={"monthly_sip": 500, "months": 12})
    assert r.status_code == 503 and r.get_json()["history_unavailable"]
    glitch = months_series([100] * 20 + [10000] + [101] * 20)                       # a 100x one-day spike
    monkeypatch.setattr(scen, "get_nav_history", feed(glitch))
    r = http().post("/api/simulator/history", json={"monthly_sip": 500, "months": 12})
    assert r.status_code == 503 and "jump" in r.get_json()["error"]
    monkeypatch.setattr(scen, "get_nav_history", feed(months_series([100, 101, 102])))
    assert http().post("/api/simulator/history", json={"monthly_sip": 500, "months": 12}).status_code == 503


def test_history_rejects_bad_inputs():
    assert http().post("/api/simulator/history", json={"monthly_sip": 500, "scheme_code": "999"}).status_code == 400
    assert http().post("/api/simulator/history", json={"monthly_sip": -5}).status_code == 400


# ---------------------------------------------------------------- Monte Carlo range
def test_range_with_no_volatility_is_the_neutral_path():
    mc = scen.monte_carlo(0, 500, 24, 8, 0)
    proj = sim.project(0, 500, 24, 8)
    assert mc["final"]["p10"] == mc["final"]["p50"] == mc["final"]["p90"] == proj["future_value"]


def test_range_is_ordered_repeatable_and_labelled():
    a = scen.monte_carlo(1000, 500, 36, 8, 16)
    b = scen.monte_carlo(1000, 500, 36, 8, 16)
    assert a["p10"] == b["p10"] and a["p90"] == b["p90"]
    assert all(lo <= mid <= hi for lo, mid, hi in zip(a["p10"], a["p50"], a["p90"]))
    assert a["final"]["p10"] < a["final"]["p50"] < a["final"]["p90"]
    assert "not a probability" in a["label"] and a["assumptions"]["runs"] == scen.MC_RUNS


def test_range_route_validates():
    r = http().post("/api/simulator/range", json={"monthly_sip": 500, "months": 24, "annual_rate_pct": 8,
                                                  "volatility_pct": 15})
    assert r.status_code == 200 and len(r.get_json()["p50"]) == 25
    assert http().post("/api/simulator/range", json={"monthly_sip": 500, "volatility_pct": 99}).status_code == 400


# ---------------------------------------------------------------- F13 benchmark alert
DAILY = [{"date": f"{d:02d}-12-2026", "nav": n} for d, n in [(1, 100), (8, 110), (15, 104.5), (18, 98.0)]]


def test_benchmark_fall_measures_from_the_window_high():
    f = ma.benchmark_fall(DAILY, 30)
    assert f["peak_nav"] == 110 and f["peak_date"] == "2026-12-08" and f["change_pct"] == -10.91
    assert ma.benchmark_fall(DAILY, 5)["peak_nav"] == 104.5      # only the last 5 days count


@pytest.fixture
def store(monkeypatch, tmp_path):
    s = ma.AlertStore(str(tmp_path / "alerts.json"))
    monkeypatch.setattr(ma, "STORE", s)
    monkeypatch.setattr(ma, "get_nav_history", feed(DAILY))
    return s


def test_benchmark_alert_fires_at_threshold_once_per_cooldown(store):
    store.update_preferences({"enabled": True, "drop_pct": 50, "benchmark_enabled": True, "benchmark_drop_pct": 10})
    first = ma.build_alerts(store)
    assert [a["type"] for a in first["alerts"] if a["type"] == "benchmark_fall"] == ["benchmark_fall"]
    assert "index fund NAV" in first["benchmark_status"]
    assert not [a for a in ma.build_alerts(store)["alerts"] if a["type"] == "benchmark_fall"]


def test_benchmark_alert_stays_quiet_below_threshold_or_when_off(store):
    store.update_preferences({"enabled": True, "drop_pct": 50, "benchmark_enabled": True, "benchmark_drop_pct": 12})
    assert not [a for a in ma.build_alerts(store)["alerts"] if a["type"] == "benchmark_fall"]
    store.update_preferences({"enabled": True, "drop_pct": 50, "benchmark_enabled": False, "benchmark_drop_pct": 1})
    r = ma.build_alerts(store)
    assert not [a for a in r["alerts"] if a["type"] == "benchmark_fall"] and r["benchmark_status"] == "Benchmark alert is off."


def test_benchmark_never_uses_sample_data(store, monkeypatch):
    store.update_preferences({"enabled": True, "benchmark_enabled": True, "benchmark_drop_pct": 1})
    assert ma.check_benchmark(store, store.preferences())[0] is not None   # live feed fires
    monkeypatch.setattr(ma, "get_nav_history", feed(DAILY, status="sample"))
    alert, status = ma.check_benchmark(store, store.preferences())
    assert alert is None and "unavailable" in status


def test_benchmark_preferences_validate(store):
    for bad in ({"benchmark_drop_pct": 0}, {"benchmark_drop_pct": 95}, {"benchmark_window_days": 2}):
        with pytest.raises(ValueError):
            store.update_preferences(bad)


def test_old_preference_files_get_the_new_defaults(store):
    import json
    with open(store.path, "w", encoding="utf-8") as f:
        json.dump({"preferences": {"enabled": True, "scheme_code": "119063", "drop_pct": 5, "units": None,
                                   "value_threshold": None, "cooldown_hours": 24, "reference_nav": None}}, f)
    assert store.preferences()["benchmark_enabled"] is False


def _ai(reply):
    """Fake model: `reply` for the benchmark alert, a number-free calm line for any other alert."""
    def create(**kw):
        facts = kw["messages"][-1]["content"]
        text = reply if "benchmark" in facts else "New verified data is in. The cause is unknown."
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=text))])
    return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))


def test_benchmark_alert_explanation_uses_only_computed_numbers(store, monkeypatch):
    store.update_preferences({"enabled": True, "drop_pct": 50, "benchmark_enabled": True, "benchmark_drop_pct": 10})
    monkeypatch.setattr(m, "client", _ai("The market benchmark is 10.91% below its 30-day high. The cause is unknown."))
    r = http().get("/api/alerts")
    assert r.status_code == 200
    assert "10.91%" in next(a for a in r.get_json()["alerts"] if a["type"] == "benchmark_fall")["explanation"]


def test_benchmark_alert_blocks_invented_numbers_and_stops_without_ai(store, monkeypatch):
    store.update_preferences({"enabled": True, "drop_pct": 50, "benchmark_enabled": True, "benchmark_drop_pct": 10})
    monkeypatch.setattr(m, "client", _ai("The market fell 25% and will recover."))
    assert http().get("/api/alerts").status_code == 503
    store.update_preferences({"enabled": True, "drop_pct": 50, "benchmark_enabled": True, "benchmark_drop_pct": 10,
                              "cooldown_hours": 1})
    store._save({**store._load(), "sent": {}})
    monkeypatch.setattr(m, "client", None)
    r = http().get("/api/alerts")
    assert r.status_code == 503 and r.get_json()["ai_unavailable"]
