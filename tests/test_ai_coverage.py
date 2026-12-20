"""Closes the gaps in two README checks: "every new AI feature has a no-AI-means-it-stops test" and
"unsafe AI text (guarantees, fund names, buy/sell) is blocked", for features whose own tests covered only one
of the two. Run: python -m pytest -q"""
import pytest

import app as m
import market_alerts as ma
import test_app as ta

UNSAFE = "Guaranteed returns with no risk. Buy now."


def unsafe_model(system, messages):
    """Classifies like the normal fake model (so analysis works), but every message it writes is unsafe."""
    if "classify" in system.lower():
        return ta.fake_model(system, messages)
    return UNSAFE


@pytest.fixture
def unsafe(monkeypatch):
    monkeypatch.setattr(m, "client", ta.Fake(unsafe_model))


@pytest.fixture
def goal_id(monkeypatch, tmp_path):
    monkeypatch.setattr(ma, "STORE", ma.AlertStore(str(tmp_path / "alerts.json")))
    monkeypatch.setattr(m.goals, "STORE", m.goals.GoalStore(str(tmp_path / "goals.json")))
    goal = {"name": "College", "type": "higher_education", "target": 1000000, "saved": 100000,
            "target_date": "2036-12-20", "monthly": 3000}
    return ta.http().post("/api/goals", json=goal).get_json()["id"]


# ---------------------------------------------------------------- F14 goal-impact alerts
def test_goal_impact_stops_without_ai(goal_id, monkeypatch):
    monkeypatch.setattr(m, "client", None)
    first = ta.http().post(f"/api/goals/{goal_id}/impact", json={"rates": {"neutral": 8}})
    assert first.status_code == 200 and "explanation" not in first.get_json()   # nothing changed: no AI needed
    second = ta.http().post(f"/api/goals/{goal_id}/impact", json={"rates": {"neutral": 6}})
    assert second.status_code == 503 and second.get_json()["ai_unavailable"]


def test_goal_impact_blocks_invented_numbers_and_unsafe_text(goal_id, monkeypatch):
    ta.http().post(f"/api/goals/{goal_id}/impact", json={"rates": {"neutral": 8}})
    for reply in ("Your goal will now reach Rs 4,44,444.", UNSAFE):
        monkeypatch.setattr(m, "client", ta.Fake(lambda s, msgs, r=reply: r))
        r = ta.http().post(f"/api/goals/{goal_id}/impact", json={"rates": {"neutral": 5}})
        assert r.status_code == 503


# ---------------------------------------------------------------- unsafe text blocked in each AI feature
def test_fd_moment_blocks_unsafe_offer(unsafe):
    assert ta.http().post("/api/moment", json={"consent": True, "lang": "en"}).status_code == 503


def test_practice_blocks_unsafe_summary(unsafe, monkeypatch):
    ta.replay_history(monkeypatch)
    needed = ta.se.practice_sip(100, [], "covid_2020")["required_decisions"]
    r = ta.http().post("/api/practice", json={"sip_amount": 100, "scenario": "covid_2020",
                                              "decisions": ["hold"] * needed, "lang": "en"})
    assert r.status_code == 503


def test_behaviour_profile_blocks_unsafe_text(unsafe):
    assert ta.http().post("/api/signals", json={"goal": "goal", "goal_years": 5}).status_code == 503


def test_simulator_chat_blocks_unsafe_answer(unsafe):
    r = ta.http().post("/api/saathi/explain-simulation", json={"question": "What if I invest Rs 1,000 a month?"})
    assert r.status_code == 503


def test_analysis_explanation_blocks_unsafe_text(unsafe):
    r = ta.http().post("/api/analyze", data={"use_sample": "1", "lang": "en", "consent": "true"})
    assert r.status_code == 503


# ---------------------------------------------------------------- consent withdrawal
def test_withdrawing_consent_forgets_the_statement_at_once(monkeypatch):
    m.LAST_STATEMENT.set("last", "date,description,amount\n")
    m.CLASSIFY_CACHE.set("k", {"cat": "rent"})
    r = ta.http().post("/api/consent/withdraw")
    assert r.status_code == 200 and r.get_json()["withdrawn"]
    assert m.LAST_STATEMENT.get("last") is None and m.CLASSIFY_CACHE.get("k") is None
