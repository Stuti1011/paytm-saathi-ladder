"""F8 Spending Mirror and F9 Weekly Check-in ("Saathi Sunday").

  AI does                                              | Code does
  -----------------------------------------------------+-------------------------------------------------
  Classifies every line (the existing classifier, now  | Totals per discretionary category, per month and
  with luxury_goods, vehicle, dining_out, gadgets,     | over the statement; the top three; the freeable
  speculative_transfer)                                | amount (20-30% of the top three, never essentials)
  Names the spending style, writes the warm note       | The week's facts, the usual week, the one small
  and the weekly note                                  | action and its rupee amount, goal effects

Budgeting help only, never investment advice. Both features need a separate consent: "analyse my spending".
The statement is the one last analysed (kept in memory for 30 minutes), an uploaded file, or the sample.
"""
import math
import re
import statistics
from collections import defaultdict
from datetime import timedelta

from flask import Blueprint, jsonify, request

import goal_tracker as goals
import investment_simulator as sim

DISCRETIONARY = ("food_delivery", "dining_out", "shopping", "entertainment", "luxury_goods", "vehicle",
                 "gadgets", "speculative_transfer")
EVERYDAY = DISCRETIONARY + ("groceries", "transport")     # F9 "spent this week": not rent, EMIs, bills or transfers
TRIM_LOW_PCT, TRIM_HIGH_PCT, TRIM_NOTE_PCT = 20, 30, 25
NAMES = {"food_delivery": "food delivery", "dining_out": "eating out", "shopping": "shopping",
         "entertainment": "entertainment", "luxury_goods": "luxury items", "vehicle": "vehicle extras",
         "gadgets": "gadgets", "speculative_transfer": "betting and crypto apps", "groceries": "groceries",
         "transport": "travel"}


def _cat(cls, r):
    return cls.get(r["desc"], {}).get("cat", "other")


def _mk(d):
    return f"{d.year}-{d.month:02d}"


# ------------------------------------------------------------------ F8: the mirror (code)
def mirror(rows, cls):
    months = sorted({_mk(r["date"]) for r in rows})
    n = len(months)
    per = {c: dict.fromkeys(months, 0.0) for c in DISCRETIONARY}
    tickets = defaultdict(list)
    weekend = total_out = disc = 0.0
    for r in rows:
        if r["amount"] >= 0:
            continue
        a, c = -r["amount"], _cat(cls, r)
        total_out += a
        if c in DISCRETIONARY:
            per[c][_mk(r["date"])] += a
            tickets[c].append(a)
            disc += a
            if r["date"].weekday() >= 5:
                weekend += a
    cats = []
    for c in DISCRETIONARY:
        tot = sum(per[c].values())
        if tot > 0:
            cats.append({"cat": c, "total": round(tot), "monthly": round(tot / n),
                         "by_month": [{"month": m, "amount": round(per[c][m])} for m in months],
                         "count": len(tickets[c]), "typical": round(statistics.median(tickets[c]))})
    cats.sort(key=lambda x: -x["total"])
    top = cats[:3]
    top_monthly = sum(c["monthly"] for c in top)
    return {"months": months, "categories": cats, "top": [c["cat"] for c in top], "top_monthly": top_monthly,
            "freeable": {"low_pct": TRIM_LOW_PCT, "high_pct": TRIM_HIGH_PCT,
                         "low": round(top_monthly * TRIM_LOW_PCT / 100), "high": round(top_monthly * TRIM_HIGH_PCT / 100)},
            "discretionary_monthly": round(disc / n), "spending_monthly": round(total_out / n),
            "discretionary_share_pct": round(disc / total_out * 100) if total_out else 0,
            "weekend_share_pct": round(weekend / disc * 100) if disc else 0,
            "basis": "Totals of discretionary categories only. Rent, EMIs, bills, groceries, travel, health and "
                     "education are never counted as freeable."}


def goal_effect(goal, extra):
    """What adding `extra` a month does to one stored goal (F6 projection, same rates)."""
    p = goals.project_goal(goal)
    rate = p["assumptions"]["main_rate_pct"]
    now = goals.months_to_reach(goal["target"], goal["saved"], goal["monthly"], rate)
    then = goals.months_to_reach(goal["target"], goal["saved"], goal["monthly"] + extra, rate)
    return {"id": goal["id"], "name": goal["name"], "extra": extra, "months_now": now, "months_with_trim": then,
            "months_sooner": (now - then) if now is not None and then is not None else None}


def mirror_prompt(m, lang_name, goal_fx=None):
    if not m["categories"]:
        return None
    t1 = m["categories"][0]
    add = round(t1["monthly"] * TRIM_NOTE_PCT / 100)
    facts = [f"Over {len(m['months'])} months: lifestyle spending {sim._rupees(m['discretionary_monthly'])} a month, "
             f"{m['discretionary_share_pct']}% of all spending; {m['weekend_share_pct']}% of it on weekends."]
    for c in m["categories"][:3]:
        facts.append(f"{NAMES[c['cat']]}: {sim._rupees(c['monthly'])} a month, {c['count']} payments, "
                     f"typical {sim._rupees(c['typical'])}.")
    goal_txt = "their goal"
    allowed = {m["discretionary_monthly"], m["discretionary_share_pct"], m["weekend_share_pct"], len(m["months"]),
               TRIM_NOTE_PCT, add}
    for c in m["categories"][:3]:
        allowed |= {c["monthly"], c["count"], c["typical"]}
    if goal_fx:
        goal_txt = f"their '{goal_fx['name']}' goal"
        allowed |= {float(x.replace(",", "")) for x in sim._NUM.findall(goal_fx["name"])}
        if goal_fx["months_sooner"]:
            facts.append(f"Adding {sim._rupees(add)} a month reaches the {goal_fx['name']} goal "
                         f"{goal_fx['months_sooner']} months sooner.")
            allowed.add(goal_fx["months_sooner"])
    facts.append(f"Trimming {NAMES[t1['cat']]} by {TRIM_NOTE_PCT}% frees {sim._rupees(add)} a month.")
    system = (f"You are Saathi in the Paytm app. Reply in {lang_name}. Write exactly two lines and keep the labels "
              "STYLE: and NOTE: in English. STYLE: a kind name of 2 to 4 words for the user's spending style, from "
              "the facts only, with no numbers (for example: weekend spender). NOTE: two short, warm sentences: what "
              f"stands out, then 'If you trim <category> by {TRIM_NOTE_PCT}%, you add <amount> a month to {goal_txt}' "
              "with the numbers given. Use ONLY the numbers given. No shaming, no fear, the user decides. This is "
              "budgeting help: never mention funds, returns, or buying or selling investments.")
    return system, " ".join(facts), allowed, add


def parse_style(text):
    s = re.search(r"STYLE:\s*(.+)", text)
    n = re.search(r"NOTE:\s*(.+)", text, re.S)
    if not s or not n:
        return None
    style = s.group(1).strip().strip(".\"'")
    if not style or len(style.split()) > 5 or re.search(r"\d", style):
        return None
    return {"style": style[:40], "note": n.group(1).strip()}


# ------------------------------------------------------------------ F9: the week (code)
def weekly(rows, cls, goal=None):
    end = rows[-1]["date"]
    start = end - timedelta(days=6)
    first = rows[0]["date"]
    week, prior, cats, counts = 0.0, 0.0, defaultdict(float), defaultdict(int)
    tickets = defaultdict(list)
    for r in rows:
        c = _cat(cls, r)
        if r["amount"] >= 0 or c not in EVERYDAY:
            continue
        a = -r["amount"]
        tickets[c].append(a)
        if r["date"] >= start:
            week += a
            cats[c] += a
            counts[c] += 1
        else:
            prior += a
    prior_days = (start - first).days
    usual = round(prior / prior_days * 7) if prior_days >= 7 else None
    facts = {"week_start": start.isoformat(), "week_end": end.isoformat(), "spent": round(week), "usual": usual,
             "diff": round(week - usual) if usual is not None else None,
             "diff_pct": round((week - usual) / usual * 100) if usual else None,
             "by_category": [{"cat": c, "amount": round(v)} for c, v in sorted(cats.items(), key=lambda x: -x[1])],
             "action": None, "goal": None,
             "basis": "The week is the 7 days ending on the statement's last date. Everyday spending only: "
                      "rent, EMIs, bills and transfers are left out."}
    # The small step: skip ONE purchase of the most frequent lifestyle habit this week (like one dinner order),
    # not the single biggest bill. Ties go to the larger weekly total.
    disc_week = sorted((c for c in cats if c in DISCRETIONARY), key=lambda c: (-counts[c], -cats[c]))
    pick = disc_week[0] if disc_week else max((c for c in DISCRETIONARY if tickets[c]), key=lambda c: len(tickets[c]), default=None)
    if pick:
        amount = max(50, int(round(statistics.median(tickets[pick]) / 50) * 50))
        facts["action"] = {"cat": pick, "amount": amount}
    if goal:
        p = goals.project_goal(goal)
        g = {"id": goal["id"], "name": goal["name"], "completion_pct": p["progress"]["completion_pct"],
             "saved": p["progress"]["saved"], "target": p["progress"]["target"], "status": p["status"]}
        if facts["action"]:
            g["completion_with_action_pct"] = round(min(999.9, (goal["saved"] + facts["action"]["amount"]) / goal["target"] * 100), 1)
        facts["goal"] = g
    return facts


def weekly_prompt(f, lang_name):
    lines = [f"Everyday spending in the last 7 days: {sim._rupees(f['spent'])}."]
    allowed = {f["spent"], 7}
    if f["usual"] is not None:
        pct = f" ({'+' if f['diff'] >= 0 else '-'}{abs(f['diff_pct'])}%)" if f["diff_pct"] is not None else ""
        lines.append(f"A usual week: {sim._rupees(f['usual'])}{pct}, a difference of {sim._rupees(abs(f['diff']))}.")
        allowed |= {f["usual"], abs(f["diff"])} | ({abs(f["diff_pct"])} if f["diff_pct"] is not None else set())
    if f["by_category"]:
        c = f["by_category"][0]
        lines.append(f"Biggest this week: {NAMES.get(c['cat'], c['cat'])} {sim._rupees(c['amount'])}.")
        allowed.add(c["amount"])
    goal_txt = "their savings"
    if f["goal"]:
        g = f["goal"]
        goal_txt = f"their '{g['name']}' goal"
        lines.append(f"Goal '{g['name']}': {g['completion_pct']:g}% saved ({sim._rupees(g['saved'])} of {sim._rupees(g['target'])}).")
        allowed |= {g["completion_pct"], g["saved"], g["target"]} | {float(x.replace(",", "")) for x in sim._NUM.findall(g["name"])}
        if "completion_with_action_pct" in g:
            allowed.add(g["completion_with_action_pct"])
    if f["action"]:
        a = f["action"]
        lines.append(f"One small action: skip one {NAMES[a['cat']]} payment and add {sim._rupees(a['amount'])} to {goal_txt}.")
        allowed.add(a["amount"])
    system = (f"You are Saathi in the Paytm app, writing the Sunday check-in. Reply in {lang_name}: exactly 3 short "
              "lines, warm and simple. Line 1: how the week went. Line 2: one thing that stood out. Line 3: the ONE "
              "small action given, with its amount. Use ONLY the numbers given. No shaming, no fear. Budgeting help "
              "only: never mention funds, returns, or buying or selling investments.")
    return system, " ".join(lines), allowed


# ------------------------------------------------------------------ routes
def make_blueprint(deps):
    """deps: load_rows(file) -> (rows, source); classify(descs); explain(system, user, allowed, accept=None);
    lang_names. AI failures raise the app's AIUnavailable (503, 'Saathi cannot continue')."""
    bp = Blueprint("spend", __name__)

    def consent_given(v):
        return str(v).lower() in ("1", "true", "yes", "on")

    def no_consent():
        return jsonify({"error": "Saathi needs your permission to analyse your spending.", "consent_required": True}), 403

    def load():
        f = request.files.get("file")
        try:
            rows, source = deps.load_rows(f)
        except Exception as e:
            return None, None, (jsonify({"error": f"Could not read the statement: {e}."}), 400)
        return rows, source, None

    def goal_or_none(gid):
        return goals.STORE.get(str(gid)) if gid else None

    @bp.post("/api/mirror")
    def api_mirror():
        form = request.form if request.files or request.form else (request.get_json(silent=True) or {})
        if not consent_given(form.get("consent")):
            return no_consent()
        rows, source, err = load()
        if err:
            return err
        cls = deps.classify([r["desc"] for r in rows])                       # AI (cached after /api/analyze)
        m = mirror(rows, cls)                                                 # code
        g = goal_or_none(form.get("goal_id"))
        out = {**m, "source": source, "style": None, "note": None, "goal_effect": None, "note_trim": None}
        if m["categories"]:
            add = round(m["categories"][0]["monthly"] * TRIM_NOTE_PCT / 100)
            out["goal_effect"] = goal_effect(g, add) if g else None
            system, user, allowed, _ = mirror_prompt(m, deps.lang_names.get(form.get("lang"), "English"), out["goal_effect"])
            out.update(parse_style(deps.explain(system, user, allowed, parse_style)))   # AI
            out["note_trim"] = {"cat": m["categories"][0]["cat"], "pct": TRIM_NOTE_PCT, "amount": add}
        return jsonify(out)

    @bp.route("/api/weekly", methods=["GET", "POST"])
    def api_weekly():
        src = request.args if request.method == "GET" else (request.form if request.files or request.form else (request.get_json(silent=True) or {}))
        if not consent_given(src.get("consent")):
            return no_consent()
        rows, source, err = load()
        if err:
            return err
        cls = deps.classify([r["desc"] for r in rows])
        f = weekly(rows, cls, goal_or_none(src.get("goal_id")))
        note = deps.explain(*weekly_prompt(f, deps.lang_names.get(src.get("lang"), "English")))
        return jsonify({**f, "source": source, "note": note})

    @bp.post("/api/goals/trim-effect")
    def api_trim_effect():
        """Code only, for the mirror's slider: what freeing `extra` a month does to one goal."""
        d = request.get_json(silent=True) or {}
        g = goal_or_none(d.get("goal_id"))
        if not g:
            return jsonify({"error": "No goal with that id."}), 404
        try:
            extra = sim._number(d, "extra", 0.0)
        except ValueError:
            extra = None
        if extra is None or not 0 <= extra <= sim.MAX_AMOUNT:
            return jsonify({"error": "extra must be 0 or more."}), 400
        return jsonify(goal_effect(g, math.floor(extra)))

    return bp
