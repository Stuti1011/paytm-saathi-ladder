"""F8 Spending Mirror and F9 Weekly Check-in. Run: python -m pytest -q
A fake AI classifies the sample's lines by keyword (including the new lifestyle categories) and writes notes.
Expected totals are worked out here straight from the CSV file, independently of spend.py."""
import csv
import io
import json
import re
import statistics
import types
from collections import defaultdict
from datetime import date, timedelta

import pytest

import app as m
import goal_tracker as gt
import spend

KEYS = [("SAL", "salary"), ("RENT", "rent"), ("किराया", "rent"), ("LOAN", "emi"), ("RECHARGE", "telecom"),
        ("FIBERNET", "utilities"), ("BESCOM", "utilities"), ("BIGBASKET", "groceries"), ("DMART", "groceries"),
        ("KIRANA", "groceries"), ("RELIANCE", "groceries"), ("SWIGGY", "food_delivery"), ("ZOMATO", "food_delivery"),
        ("UBER", "transport"), ("PETROL", "transport"), ("OLA CABS", "transport"), ("AMAZON", "shopping"),
        ("FLIPKART", "shopping"), ("MYNTRA", "shopping"), ("BARBEQUE", "dining_out"), ("HALDIRAMS", "dining_out"),
        ("ढाबा", "dining_out"), ("CAFE", "dining_out"), ("SOCIAL BAR", "dining_out"), ("TITAN", "luxury_goods"),
        ("TANISHQ", "luxury_goods"), ("ज्वैलर्स", "luxury_goods"), ("HIDESIGN", "luxury_goods"), ("ENFIELD", "vehicle"),
        ("DETAILING", "vehicle"), ("गाड़ी", "vehicle"), ("DREAM11", "speculative_transfer"), ("RUMMY", "speculative_transfer"),
        ("WAZIRX", "speculative_transfer"), ("CROMA", "gadgets")]
NOW = date(2026, 12, 20)


def cat_of(desc):
    return next((c for k, c in KEYS if k in desc.upper() or k in desc), "transfer")


def make_model(note=None, calls=None):
    def model(system, msgs):
        if "classify" in system.lower():
            if calls is not None:
                calls.append(1)
            return json.dumps([{"i": it["i"], "cat": cat_of(it["d"]), "label": it["d"][:20]} for it in json.loads(msgs[0]["content"])],
                              ensure_ascii=False)
        if note:
            return note(system, msgs[0]["content"])
        return "Your money looks steady."
    return model


def fake_client(fn):
    def create(**kw):
        ms = kw["messages"]
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=fn(ms[0]["content"], ms[1:])))])
    return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))


def rows():
    return list(csv.DictReader(open(m.SAMPLE, encoding="utf-8")))


def expected_mirror():
    tot, months = defaultdict(float), {r["date"][:7] for r in rows()}
    for r in rows():
        c, a = cat_of(r["description"]), float(r["amount"])
        if a < 0 and c in spend.DISCRETIONARY:
            tot[c] += -a
    return tot, len(months)


def good_style(system, user):
    hit = re.search(r"frees Rs ([\d,]+) a month", user)
    if not hit:                                   # another AI step (for example the analysis explanation)
        return "Your money looks steady."
    add = hit.group(1)
    return f"STYLE: Weekend spender\nNOTE: Eating out and treats stand out. If you trim it by 25%, you add Rs {add} a month to your goal."


@pytest.fixture(autouse=True)
def fixed(monkeypatch, tmp_path):
    monkeypatch.setattr(gt, "today", lambda: NOW)
    monkeypatch.setattr(gt, "STORE", gt.GoalStore(str(tmp_path / "goals.json")))


def c():
    return m.app.test_client()


# ---------------------------------------------------------------- categories and sample data
def test_new_categories_and_sample_rows():
    assert {"luxury_goods", "vehicle", "dining_out", "gadgets", "speculative_transfer"} <= set(m.CATS)
    for c_ in ("luxury_goods", "vehicle", "dining_out", "gadgets", "speculative_transfer"):
        assert c_ in m.CLASSIFY_SYSTEM
    descs = [r["description"] for r in rows()]
    for c_ in ("luxury_goods", "vehicle", "dining_out", "gadgets", "speculative_transfer"):
        assert any(cat_of(d) == c_ for d in descs), c_
    assert any(re.search("[\u0900-\u097F]", d) and cat_of(d) in spend.DISCRETIONARY for d in descs)   # Hindi rows too
    assert not set(spend.DISCRETIONARY) & m.ESSENTIAL


# ---------------------------------------------------------------- F8: consent and code totals
def test_mirror_needs_its_own_consent(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(make_model(good_style)))
    for body in ({}, {"consent": "false"}, {"consent": "0"}):
        r = c().post("/api/mirror", json=body)
        assert r.status_code == 403 and r.get_json()["consent_required"]


def test_mirror_totals_come_from_the_file(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(make_model(good_style)))
    j = c().post("/api/mirror", json={"consent": True, "lang": "en"}).get_json()
    tot, n = expected_mirror()
    assert {x["cat"]: x["total"] for x in j["categories"]} == {k: round(v) for k, v in tot.items()}
    assert all(x["monthly"] == round(tot[x["cat"]] / n) for x in j["categories"])
    assert all(sum(b["amount"] for b in x["by_month"]) - x["total"] in (-2, -1, 0, 1, 2) for x in j["categories"])
    top = sorted(tot, key=lambda k: -tot[k])[:3]
    assert j["top"] == top and j["source"] == "sample"
    top_monthly = sum(round(tot[k] / n) for k in top)
    assert j["freeable"] == {"low_pct": 20, "high_pct": 30, "low": round(top_monthly * .2), "high": round(top_monthly * .3)}
    assert {x["cat"] for x in j["categories"]} <= set(spend.DISCRETIONARY)       # essentials are never freeable
    assert j["style"] == "Weekend spender" and "If you trim" in j["note"] and j["note_trim"]["pct"] == 25


def test_weekend_share():
    cls = {r["description"]: {"cat": cat_of(r["description"])} for r in rows()}
    parsed = m.parse_csv(open(m.SAMPLE, encoding="utf-8").read())
    mm = spend.mirror(parsed, cls)
    disc = [(r["date"], -r["amount"]) for r in parsed if r["amount"] < 0 and cat_of(r["desc"]) in spend.DISCRETIONARY]
    assert mm["weekend_share_pct"] == round(sum(a for d, a in disc if d.weekday() >= 5) / sum(a for _, a in disc) * 100)


def test_mirror_links_to_a_goal(monkeypatch):
    seen = {}
    def note(system, user):
        seen["user"], seen["system"] = user, system
        return good_style(system, user)
    monkeypatch.setattr(m, "client", fake_client(make_model(note)))
    gid = c().post("/api/goals", json={"name": "Goa trip", "type": "vacation", "target": 60000, "saved": 10000,
                                       "target_date": "2027-12-20", "monthly": 2000}).get_json()["id"]
    j = c().post("/api/mirror", json={"consent": True, "goal_id": gid}).get_json()
    fx = j["goal_effect"]
    assert fx["name"] == "Goa trip" and fx["extra"] == j["note_trim"]["amount"] and fx["months_sooner"] >= 1
    assert "'Goa trip' goal" in seen["system"] and f"{fx['months_sooner']} months sooner" in seen["user"]


def test_trim_effect_slider_is_code_only(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    gid = c().post("/api/goals", json={"name": "Bike", "type": "vehicle", "target": 90000, "saved": 0,
                                       "target_date": "2028-12-20", "monthly": 2000}).get_json()["id"]
    a = c().post("/api/goals/trim-effect", json={"goal_id": gid, "extra": 0}).get_json()
    b = c().post("/api/goals/trim-effect", json={"goal_id": gid, "extra": 1500}).get_json()
    assert a["months_sooner"] == 0 and b["months_sooner"] > 0 and b["months_with_trim"] < a["months_now"]
    assert c().post("/api/goals/trim-effect", json={"goal_id": gid, "extra": "x"}).status_code == 400
    assert c().post("/api/goals/trim-effect", json={"goal_id": "nope", "extra": 1}).status_code == 404


# ---------------------------------------------------------------- F8: the AI only names and explains
def test_mirror_stops_without_ai(monkeypatch):
    monkeypatch.setattr(m, "client", None)
    assert c().post("/api/mirror", json={"consent": True}).status_code == 503


@pytest.mark.parametrize("reply", [
    "You are a weekend spender who should trim dining.",                          # not the two-line format
    "STYLE: Big spender 2026\nNOTE: Trim it.",                                    # a number in the style
    "STYLE: Weekend spender\nNOTE: If you trim it, you add Rs 9,999 a month.",    # an invented number
    "STYLE: Weekend spender\nNOTE: Put it in a guaranteed fund instead.",         # unsafe wording
])
def test_bad_mirror_replies_are_blocked(monkeypatch, reply):
    monkeypatch.setattr(m, "client", fake_client(make_model(lambda s, u: reply)))
    assert c().post("/api/mirror", json={"consent": True}).status_code == 503


def test_last_analysed_statement_is_reused_without_a_second_classification(monkeypatch):
    calls = []
    monkeypatch.setattr(m, "client", fake_client(make_model(good_style, calls)))
    assert c().post("/api/analyze", data={"lang": "en"}).status_code == 200
    j = c().post("/api/mirror", json={"consent": True}).get_json()
    assert j["source"] == "last_analysed" and len(calls) == 2          # sample = 2 chunks, classified once in total


def test_uploaded_statement(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(make_model(good_style)))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "description", "amount", "balance"])
    w.writerow(["2026-11-01", "NEFT SAL NOV", "50000", "60000"])
    w.writerow(["2026-11-07", "UPI/1/BARBEQUE NATION/ybl", "-2000", "58000"])
    w.writerow(["2026-11-08", "UPI/2/TITAN WATCH/ybl", "-8000", "50000"])
    r = c().post("/api/mirror", data={"consent": "on", "file": (io.BytesIO(buf.getvalue().encode()), "s.csv")})
    j = r.get_json()
    assert r.status_code == 200 and j["source"] == "uploaded" and j["top"] == ["luxury_goods", "dining_out"]
    assert j["weekend_share_pct"] == 100 and j["freeable"]["high"] == 3000


# ---------------------------------------------------------------- F9: weekly facts by code, note by AI
def test_weekly_facts_from_the_file(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(make_model(lambda s, u: "A calm week.\nEating out stood out.\nSkip one and save.")))
    j = c().get("/api/weekly?consent=1&lang=en").get_json()
    parsed = m.parse_csv(open(m.SAMPLE, encoding="utf-8").read())
    end = parsed[-1]["date"]
    start = end - timedelta(days=6)
    every = [(r["date"], -r["amount"], cat_of(r["desc"])) for r in parsed if r["amount"] < 0 and cat_of(r["desc"]) in spend.EVERYDAY]
    week = sum(a for d, a, _ in every if d >= start)
    prior = sum(a for d, a, _ in every if d < start)
    usual = round(prior / (start - parsed[0]["date"]).days * 7)
    assert (j["week_start"], j["week_end"]) == (start.isoformat(), end.isoformat())
    assert j["spent"] == round(week) and j["usual"] == usual and j["diff"] == round(week - usual)
    a = j["action"]
    assert a["cat"] in spend.DISCRETIONARY and a["amount"] % 50 == 0
    week_counts = {}
    for d, _, c_ in every:
        if d >= start and c_ in spend.DISCRETIONARY:
            week_counts[c_] = week_counts.get(c_, 0) + 1
    assert week_counts[a["cat"]] == max(week_counts.values())          # the most frequent habit, not the biggest bill
    tickets = [x for _, x, c_ in every if c_ == a["cat"]]
    assert a["amount"] == max(50, int(round(statistics.median(tickets) / 50) * 50))
    assert j["note"].count("\n") == 2


def test_weekly_with_a_goal_and_the_prompt_numbers(monkeypatch):
    seen = {}
    def note(s, u):
        seen["u"] = u
        amt = re.search(r"add Rs ([\d,]+) to", u).group(1)
        return f"Good week.\nTravel stood out.\nSkip one and add Rs {amt} to your goal."
    monkeypatch.setattr(m, "client", fake_client(make_model(note)))
    gid = c().post("/api/goals", json={"name": "Goa trip", "type": "vacation", "target": 60000, "saved": 10000,
                                       "target_date": "2027-12-20", "monthly": 2000}).get_json()["id"]
    j = c().post("/api/weekly", json={"consent": True, "goal_id": gid}).get_json()
    g = j["goal"]
    assert g["completion_pct"] == 16.7 and g["completion_with_action_pct"] == round((10000 + j["action"]["amount"]) / 60000 * 100, 1)
    assert "'Goa trip' goal" in seen["u"]


def test_weekly_needs_consent_and_ai(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(make_model()))
    assert c().get("/api/weekly").status_code == 403
    monkeypatch.setattr(m, "client", None)
    assert c().get("/api/weekly?consent=1").status_code == 503


def test_weekly_invented_number_is_blocked(monkeypatch):
    monkeypatch.setattr(m, "client", fake_client(make_model(lambda s, u: "Week done.\nYou spent Rs 12,34,567.\nSave more.")))
    assert c().get("/api/weekly?consent=1").status_code == 503
