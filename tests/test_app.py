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

KEYS = [("SAL", "salary", "Salary"), ("RENT", "rent", "Rent"), ("किराया", "rent", "Rent"), ("LOAN", "emi", "Home Loan EMI"),
        ("RECHARGE", "telecom", "Mobile"), ("FIBERNET", "utilities", "Broadband"), ("BESCOM", "utilities", "Electricity"),
        ("BIGBASKET", "groceries", "Groceries"), ("DMART", "groceries", "Groceries"), ("KIRANA", "groceries", "Groceries"),
        ("RELIANCE", "groceries", "Groceries"), ("SWIGGY", "food_delivery", "Food delivery"), ("ZOMATO", "food_delivery", "Food delivery"),
        ("UBER", "transport", "Travel"), ("PETROL", "transport", "Travel"), ("OLA", "transport", "Travel"),
        ("AMAZON", "shopping", "Shopping"), ("FLIPKART", "shopping", "Shopping"), ("MYNTRA", "shopping", "Shopping")]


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
