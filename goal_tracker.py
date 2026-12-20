"""F6. Personal Goal Tracker: create, edit and delete goals; code computes progress, projections and options.

Rules:
  - Only the user's inputs are stored. Every projection is recomputed on every read, so a change in the
    assumed rates (or, once F2 exists, market data) changes it at once.
  - Equity is not assumed for every goal. An emergency fund, or any goal less than 3 years away, is
    projected as SAVINGS (FD, RD or liquid savings at an assumed rate), never on market paths. Same 3-year
    line as the ladder's hold rule in app.py (MIN_GOAL_YEARS).
  - Longer goals get the F4 positive, neutral and negative paths. Neutral is the headline figure.
  - Big goals get honest options: more time, a higher monthly amount, or a smaller first goal (a down payment).
  - The AI only explains; it sees computed numbers and may quote nothing else (checked in app._explain).

Storage: a JSON file (GOALS_FILE, default data/goals.json), single user, as in the rest of the prototype.
"""
import calendar
import json
import math
import os
import threading
import uuid
from datetime import date, datetime, timezone

from flask import Blueprint, jsonify, request

import investment_simulator as sim
import scenario_engine as scen

TYPES = ("vacation", "vehicle", "higher_education", "house", "emergency", "long_term_wealth", "custom")
MIN_MARKET_MONTHS = 36                 # = app.MIN_GOAL_YEARS * 12
SAVINGS_RATE_PCT = 6.0                 # assumed yearly rate for FD / RD / liquid savings (an assumption, editable)
MAX_GOALS = 20
MAX_MONTHS = sim.MAX_MONTHS
DOWN_PAYMENT_SHARE = 0.20
BIG_PURCHASE = ("house", "vehicle")
FIELDS = ("name", "type", "target", "saved", "target_date", "monthly", "comfort")


def today():
    return date.today()


# ------------------------------------------------------------------ dates
def months_between(start, end):
    """Whole months from start to end (end on an earlier day of the month does not count the last month)."""
    return (end.year - start.year) * 12 + end.month - start.month - (1 if end.day < start.day else 0)


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


# ------------------------------------------------------------------ validation
def clean_goal(d, existing=None):
    """Validate a create (existing=None) or a partial update. Returns the stored fields. Raises ValueError."""
    if not isinstance(d, dict):
        raise ValueError("Send the goal as a JSON object.")
    g = {**(existing or {}), **{k: d[k] for k in FIELDS if k in d}}

    name = str(g.get("name") or "").strip()
    if not 1 <= len(name) <= 60:
        raise ValueError("Give the goal a name (up to 60 characters).")
    gtype = g.get("type") or "custom"
    if gtype not in TYPES:
        raise ValueError("type must be one of " + ", ".join(TYPES) + ".")

    target = sim._number(g, "target")
    if target is None or not 0 < target <= sim.MAX_AMOUNT:
        raise ValueError("Enter a target amount above 0.")
    saved = sim._number(g, "saved", 0.0)
    monthly = sim._number(g, "monthly", 0.0)
    for label, v in (("Money saved", saved), ("Monthly amount", monthly)):
        if not 0 <= v <= sim.MAX_AMOUNT:
            raise ValueError(f"{label} must be 0 or more.")

    try:
        when = date.fromisoformat(str(g.get("target_date") or ""))
    except ValueError:
        raise ValueError("Enter the target date as YYYY-MM-DD.")
    if "target_date" in d or existing is None:          # a new date must be ahead; an old one may have passed
        left = months_between(today(), when)
        if left < 1:
            raise ValueError("Pick a target date at least one month from today.")
        if left > MAX_MONTHS:
            raise ValueError("Pick a target date within 40 years.")

    comfort = g.get("comfort")
    if comfort in ("", None):
        comfort = None
    else:
        c = sim._number(g, "comfort")
        if c != int(c) or not 1 <= c <= 5:
            raise ValueError("comfort must be a whole number from 1 to 5.")
        comfort = int(c)
    return {"name": name, "type": gtype, "target": target, "saved": saved, "target_date": when.isoformat(),
            "monthly": monthly, "comfort": comfort}


def parse_rates(src):
    """Assumed rates from query args or a JSON body; same rules as F4, plus the savings rate."""
    src = src or {}
    rates = {}
    for k in scen.KEYS:
        r = sim._number(src, k, scen.DEFAULT_RATES[k])
        if not sim.RATE_MIN_PCT <= r <= sim.RATE_MAX_PCT:
            raise ValueError(f"The {k} rate must be between {sim.RATE_MIN_PCT:g} and {sim.RATE_MAX_PCT:g}.")
        rates[k] = r
    if not rates["negative"] <= rates["neutral"] <= rates["positive"]:
        raise ValueError("Keep the rates in order: negative, then neutral, then positive.")
    s = sim._number(src, "savings", SAVINGS_RATE_PCT)
    if not 0 <= s <= 15:
        raise ValueError("The savings rate must be between 0 and 15.")
    rates["savings"] = s
    return rates


# ------------------------------------------------------------------ the maths
def months_to_reach(target, saved, monthly, rate, limit=MAX_MONTHS):
    """First month at which the value reaches the target at this rate, or None within `limit` months."""
    if saved >= target:
        return 0
    i, v = sim.monthly_rate(rate), saved
    for mth in range(1, limit + 1):
        v = (v + monthly) * (1 + i)
        if v >= target - 1e-9:
            return mth
    return None


def project_goal(g, rates=None, now=None):
    """Everything the UI shows for one goal. Pure code."""
    rates = rates or parse_rates({})
    now = now or today()
    target, saved, monthly = g["target"], g["saved"], g["monthly"]
    deadline = date.fromisoformat(g["target_date"])
    left = max(0, months_between(now, deadline))
    progress = {"target": sim.money(target), "saved": sim.money(saved), "remaining": sim.money(max(0.0, target - saved)),
                "completion_pct": round(min(saved / target * 100, 999.9), 1), "months_left": left,
                "days_left": max(0, (deadline - now).days)}

    if g["type"] == "emergency":
        track, reason = "savings", "emergency"
    elif left < MIN_MARKET_MONTHS:
        track, reason = "savings", "short"
    else:
        track, reason = "market", "long"

    out = {**g, "progress": progress, "track": track, "track_reason": reason, "paths": {}, "contributions": [],
           "main": "savings" if track == "savings" else "neutral", "projected_value": None,
           "monthly_needed": {}, "projected_completion": None, "suggestions": [], "education": []}
    main_rate = rates["savings"] if track == "savings" else rates["neutral"]

    reach = months_to_reach(target, saved, monthly, main_rate)
    if reach is not None:
        out["projected_completion"] = {"months": reach, "date": add_months(now, reach).isoformat()}

    if saved >= target:
        out["status"] = "reached"
    elif left < 1:
        out["status"] = "date_passed"
        out["suggestions"].append({"kind": "new_date"})
    else:
        keys = ("savings",) if track == "savings" else scen.KEYS
        for k in keys:
            p = sim.project(initial=saved, monthly_sip=monthly, months=left, annual_rate_pct=rates[k], goal=target)
            out["paths"][k] = {"annual_rate_pct": rates[k], "value_at_deadline": p["future_value"],
                               "completion_pct": p["goal"]["completion_pct"], "values": [pt["value"] for pt in p["series"]]}
            out["monthly_needed"][k] = scen.required_monthly(target, saved, left, rates[k])
            if not out["contributions"]:
                out["contributions"] = [pt["invested"] for pt in p["series"]]
        main = out["paths"][out["main"]]
        out["projected_value"] = main["value_at_deadline"]
        out["status"] = "on_track" if main["value_at_deadline"] >= target else "behind"

        if out["status"] == "behind":
            need = out["monthly_needed"][out["main"]]
            out["suggestions"].append({"kind": "more_monthly", "amount": need, "extra": max(0, math.ceil(need - monthly))})
            if reach is not None:
                out["suggestions"].append({"kind": "more_time", "months": reach, "date": out["projected_completion"]["date"]})
            else:
                out["suggestions"].append({"kind": "too_far", "years": MAX_MONTHS // 12})
            if g["type"] in BIG_PURCHASE and target >= 500000:
                dp = DOWN_PAYMENT_SHARE * target
                dp_rate = rates["savings"] if left < MIN_MARKET_MONTHS else rates["neutral"]
                out["suggestions"].append({"kind": "down_payment", "share_pct": round(DOWN_PAYMENT_SHARE * 100),
                                           "target": sim.money(dp),
                                           "monthly": scen.required_monthly(dp, saved, left, dp_rate)})
            if need >= 3 * max(monthly, 1):
                out["suggestions"].append({"kind": "honest_big", "monthly": sim.money(monthly), "needed": need})

    if track == "savings":
        out["education"].append({"kind": "emergency_savings" if reason == "emergency" else "short_goal_savings"})
    else:
        out["education"].append({"kind": "mix_is_fine"})
        if (g.get("comfort") or 3) <= 2:
            out["education"].append({"kind": "low_comfort"})
    out["assumptions"] = {
        "rates": rates, "main_rate_pct": main_rate,
        "track_rule": "Emergency funds and goals under 3 years are projected as savings, not market paths.",
        "compounding": "Monthly, at the rate equal to the assumed annual rate. Monthly amount added at the start of each month.",
        "excludes": "Taxes, fees and inflation.", "label": sim.LABEL["en"],
        "calculated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return out


# ------------------------------------------------------------------ F7. how much should I invest
SAFETY_MONTHS = 3            # = app.SAFETY_MONTHS: 3 months of essential spending kept aside first
SAFETY_FILL_MONTHS = 12      # aim to rebuild a missing safety fund within a year ...
SAFETY_MAX_SHARE = 0.5       # ... using at most half of the surplus
KEEP_FREE_SHARE = 0.3        # never plan the whole surplus: 30% always stays free for surprises


def parse_money(d):
    """Income and spending inputs (typed, or prefilled from the existing transaction analysis)."""
    if not isinstance(d, dict):
        raise ValueError("Send the inputs as a JSON object.")
    income = sim._number(d, "income")
    if income is None or not 0 < income <= sim.MAX_AMOUNT:
        raise ValueError("Enter your monthly income.")
    out = {"income": income}
    for k, label in (("expenses", "Monthly spending"), ("commitments", "Other monthly commitments"),
                     ("emergency_savings", "Emergency savings"), ("extra", "Extra from trimming")):
        v = sim._number(d, k, 0.0)
        if not 0 <= v <= sim.MAX_AMOUNT:
            raise ValueError(f"{label} must be 0 or more.")
        out[k] = v
    ess = sim._number(d, "essential", out["expenses"])      # unknown essentials: assume all spending is essential
    if not 0 <= ess <= sim.MAX_AMOUNT:
        raise ValueError("Essential spending must be 0 or more.")
    out["essential"] = min(ess, out["expenses"]) if out["expenses"] else ess
    return out


def afford(income, expenses=0.0, commitments=0.0, essential=0.0, emergency_savings=0.0, extra=0.0):
    """Monthly surplus, safety fund first, and the affordable range for goals. Pure code."""
    surplus = max(0.0, income - expenses - commitments + extra)
    safety_target = SAFETY_MONTHS * essential
    shortfall = max(0.0, safety_target - emergency_savings)
    safety_monthly = min(math.ceil(shortfall / SAFETY_FILL_MONTHS), math.floor(SAFETY_MAX_SHARE * surplus)) if shortfall else 0
    keep_free = math.ceil(KEEP_FREE_SHARE * surplus)
    high = max(0, math.floor(surplus - keep_free - safety_monthly))
    return {"surplus": round(surplus), "safety_target": round(safety_target), "safety_shortfall": round(shortfall),
            "safety_monthly": safety_monthly, "keep_free": keep_free,
            "goal_budget": {"low": round(high * 0.5), "high": high}}


def goal_fit(p, budget, rates):
    """How one projected goal (project_goal output) compares with the affordable range."""
    low, high = budget["goal_budget"]["low"], budget["goal_budget"]["high"]
    main_rate = rates["savings"] if p["track"] == "savings" else rates["neutral"]
    fit = {"id": p.get("id"), "name": p["name"], "type": p["type"], "status_goal": p["status"], "track": p["track"],
           "required": None, "gap": 0, "fit": None, "at_budget": None}
    if p["status"] == "reached":
        fit.update(required=0, fit="reached")
        return fit
    if p["status"] == "date_passed":
        fit["fit"] = "date_passed"
        return fit
    req = p["monthly_needed"][p["main"]]
    fit["required"] = req
    fit["gap"] = max(0, req - high)
    if high <= 0:
        fit["fit"] = "no_room"
    elif req <= low:
        fit["fit"] = "comfortable"
    elif req <= high:
        fit["fit"] = "stretch"
    else:
        fit["fit"] = "hard"                    # said plainly in the UI: hard in this timeframe
    if high > 0:
        reach = months_to_reach(p["target"], p["saved"], high, main_rate)
        fit["at_budget"] = ({"months": reach, "date": add_months(today(), reach).isoformat()} if reach is not None
                            else {"months": None, "date": None})
    return fit


def contribution_plan(money, goal_list, rates):
    """Split the top of the affordable range across goals: emergency funds first, then nearest date first.
    Never more than the range's top, so the safety-fund share and the free 30% stay untouched."""
    budget = afford(**money)
    left = budget["goal_budget"]["high"]
    order = sorted(goal_list, key=lambda g: (g["type"] != "emergency", g["target_date"]))
    rows = []
    for g in order:
        p = project_goal(g, rates)
        f = goal_fit(p, budget, rates)
        need = f["required"] or 0
        f["suggested"] = min(need, left)
        f["short"] = need - f["suggested"]
        left -= f["suggested"]
        rows.append(f)
    return {**budget, "inputs": money, "goals": rows, "planned_total": budget["goal_budget"]["high"] - left,
            "unplanned": left, "assumptions": {
                "rates": rates, "safety_months": SAFETY_MONTHS,
                "rules": ["A missing safety fund is rebuilt first, within about a year, using at most half the surplus.",
                          "30% of the surplus always stays free. The whole surplus is never planned.",
                          "Emergency funds are planned first, then the goal with the nearest date."],
                "label": sim.LABEL["en"]}}


# ------------------------------------------------------------------ AI explanation support
def explain_prompt(p, lang_name):
    rup, pr = sim._rupees, p["progress"]
    lines = [f"Goal: {p['name']} ({p['type'].replace('_', ' ')}). Target {rup(pr['target'])}, saved {rup(pr['saved'])} "
             f"({pr['completion_pct']:g}%), {pr['months_left']} months left, adding {rup(p['monthly'])} a month."]
    allowed = {pr["target"], pr["saved"], pr["remaining"], pr["completion_pct"], pr["months_left"],
               pr["months_left"] / 12, p["monthly"]}
    allowed |= {float(n.replace(",", "")) for n in sim._NUM.findall(p["name"].translate(sim._DEVANAGARI))}  # "Trip 2027"
    if p["track"] == "savings":
        lines.append("Projected as savings, not market investments, because "
                     + ("it is an emergency fund." if p["track_reason"] == "emergency" else "it is less than 3 years away."))
        allowed.add(3)
    for k, path in p["paths"].items():
        lines.append(f"{k.title()} path ({path['annual_rate_pct']:g}% a year assumed): {rup(path['value_at_deadline'])} "
                     f"by the target date, needs {rup(p['monthly_needed'][k])} a month to reach the goal.")
        allowed |= {path["annual_rate_pct"], path["value_at_deadline"], path["completion_pct"], p["monthly_needed"][k]}
    lines.append({"reached": "The goal is already reached.", "on_track": "On track.", "behind": "Behind.",
                  "date_passed": "The target date has passed."}[p["status"]])
    for s in p["suggestions"]:
        if s["kind"] == "more_time":
            lines.append(f"At the current pace it is reached in {s['months']} months.")
            allowed |= {s["months"], s["months"] / 12}
        elif s["kind"] == "down_payment":
            lines.append(f"A {s['share_pct']}% down payment is {rup(s['target'])}, which needs {rup(s['monthly'])} a month.")
            allowed |= {s["share_pct"], s["target"], s["monthly"]}
        elif s["kind"] == "more_monthly":
            allowed.add(s["extra"])
    system = (f"You are Saathi in the Paytm app. Reply in {lang_name}, at most 4 short sentences, simple, kind words. "
              "Explain the gap between the plan and the goal, and the options. Use ONLY the numbers given, written "
              "exactly as given; add no other numbers. Never say the goal will fail; never shame. Say the rates are "
              "assumptions, not a forecast. Do not promise returns, do not name funds, do not say buy, sell or withdraw.")
    return system, " ".join(lines), allowed


# ------------------------------------------------------------------ storage
class GoalStore:
    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()

    def _load(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def _save(self, goals):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(goals, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)                     # never leaves a half-written file

    def all(self):
        with self.lock:
            return self._load()

    def get(self, gid):
        return next((g for g in self.all() if g["id"] == gid), None)

    def create(self, fields):
        with self.lock:
            goals = self._load()
            if len(goals) >= MAX_GOALS:
                raise ValueError(f"You can keep up to {MAX_GOALS} goals.")
            stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            g = {"id": uuid.uuid4().hex[:12], **fields, "created_at": stamp, "updated_at": stamp}
            self._save(goals + [g])
            return g

    def update(self, gid, body):
        with self.lock:
            goals = self._load()
            for i, g in enumerate(goals):
                if g["id"] == gid:
                    goals[i] = {**g, **clean_goal(body, g), "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
                    self._save(goals)
                    return goals[i]
            return None

    def delete(self, gid):
        with self.lock:
            goals = self._load()
            keep = [g for g in goals if g["id"] != gid]
            if len(keep) == len(goals):
                return False
            self._save(keep)
            return True


STORE = GoalStore(os.getenv("GOALS_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "goals.json"))


# ------------------------------------------------------------------ routes
def make_blueprint(explain, lang_names):
    """`explain(system, user, allowed)` is app._explain (guardrail + numbers check + AI-required)."""
    bp = Blueprint("goals", __name__)

    def bad(e, code=400):
        return jsonify({"error": str(e)}), code

    def rates_from(src):
        return parse_rates(src)

    @bp.get("/api/goals")
    def list_goals():
        try:
            rates = rates_from(request.args)
        except ValueError as e:
            return bad(e)
        return jsonify({"goals": [project_goal(g, rates) for g in STORE.all()], "types": TYPES,
                        "default_rates": parse_rates({})})

    @bp.post("/api/goals")
    def create_goal():
        try:
            g = STORE.create(clean_goal(request.get_json(silent=True)))
        except ValueError as e:
            return bad(e)
        return jsonify(project_goal(g)), 201

    @bp.get("/api/goals/<gid>")
    def get_goal(gid):
        g = STORE.get(gid)
        if not g:
            return bad("No goal with that id.", 404)
        try:
            return jsonify(project_goal(g, rates_from(request.args)))
        except ValueError as e:
            return bad(e)

    @bp.put("/api/goals/<gid>")
    def update_goal(gid):
        try:
            g = STORE.update(gid, request.get_json(silent=True))
        except ValueError as e:
            return bad(e)
        return jsonify(project_goal(g)) if g else bad("No goal with that id.", 404)

    @bp.delete("/api/goals/<gid>")
    def delete_goal(gid):
        return jsonify({"deleted": gid}) if STORE.delete(gid) else bad("No goal with that id.", 404)

    @bp.post("/api/goals/projection")
    def goal_projection():
        """F7 for one goal: a stored goal (goal_id) or one typed in (goal), against the user's money."""
        d = request.get_json(silent=True)
        try:
            money = parse_money(d)
            rates = parse_rates(d.get("rates"))
            if d.get("goal_id"):
                g = STORE.get(str(d["goal_id"]))
                if not g:
                    return bad("No goal with that id.", 404)
            else:
                g = clean_goal({"name": "My goal", **(d.get("goal") or {})})
        except ValueError as e:
            return bad(e)
        budget = afford(**money)
        p = project_goal(g, rates)
        return jsonify({**budget, "inputs": money, "goal": p, "fit": goal_fit(p, budget, rates)})

    @bp.post("/api/goals/contribution-plan")
    def goal_contribution_plan():
        d = request.get_json(silent=True)
        try:
            money, rates = parse_money(d), parse_rates((d or {}).get("rates"))
        except ValueError as e:
            return bad(e)
        return jsonify(contribution_plan(money, STORE.all(), rates))

    @bp.post("/api/goals/<gid>/explain")
    def explain_goal(gid):
        g = STORE.get(gid)
        if not g:
            return bad("No goal with that id.", 404)
        d = request.get_json(silent=True) or {}
        try:
            p = project_goal(g, rates_from(d.get("rates")))
        except ValueError as e:
            return bad(e)
        return jsonify({"id": gid, "explanation": explain(*explain_prompt(p, lang_names.get(d.get("lang"), "English")))})

    return bp
