"""Deterministic SIP replay using NAV history."""
from datetime import date, datetime

from market_data import get_nav_history


SCENARIOS = {
    "covid_2020": ("2020-02-01", "2020-12-31"),
    "rate_hike_2022": ("2022-01-01", "2022-12-31"),
}

BEHAVIOUR_CHOICES = []
PRACTICE_HISTORY = []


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
    points = replay["lines"][0]["points"][:6]
    dip_indexes = [
        i for i in range(1, len(points))
        if points[i]["value"] < points[i - 1]["value"]
    ]
    if not dip_indexes:
        dip_indexes = [min(range(len(points)), key=lambda i: points[i]["value"])]

    normalized = [str(choice).strip().lower() for choice in (decisions or [])]
    for choice in normalized:
        if choice not in ("hold", "pause", "sell"):
            raise ValueError("Practice decisions must be hold, pause, or sell")

    completed = len(normalized) >= len(dip_indexes)
    normalized = normalized[:len(dip_indexes)] if completed else normalized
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
        "dip_decisions": recorded,
        "label": replay["label"],
    }
