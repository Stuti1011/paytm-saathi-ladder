"""Scenario engine.

F3 (Time Machine / Play the Dip / Practice SIP): deterministic SIP replay using real NAV history.

F4. Scenario engine: positive, neutral and negative paths, a stress test, and the monthly amount a goal needs.

Pure code, built on the F1 engine (investment_simulator.project), so every figure uses the same model:
monthly compounding at the rate equal to the annual rate, SIP paid at the start of each month, no taxes,
fees or inflation.

The browser redraws the graph with the same maths in static/scenarios.js (no network, no AI per drag);
tests/test_scenario_engine.py runs that file under Node and checks it matches this module.

Scenario rates are ASSUMPTIONS chosen for illustration, not forecasts and not yet sized from market
history (that needs F2 market data). The user can change all of them.
"""
import math
from datetime import date, datetime

import investment_simulator as sim
from market_data import get_nav_history


# ---------------------------------------------------------------- F3: replay of real NAV history



SCENARIOS = {
    "covid_2020": ("2020-02-01", "2020-12-31"),
    "rate_hike_2022": ("2022-01-01", "2022-12-31"),
}

BEHAVIOUR_CHOICES = []
PRACTICE_HISTORY = []
PRACTICE_UNLOCKED = False


def _parse_history(history):
    rows = []
    for row in history:
        try:
            parsed = datetime.strptime(row["date"], "%d-%m-%Y").date()
            nav = float(row["nav"])
        except (KeyError, TypeError, ValueError):
            continue
        if nav > 0:
            rows.append((parsed, nav))
    return sorted(rows)


def _monthly_nav(history):
    by_month = {}
    for d, nav in history:
        by_month[(d.year, d.month)] = (d, nav)
    return [by_month[k] for k in sorted(by_month)]


def _max_drawdown(values):
    peak = values[0] if values else 0
    worst = 0.0
    for value in values:
        if value > peak:
            peak = value
        if peak:
            worst = max(worst, (peak - value) / peak)
    return worst * 100


def replay_sip(sip_amount, start_date, scenario="covid_2020", scheme_code="118834"):
    try:
        sip = float(sip_amount)
        if sip <= 0:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("SIP amount must be greater than zero")

    if scenario in SCENARIOS:
        start_text, end_text = SCENARIOS[scenario]
        start = date.fromisoformat(start_text)
        end = date.fromisoformat(end_text)
    elif scenario == "custom":
        try:
            start = datetime.strptime(str(start_date), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            raise ValueError("Custom replay needs a valid start_date")
        try:
            end = start.replace(year=start.year + 1)
        except ValueError:
            end = start.replace(year=start.year + 1, day=28)
    else:
        raise ValueError("Unknown scenario")

    data = get_nav_history(scheme_code)
    rows = [(d, nav) for d, nav in _parse_history(data["history"]) if start <= d <= end]
    if len(rows) < 2:
        raise ValueError("Not enough NAV history for this replay")
    rows = _monthly_nav(rows)

    bottom_index = min(range(len(rows)), key=lambda i: rows[i][1])
    bottom_date = rows[bottom_index][0].isoformat()
    lines = []

    for name, mode in (
        ("Keep investing", "keep"),
        ("Pause during the fall", "pause"),
        ("Sell at the bottom", "sell"),
    ):
        units = 0.0
        value = 0.0
        contributed = 0.0
        cash = 0.0
        values = []
        for i, (_, nav) in enumerate(rows):
            if mode == "sell" and i == bottom_index:
                value = units * nav
                cash = value
                units = 0.0
                value = cash
            elif mode != "sell" or units or cash == 0:
                pause = mode == "pause" and bottom_index <= i <= bottom_index + 3
                if not pause:
                    units += sip / nav
                    contributed += sip
            value = cash + units * nav
            values.append(value)

        final_value = value
        lines.append({
            "name": name,
            "contributed": round(contributed),
            "final_value": round(final_value),
            "profit_loss": round(final_value - contributed),
            "max_drawdown_pct": round(_max_drawdown(values), 2),
            "points": [{"date": d.isoformat(), "value": round(v)}
                       for (d, _), v in zip(rows, values)],
        })

    return {
        "scenario": scenario,
        "sip_amount": round(sip),
        "start_date": rows[0][0].isoformat(),
        "end_date": rows[-1][0].isoformat(),
        "dip_date": bottom_date,
        "history_points": [{"date": d.isoformat(), "nav": nav} for d, nav in rows],
        "lines": lines,
        "source": data["source"],
        "cache_status": data["cache_status"],
        "fetched_at": data["fetched_at"],
        "label": "Replay of real past data. Not a forecast.",
    }


def calculate_decision(sip_amount, start_date, scenario, choice):
    choice = str(choice or "").strip().lower()
    mode = {"hold": "keep", "pause": "pause", "pause_sip": "pause", "sell": "sell"}
    if choice not in mode:
        raise ValueError("Choice must be hold, pause, or sell")

    replay = replay_sip(sip_amount, start_date, scenario)
    name_by_mode = {"keep": "Keep investing", "pause": "Pause during the fall", "sell": "Sell at the bottom"}
    outcome = next(line for line in replay["lines"] if line["name"] == name_by_mode[mode[choice]])
    BEHAVIOUR_CHOICES.append({
        "choice": choice,
        "scenario": scenario,
        "sip_amount": replay["sip_amount"],
        "dip_date": replay["dip_date"],
        "final_value": outcome["final_value"],
    })
    return {
        "choice": choice,
        "dip_date": replay["dip_date"],
        "outcome": outcome,
        "all_outcomes": replay["lines"],
        "label": replay["label"],
    }


def practice_sip(sip_amount, decisions, scenario="covid_2020", start_date=None):
    replay = replay_sip(sip_amount, start_date, scenario)
    points = replay["history_points"][:6]
    dip_indexes = [
        i for i in range(1, len(points))
        if points[i]["nav"] < points[i - 1]["nav"]
    ]
    if not dip_indexes:
        dip_indexes = [min(range(len(points)), key=lambda i: points[i]["nav"])]

    normalized = [str(choice).strip().lower() for choice in (decisions or [])]
    for choice in normalized:
        if choice not in ("hold", "pause", "sell"):
            raise ValueError("Practice decisions must be hold, pause, or sell")

    if len(normalized) > len(dip_indexes):
        raise ValueError(f"Practice accepts {len(dip_indexes)} dip decisions")
    completed = len(normalized) == len(dip_indexes)
    score = 0
    streak = 0
    calm_streak = 0
    recorded = []
    if completed:
        for i, choice in enumerate(normalized):
            choice_score = 100 if choice == "hold" else (50 if choice == "pause" else 0)
            score += choice_score
            if choice in ("hold", "pause"):
                streak += 1
                calm_streak = max(calm_streak, streak)
            else:
                streak = 0
            recorded.append({
                "dip_date": points[dip_indexes[i]]["date"],
                "choice": choice,
                "score": choice_score,
            })
        score = round(score / len(normalized))
    else:
        score = 0

    unlocked = completed and score >= 80
    PRACTICE_HISTORY.append({
        "completed": completed,
        "calm_score": score,
        "calm_streak": calm_streak,
        "rung1_unlocked": unlocked,
        "decisions": recorded,
    })
    return {
        "completed": completed,
        "calm_score": score,
        "calm_streak": calm_streak,
        "rung1_unlocked": unlocked,
        "required_decisions": len(dip_indexes),
        "decisions_received": len(normalized),
        "next_dip": points[dip_indexes[len(normalized)]]["date"] if not completed else None,
        "dip_decisions": recorded,
        "label": replay["label"],
    }


# ---------------------------------------------------------------- F4: what-if scenarios


KEYS = ("positive", "neutral", "negative")
DEFAULT_RATES = {"positive": 12.0, "neutral": sim.DEFAULT_RATE_PCT, "negative": 3.0}
DEFAULT_FALL_PCT = 30.0
MAX_FALL_PCT = 90.0
DEFINITIONS = {
    "positive": "Positive: the value grows at {positive:g}% a year, every month.",
    "neutral": "Neutral: the value grows at {neutral:g}% a year, every month.",
    "negative": "Negative: the value grows at only {negative:g}% a year, every month.",
    "stress": "Stress test: the neutral path, but the whole value falls {fall_pct:g}% at the end of month "
              "{fall_month}, then grows at {neutral:g}% a year again. Real falls can be deeper, longer or repeated.",
}


def default_fall_month(months):
    return max(1, math.ceil(months / 2))


def required_monthly(goal, initial, months, annual_rate_pct):
    """Smallest whole-rupee monthly SIP that, with the lump sum, reaches `goal` in `months` at this rate."""
    need = goal - sim.lump_sum_value(initial, annual_rate_pct, months)
    if need <= 0:
        return 0
    return math.ceil(need / sim.sip_value(1, annual_rate_pct, months) - 1e-9)


# ------------------------------------------------------------------ input handling (API boundary)
def parse_inputs(d):
    base = sim.parse_inputs(d)          # initial, monthly_sip, months, period, goal, lang (same rules as F1)
    for k in ("annual_rate_pct", "rate_source"):
        base.pop(k)

    raw = d.get("rates") or {}
    if not isinstance(raw, dict):
        raise ValueError("rates must be an object with positive, neutral and negative.")
    rates = {}
    for k in KEYS:
        r = sim._number(raw, k, DEFAULT_RATES[k])
        if not sim.RATE_MIN_PCT <= r <= sim.RATE_MAX_PCT:
            raise ValueError(f"The {k} rate must be between {sim.RATE_MIN_PCT:g} and {sim.RATE_MAX_PCT:g}.")
        rates[k] = r
    if not rates["negative"] <= rates["neutral"] <= rates["positive"]:
        raise ValueError("Keep the rates in order: negative, then neutral, then positive.")

    st = d.get("stress") or {}
    if not isinstance(st, dict):
        raise ValueError("stress must be an object with fall_pct and month.")
    fall = sim._number(st, "fall_pct", DEFAULT_FALL_PCT)
    if not 0 <= fall <= MAX_FALL_PCT:
        raise ValueError(f"The stress fall must be between 0 and {MAX_FALL_PCT:g}%.")
    month = sim._number(st, "month", default_fall_month(base["months"]))
    if month != int(month) or not 1 <= month <= base["months"]:
        raise ValueError(f"The stress month must be a whole number from 1 to {base['months']}.")
    return {**base, "rates": rates, "fall_pct": fall, "fall_month": int(month)}


# ------------------------------------------------------------------ the engine
def scenarios(initial=0.0, monthly_sip=0.0, months=12, goal=None, period="custom", lang="en",
              rates=None, fall_pct=DEFAULT_FALL_PCT, fall_month=None):
    rates = {**DEFAULT_RATES, **(rates or {})}
    fall_month = fall_month or default_fall_month(months)
    args = {"initial": initial, "monthly_sip": monthly_sip, "months": months, "goal": goal, "period": period, "lang": lang}

    def summary(p, rate):
        return {"annual_rate_pct": rate, "future_value": p["future_value"], "profit": p["profit"],
                "return_pct": p["return_pct"], "goal": p["goal"], "values": [pt["value"] for pt in p["series"]]}

    out, base = {}, None
    for k in KEYS:
        p = sim.project(annual_rate_pct=rates[k], **args)
        out[k] = summary(p, rates[k])
        if goal:
            out[k]["required_monthly"] = required_monthly(goal, initial, months, rates[k])
        if k == "neutral":
            base = p
    s = sim.project(annual_rate_pct=rates["neutral"], shocks={fall_month: fall_pct}, **args)
    out["stress"] = {**summary(s, rates["neutral"]), "fall_pct": fall_pct, "fall_month": fall_month,
                     "effect": sim.money(s["future_value"] - base["future_value"])}

    a = base["assumptions"]
    fill = {**rates, "fall_pct": fall_pct, "fall_month": fall_month}
    return {
        "inputs": {k: v for k, v in base["inputs"].items() if k != "annual_rate_pct"},
        "total_invested": base["total_invested"],
        "contributions": [pt["invested"] for pt in base["series"]],
        "scenarios": out,
        "assumptions": {
            "model_version": "f4-v1 on " + a["model_version"],
            "rates": rates,
            "stress": {"fall_pct": fall_pct, "month": fall_month},
            "definitions": {k: v.format(**fill) for k, v in DEFINITIONS.items()},
            "rate_basis": "Assumed rates chosen for illustration. Not based on market history yet. You can change them.",
            "compounding": a["compounding"], "contributions": a["contributions"], "excludes": a["excludes"],
            "label": a["label"], "calculated_at": a["calculated_at"],
        },
    }


# ------------------------------------------------------------------ AI explanation support
def explain_prompt(res, lang_name):
    """(system, user, allowed_numbers): the AI explains the graph using only these computed figures."""
    inp, sc, months = res["inputs"], res["scenarios"], res["inputs"]["months"]
    rup = sim._rupees
    when = f"{months // 12} years" if months % 12 == 0 else f"{months} months"
    plan = [f"lump sum {rup(inp['initial'])}" if inp["initial"] else "",
            f"monthly SIP {rup(inp['monthly_sip'])}" if inp["monthly_sip"] else ""]
    lines = [f"Plan: {' and '.join(p for p in plan if p)}, for {when}. Total paid in {rup(res['total_invested'])}."]
    for k in KEYS:
        lines.append(f"{k.title()} path ({sc[k]['annual_rate_pct']:g}% a year assumed): {rup(sc[k]['future_value'])}.")
    st = sc["stress"]
    lines.append(f"Stress test (a {st['fall_pct']:g}% fall in month {st['fall_month']}): {rup(st['future_value'])}, "
                 f"which is {rup(abs(st['effect']))} below the neutral path.")
    allowed = {inp["initial"], inp["monthly_sip"], months, months / 12, res["total_invested"],
               st["fall_pct"], st["fall_month"], st["future_value"], abs(st["effect"])}
    for k in KEYS:
        allowed |= {sc[k]["annual_rate_pct"], sc[k]["future_value"], abs(sc[k]["profit"]), abs(sc[k]["return_pct"])}
    if inp["goal"]:
        lines.append(f"Goal {rup(inp['goal'])}: " + ", ".join(
            f"{k} path covers {sc[k]['goal']['completion_pct']:g}% and needs {rup(sc[k]['required_monthly'])} a month"
            for k in KEYS) + ".")
        allowed.add(inp["goal"])
        for k in KEYS:
            allowed |= {sc[k]["goal"]["completion_pct"], sc[k]["required_monthly"]}
    system = (f"You are Saathi in the Paytm app. Reply in {lang_name}, at most 4 short sentences, simple words, for a "
              "first-time investor. Explain what the graph shows: the three paths, what the stress test does to "
              "the value, and the goal if there is one. Use ONLY the numbers given, written exactly as given; add no "
              "other numbers. Say the rates are assumptions, not a forecast. Do not promise returns, do not name "
              "funds, do not tell the user to buy, sell or withdraw.")
    return system, " ".join(lines), allowed
