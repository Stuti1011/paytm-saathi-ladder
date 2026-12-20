"""Run: python -m pytest -q
There is no offline mode: Saathi needs the AI. These tests use a FAKE OpenAI client that behaves like the
model (classifies lines, runs the chat, writes messages). They check that code does the arithmetic, that
AI output is validated, and that the product STOPS when the AI is missing or unsafe.
Live AI is not exercised here: run the app once with a real OPENAI_API_KEY before the demo."""
import csv
import io
import json
import os
import types

os.environ["OPENAI_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""
import pytest  # noqa: E402

import app as m  # noqa: E402
import market_data as md  # noqa: E402
import scenario_engine as se  # noqa: E402
import signals as sigs  # noqa: E402

KEYS = [("SAL", "salary", "Salary"), ("RENT", "rent", "Rent"), ("किराया", "rent", "Rent"), ("LOAN", "emi", "Home Loan EMI"),
        ("RECHARGE", "telecom", "Mobile"), ("FIBERNET", "utilities", "Broadband"), ("BESCOM", "utilities", "Electricity"),
        ("BIGBASKET", "groceries", "Groceries"), ("DMART", "groceries", "Groceries"), ("KIRANA", "groceries", "Groceries"),
        ("RELIANCE", "groceries", "Groceries"), ("SWIGGY", "food_delivery", "Food delivery"), ("ZOMATO", "food_delivery", "Food delivery"),
        ("UBER", "transport", "Travel"), ("PETROL", "transport", "Travel"), ("OLA", "transport", "Travel"),
        ("AMAZON", "shopping", "Shopping"), ("FLIPKART", "shopping", "Shopping"), ("MYNTRA", "shopping", "Shopping"),
        ("FD MATURITY", "fd_maturity", "FD maturity"), ("FD MAT", "fd_maturity", "FD maturity")]


def fake_model(system, messages):
    """Plays the role of the OpenAI-compatible model."""
    if "classify" in system.lower():
        out = []
        for it in json.loads(messages[0]["content"]):
            cat, label = "transfer", "Person transfer"
            for k, c, l in KEYS:
                if k in it["d"].upper() or k in it["d"]:
                    cat, label = c, l
                    break
            out.append({"i": it["i"], "cat": cat, "label": label})
        return json.dumps(out, ensure_ascii=False)
    if "PROFILE_JSON" in system:
        users = [x["content"] for x in messages if x["role"] == "user"]
        last = users[-1].lower()
        if "year" in last or "साल" in last:
            yrs = 1 if "1 year" in last else 5
            return f'Thanks, here is your ladder.\nPROFILE_JSON: {{"comfort": 2, "goal": "goal", "goal_years": {yrs}}}'
        return "What would you do if Rs 10,000 showed as Rs 9,200?"
    return "Your money looks steady. This is only on paper, and your goal is years away."


class Fake:
    def __init__(self, fn=fake_model):
        self.fn = fn
        self.chat = types.SimpleNamespace(completions=self)

    def create(self, **kw):
        msgs = kw["messages"]
        system = next((x["content"] for x in msgs if x["role"] == "system"), "")
        rest = [x for x in msgs if x["role"] != "system"]
        text = self.fn(system, rest)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=text))])


@pytest.fixture
def ai(monkeypatch):
    monkeypatch.setattr(m, "client", Fake())


def http():
    return m.app.test_client()


def sample_rows():
    return m.parse_csv(open(m.SAMPLE, encoding="utf-8").read())


# ---------------------------------------------------------------- no AI = no product
def test_status_and_everything_stops_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    c = http()
    assert c.get("/api/status").get_json()["ai"] is False
    assert c.post("/api/analyze", data={"lang": "en"}).status_code == 503
    assert c.post("/api/chat", json={"messages": [], "lang": "en"}).status_code == 503
    g = c.post("/api/guard", json={"profile": {"comfort": 1}, "dip_pct": 10, "signals": {"redeem_started": True}})
    assert g.status_code == 503


def test_ai_call_failure_stops_product(monkeypatch):
    def boom(system, messages):
        raise RuntimeError("network down")
    monkeypatch.setattr(m, "client", Fake(boom))
    assert http().post("/api/analyze", data={"lang": "en"}).status_code == 503


def test_garbage_classification_stops_product(monkeypatch):
    monkeypatch.setattr(m, "client", Fake(lambda s, msgs: "sorry, I cannot do that" if "classify" in s.lower() else "ok"))
    assert http().post("/api/analyze", data={"lang": "en"}).status_code == 503


# ---------------------------------------------------------------- AI reads, code adds up
def test_sample_analysis_numbers(ai):
    j = http().post("/api/analyze", data={"lang": "en"}).get_json()
    a = j["analysis"]
    assert j["mode"] == "ai" and a["avg_income"] == 75000 and a["salary_day"] == 1
    assert abs(a["buffer"] - 3 * a["essential_monthly"]) <= 3 and a["idle"] > 0 and a["cushion_ok"]
    assert a["understood"] and all({"raw", "label", "cat"} <= set(u) for u in a["understood"])
    assert any(f["name"] == "Rent" for f in a["fixed"])


def test_amounts_come_from_the_file_not_the_ai(ai):
    rows = sample_rows()
    spent = sum(-r["amount"] for r in rows if r["amount"] < 0) / 3
    a = http().post("/api/analyze", data={"lang": "en"}).get_json()["analysis"]
    assert abs(a["avg_outflow"] - spent) <= 1


def test_unknown_ai_category_becomes_other(monkeypatch):
    def odd(system, messages):
        if "classify" in system.lower():
            return json.dumps([{"i": it["i"], "cat": "crypto", "label": "x" * 80} for it in json.loads(messages[0]["content"])])
        return "ok"
    monkeypatch.setattr(m, "client", Fake(odd))
    cls = m.classify_transactions(["A", "B"])
    assert cls["A"]["cat"] == "other" and len(cls["A"]["label"]) <= 30


def test_statement_without_salary_is_rejected(ai):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "description", "amount", "balance"])
    w.writerow(["2026-09-02", "UPI/1/SWIGGY/ybl", "-300", "1000"])
    r = http().post("/api/analyze", data={"lang": "en", "file": (io.BytesIO(buf.getvalue().encode()), "x.csv")})
    assert r.status_code == 400


def test_low_balance_means_no_idle_cash(ai):
    rows = sample_rows()
    cls = m.classify_transactions([r["desc"] for r in rows])
    for r in rows:
        r["balance"] = r["balance"] - 150000
    a = m.analyze_rows(rows, cls)
    assert a["idle"] == 0 and a["cushion_ok"] is False


# ---------------------------------------------------------------- guardrail
def test_guardrail_blocks_unsafe_text(monkeypatch):
    monkeypatch.setattr(m, "client", Fake(lambda s, msgs: "Returns are guaranteed, buy now!"))
    r = http().post("/api/guard", json={"profile": {"comfort": 1}, "dip_pct": 10, "invested": 6000, "rung": 1,
                                       "signals": {"redeem_started": True}})
    assert r.status_code == 503
    assert not m.safe_text("Invest in Nippon fund") and not m.safe_text("गारंटी वाला रिटर्न") and m.safe_text("It is only on paper.")


def test_guard_levels_and_calm_needs_no_ai(ai):
    c, base = http(), {"profile": {"comfort": 1, "goal": "x", "goal_years": 5}, "invested": 6000, "rung": 2}
    calm = c.post("/api/guard", json={**base, "dip_pct": 3}).get_json()
    watch = c.post("/api/guard", json={**base, "dip_pct": 10}).get_json()
    high = c.post("/api/guard", json={**base, "dip_pct": 10, "signals": {"opens_today": 5, "redeem_started": True}}).get_json()
    assert (calm["risk"], watch["risk"], high["risk"]) == ("calm", "watch", "high")
    assert calm["actions"] == [] and calm["message"] is None and "pause" in high["actions"] and high["message"]


def test_guard_loss_math_hindi(ai):
    g = http().post("/api/guard", json={"profile": {"comfort": 3}, "invested": 10000, "rung": 2, "dip_pct": 10, "lang": "hi",
                                        "signals": {"redeem_started": True}}).get_json()
    assert g["loss"] == 350 and g["after"] == 9650 and any("बाजार" in r for r in g["reasons"])


# ---------------------------------------------------------------- chat
def test_chat_profile_is_clamped(monkeypatch):
    monkeypatch.setattr(m, "client", Fake(lambda s, msgs: 'Done.\nPROFILE_JSON: {"comfort": 9, "goal": "' + "g" * 200 + '", "goal_years": 999}'))
    p = http().post("/api/chat", json={"messages": [{"role": "user", "content": "x"}], "lang": "en"}).get_json()["profile"]
    assert p["comfort"] == 5 and p["goal_years"] == 40 and len(p["goal"]) == 60


def test_chat_turn_cap_forces_profile(monkeypatch):
    seen = {}
    def f(system, messages):
        seen["force"] = "Ask nothing more" in system
        return "Thanks.\nPROFILE_JSON: {\"comfort\": 2, \"goal\": \"g\", \"goal_years\": 5}" if seen["force"] else "Another question?"
    monkeypatch.setattr(m, "client", Fake(f))
    msgs = [{"role": "assistant", "content": "q"}, {"role": "user", "content": "a"}] * 3
    r = http().post("/api/chat", json={"messages": msgs, "lang": "en"}).get_json()
    assert seen["force"] and r["profile"]["goal_years"] == 5


def test_chat_without_profile_after_cap_stops(monkeypatch):
    monkeypatch.setattr(m, "client", Fake(lambda s, msgs: "More questions?"))
    msgs = [{"role": "assistant", "content": "q"}, {"role": "user", "content": "a"}] * 3
    assert http().post("/api/chat", json={"messages": msgs, "lang": "en"}).status_code == 503


# ---------------------------------------------------------------- plan rules
def test_plan_is_graduated_and_capped():
    p = http().post("/api/plan", json={"profile": {"comfort": 1, "monthly_surplus": 20000}}).get_json()
    sips = [r["sip"] for r in p["rungs"]]
    assert sips == sorted(sips) and p["start_sip"] == 500 and p["hold"] is None
    assert [r["exposure"] for r in p["rungs"]] == [0.05, 0.16, 0.35]
    assert http().post("/api/plan", json={"profile": {"comfort": 5, "monthly_surplus": 0}}).get_json()["start_sip"] == 100


def test_short_goal_is_held_in_both_languages():
    for lang, word in (("en", "FD"), ("hi", "FD")):
        p = http().post("/api/plan", json={"profile": {"comfort": 2, "goal_years": 1}, "lang": lang}).get_json()
        assert p["hold"] == "short_goal" and p["rungs"] == [] and word in p["message"]
    assert http().post("/api/plan", json={"profile": {"goal_years": 3}}).get_json()["hold"] is None


def test_no_safety_fund_is_held():
    assert http().post("/api/plan", json={"profile": {"goal_years": 5, "idle": 0}}).get_json()["hold"] == "no_cushion"


def test_plan_hindi_labels_and_bad_profile():
    c = http()
    p = c.post("/api/plan", json={"profile": {"comfort": 2}, "lang": "hi"}).get_json()
    assert "सीढ़ी" in p["rungs"][0]["name"] and all(p["labels"].values())
    assert c.post("/api/plan", json={"profile": {"comfort": None, "monthly_surplus": "x"}}).status_code == 200


def test_autosip_is_a_labelled_mock():
    j = http().post("/api/autosip", json={"amount": 500, "salary_day": 1}).get_json()
    assert j["mock"] and j["day"] == 2 and j["mandate_id"].startswith("DEMO-")


# ---------------------------------------------------------------- market data (F2)
def test_market_data_endpoint_returns_category_labels_and_sample_backup(monkeypatch, tmp_path):
    monkeypatch.setattr(md, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(md, "_provider_fetch", lambda code, timeout=10: (_ for _ in ()).throw(md.MarketDataError("offline")))
    r = http().get("/api/market-data")
    j = r.get_json()
    assert r.status_code == 200
    assert j["nav_update_notice"]
    assert {"Low-volatility", "Balanced / hybrid", "Broad index fund"} <= set(j["categories"])
    assert all(item["category"] in j["categories"] for item in j["items"])
    assert all("provider_scheme_name" not in item for item in j["items"])


def test_market_data_cache_uses_10_minute_ttl_and_validates_history(monkeypatch, tmp_path):
    monkeypatch.setattr(md, "CACHE_DIR", tmp_path)
    code = "119551"
    payload = {
        "scheme_code": code,
        "category": md.category_for_scheme(code),
        "history": [{"date": "01-10-2025", "nav": 24.12}],
        "fetched_at": md.datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "source": "MFAPI",
    }
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / f"nav_{code}.json").write_text(json.dumps(payload), encoding="utf-8")
    result = md.get_nav_history(code, cache_ttl=600)
    assert result["cache_status"] == "fresh"
    assert result["history"][0]["nav"] == 24.12
    assert md.CACHE_TTL_SECONDS == 600


def test_market_data_category_mapping_is_limited_and_unknown_is_rejected():
    assert md.category_for_scheme("119551") == "Low-volatility"
    assert md.category_for_scheme("120503") == "Balanced / hybrid"
    assert md.category_for_scheme("118834") == "Broad index fund"
    with pytest.raises(md.MarketDataError):
        md.category_for_scheme("unknown")


# ---------------------------------------------------------------- time machine (F3)
def replay_history(monkeypatch):
    monkeypatch.setattr(se, "get_nav_history", lambda code: {
        "source": "MFAPI",
        "cache_status": "live",
        "fetched_at": "2026-01-01T00:00:00Z",
        "history": [
            {"date": "01-01-2020", "nav": "100"},
            {"date": "01-02-2020", "nav": "50"},
            {"date": "01-03-2020", "nav": "40"},
            {"date": "01-04-2020", "nav": "80"},
        ],
    })


def test_sip_replay_has_three_code_computed_lines(monkeypatch):
    replay_history(monkeypatch)
    r = se.replay_sip(100, None, "covid_2020")
    assert [line["name"] for line in r["lines"]] == ["Keep investing", "Pause during the fall", "Sell at the bottom"]
    assert r["dip_date"] == "2020-03-01"
    assert r["lines"][0]["final_value"] == 460
    assert r["lines"][1]["contributed"] == 100
    assert r["lines"][2]["final_value"] == 80


def test_simulate_route_writes_story_from_computed_numbers(ai, monkeypatch):
    replay_history(monkeypatch)
    r = http().post("/api/simulate", json={"sip_amount": 100, "scenario": "covid_2020", "lang": "en"})
    j = r.get_json()
    assert r.status_code == 200
    assert j["mode"] == "ai" and j["label"].startswith("Replay")
    assert len(j["lines"]) == 3 and j["story"]


def test_simulate_stops_without_ai(monkeypatch):
    replay_history(monkeypatch)
    monkeypatch.setattr(m, "client", None)
    r = http().post("/api/simulate", json={"sip_amount": 100, "scenario": "covid_2020"})
    assert r.status_code == 503


def test_simulate_blocks_unsafe_ai_story(monkeypatch):
    replay_history(monkeypatch)
    monkeypatch.setattr(m, "client", Fake(lambda s, msgs: "Guaranteed returns, buy now"))
    r = http().post("/api/simulate", json={"sip_amount": 100, "scenario": "covid_2020"})
    assert r.status_code == 503


def test_simulate_rejects_unknown_scenario():
    r = http().post("/api/simulate", json={"sip_amount": 500, "scenario": "made_up"})
    assert r.status_code == 400


# ---------------------------------------------------------------- play the dip (F5)
def test_decision_choices_match_code_computed_outcomes(monkeypatch):
    replay_history(monkeypatch)
    replay = se.replay_sip(100, None, "covid_2020")
    for choice, name in (
        ("hold", "Keep investing"),
        ("pause", "Pause during the fall"),
        ("sell", "Sell at the bottom"),
    ):
        result = se.calculate_decision(100, None, "covid_2020", choice)
        expected = next(line for line in replay["lines"] if line["name"] == name)
        assert result["outcome"]["final_value"] == expected["final_value"]


def test_decision_route_is_ai_required_and_saves_choice(ai, monkeypatch):
    replay_history(monkeypatch)
    before = len(se.BEHAVIOUR_CHOICES)
    r = http().post("/api/decision", json={
        "sip_amount": 100,
        "scenario": "covid_2020",
        "choice": "hold",
        "lang": "en",
    })
    j = r.get_json()
    assert r.status_code == 200
    assert j["mode"] == "ai" and j["reaction"]
    assert len(se.BEHAVIOUR_CHOICES) == before + 1
    assert se.BEHAVIOUR_CHOICES[-1]["choice"] == "hold"


def test_decision_rejects_bad_choice_and_blocks_unsafe_ai(monkeypatch):
    replay_history(monkeypatch)
    r = http().post("/api/decision", json={"sip_amount": 100, "scenario": "covid_2020", "choice": "maybe"})
    assert r.status_code == 400
    monkeypatch.setattr(m, "client", Fake(lambda s, msgs: "Guaranteed, buy now"))
    r = http().post("/api/decision", json={"sip_amount": 100, "scenario": "covid_2020", "choice": "sell"})
    assert r.status_code == 503


# ---------------------------------------------------------------- practice SIP (F12)
def test_practice_unlock_logic(monkeypatch):
    replay_history(monkeypatch)
    hold = se.practice_sip(100, ["hold", "hold", "hold"], "covid_2020")
    sell = se.practice_sip(100, ["sell", "sell", "sell"], "covid_2020")
    incomplete = se.practice_sip(100, [], "covid_2020")
    assert hold["completed"] and hold["calm_score"] == 100
    assert hold["rung1_unlocked"] and hold["calm_streak"] >= 1
    assert sell["completed"] and sell["calm_score"] == 0
    assert not sell["rung1_unlocked"]
    assert not incomplete["completed"] and not incomplete["rung1_unlocked"]


def test_practice_route_requires_ai_and_returns_summary(ai, monkeypatch):
    replay_history(monkeypatch)
    r = http().post("/api/practice", json={
        "sip_amount": 100,
        "scenario": "covid_2020",
        "decisions": ["hold", "hold", "hold"],
        "lang": "en",
    })
    j = r.get_json()
    assert r.status_code == 200
    assert j["mode"] == "ai" and j["summary"]
    assert j["completed"]


def test_practice_stops_without_ai(monkeypatch):
    replay_history(monkeypatch)
    monkeypatch.setattr(m, "client", None)
    r = http().post("/api/practice", json={
        "sip_amount": 100,
        "scenario": "covid_2020",
        "decisions": ["hold", "hold", "hold"],
    })
    assert r.status_code == 503


# ---------------------------------------------------------------- FD maturity (F10)
def test_fd_maturity_split_is_code_computed_and_capped(ai):
    rows = m.parse_csv(open(m.SAMPLE, encoding="utf-8").read())
    cls = m.classify_transactions([r["desc"] for r in rows])
    split = m.fd_maturity_split(rows, cls)
    assert split is not None
    assert split["maturity_amount"] == 100000
    assert split["rung1_amount"] + split["fd_amount"] == 100000
    assert split["rung1_amount"] <= split["safe_ceiling"]
    assert split["rung1_amount"] <= 10000


def test_fd_moment_requires_separate_consent():
    r = http().post("/api/moment", json={"consent": False, "lang": "en"})
    j = r.get_json()
    assert r.status_code == 200
    assert j["consent"] is False and j["detected"] is False
    assert j["message"] is None


def test_fd_moment_route_requires_ai(ai):
    r = http().post("/api/moment", json={"consent": True, "lang": "en"})
    j = r.get_json()
    assert r.status_code == 200
    assert j["detected"] is True and j["mode"] == "ai"
    assert j["split"]["rung1_amount"] + j["split"]["fd_amount"] == 100000


def test_fd_moment_stops_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    r = http().post("/api/moment", json={"consent": True, "lang": "en"})
    assert r.status_code == 503


# ---------------------------------------------------------------- behaviour profile (F11)
def test_behaviour_comfort_score_is_clamped_and_evidence_is_real(ai):
    assert sigs.clamp_comfort(9) == 5
    assert sigs.clamp_comfort(-2) == 1
    rows = sample_rows()
    cls = m.classify_transactions([r["desc"] for r in rows])
    analysis = m.analyze_rows(rows, cls)
    evidence = sigs.extract_signals(rows, cls, analysis, {"redeem_started": True})
    assert len(evidence) <= 2
    assert evidence and all(isinstance(line, str) for line in evidence)


def test_signals_route_clamps_score_and_requires_ai(ai, monkeypatch):
    def f(system, messages):
        if "behaviour" in system.lower() or "evidence" in system.lower():
            return 'Evidence.\nPROFILE_SCORE: {"comfort": 99, "evidence": ["No clear behaviour event was recorded."]}'
        return fake_model(system, messages)
    monkeypatch.setattr(m, "client", Fake(f))
    r = http().post("/api/signals", json={"goal": "goal", "goal_years": 5, "lang": "en"})
    j = r.get_json()
    assert r.status_code == 200
    assert j["comfort"] == 5
    assert j["evidence"]


def test_signals_route_stops_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    r = http().post("/api/signals", json={"goal": "goal", "goal_years": 5})
    assert r.status_code == 503
