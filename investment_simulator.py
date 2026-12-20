"""F1. Investment Calculator Engine.

Pure code: every rupee figure, percentage and growth point is computed here. No AI, no network, no files.
The AI may only *explain* a result, and `numbers_ok` checks that it quotes no figure this module did not produce.

Model (stated in every result under "assumptions"):
  - One assumed annual rate R (a user input, or DEFAULT_RATE_PCT). It is an assumption, not a forecast.
  - Monthly compounding at the equivalent monthly rate i = (1 + R)^(1/12) - 1, so a lump sum held for
    12 months grows by exactly R.
  - The lump sum is invested at month 0. Each SIP instalment is paid at the start of its month, so it
    earns that month's growth too.
  - Taxes, fees, exit loads and inflation are left out.
"""
import math
import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

MODEL_VERSION = "f1-v1"
PERIODS = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "2y": 24, "3y": 36, "5y": 60}
DEFAULT_RATE_PCT = 8.0
RATE_MIN_PCT, RATE_MAX_PCT = -50.0, 30.0
MAX_MONTHS = 480                       # 40 years, same ceiling as the chat profile's goal_years
MAX_AMOUNT = 1_000_000_000             # Rs 100 crore: rejects typos, not real users
LABEL = {"en": "Illustration with assumed rates. Not a forecast.",
         "hi": "मानी गई दरों पर एक उदाहरण। यह भविष्यवाणी नहीं है।"}


def money(x):
    """Round to paise, half up (never banker's rounding)."""
    return float(Decimal(repr(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def monthly_rate(annual_rate_pct):
    return (1 + annual_rate_pct / 100) ** (1 / 12) - 1


# ------------------------------------------------------------------ closed formulas (used to cross-check)
def lump_sum_value(amount, annual_rate_pct, months):
    """Compounding model for a single amount held for `months`."""
    return amount * (1 + annual_rate_pct / 100) ** (months / 12)


def sip_value(instalment, annual_rate_pct, months):
    """Value of `months` instalments paid at the start of each month (annuity due)."""
    i = monthly_rate(annual_rate_pct)
    if i == 0:
        return instalment * months
    return instalment * ((1 + i) ** months - 1) / i * (1 + i)


# ------------------------------------------------------------------ the engine
def project(initial=0.0, monthly_sip=0.0, months=12, annual_rate_pct=DEFAULT_RATE_PCT, goal=None,
            period="custom", rate_source="user", lang="en", shocks=None):
    """Month-by-month projection: each contribution is grown separately, step by step.
    `shocks` ({month: fall_pct}) applies a one-time fall to the whole value at the end of that month (F4 stress test)."""
    i = monthly_rate(annual_rate_pct)
    value, invested = float(initial), float(initial)
    series = [{"month": 0, "invested": money(invested), "value": money(value)}]
    for mth in range(1, months + 1):
        value += monthly_sip               # instalment at the start of the month ...
        invested += monthly_sip
        value *= 1 + i                     # ... then the month's growth on everything held
        if shocks and mth in shocks:
            value *= 1 - shocks[mth] / 100
        series.append({"month": mth, "invested": money(invested), "value": money(value)})

    profit = value - invested
    out = {
        "inputs": {"initial": money(initial), "monthly_sip": money(monthly_sip), "months": months,
                   "period": period, "annual_rate_pct": annual_rate_pct, "goal": money(goal) if goal else None},
        "total_invested": money(invested),
        "future_value": money(value),
        "profit": money(profit),
        "return_pct": round(profit / invested * 100, 2) if invested else 0.0,
        "series": series,
        "goal": None,
        "assumptions": {
            "model_version": MODEL_VERSION,
            "annual_rate_pct": annual_rate_pct,
            "rate_source": rate_source,
            "monthly_rate_pct": round(i * 100, 4),
            "compounding": "Monthly, at the rate equal to the assumed annual rate.",
            "contributions": "Lump sum invested at the start. Each SIP instalment paid at the start of its month.",
            "excludes": "Taxes, fees, exit loads and inflation.",
            "label": LABEL.get(lang, LABEL["en"]),
            "calculated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    }
    if goal:
        out["goal"] = {"target": money(goal),
                       "completion_pct": round(value / goal * 100, 1),
                       "reached": value >= goal,
                       "gap": money(max(0.0, goal - value))}
    return out


# ------------------------------------------------------------------ input handling (API boundary)
def _number(d, key, default=None):
    v = d.get(key, default)
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        raise ValueError(f"{key} must be a number")
    try:
        x = float(str(v).replace(",", "").strip())
    except ValueError:
        raise ValueError(f"{key} must be a number")
    if not math.isfinite(x):
        raise ValueError(f"{key} must be a number")
    return x


def parse_inputs(d):
    """Validate a request body and return keyword arguments for `project`. Raises ValueError with a plain message."""
    if not isinstance(d, dict):
        raise ValueError("Send the inputs as a JSON object.")
    initial = _number(d, "initial", 0.0)
    monthly = _number(d, "monthly_sip", 0.0)
    for name, v in (("initial", initial), ("monthly_sip", monthly)):
        if v < 0 or v > MAX_AMOUNT:
            raise ValueError(f"{name} must be between 0 and {MAX_AMOUNT:,}.")
    if initial == 0 and monthly == 0:
        raise ValueError("Enter a lump sum, a monthly SIP, or both.")

    period = str(d.get("period") or "custom").lower()
    if period in PERIODS:
        months = PERIODS[period]
    elif period == "custom":
        m = _number(d, "months")
        if m is None:
            raise ValueError("For a custom period, give months.")
        if m != int(m) or not 1 <= m <= MAX_MONTHS:
            raise ValueError(f"months must be a whole number from 1 to {MAX_MONTHS}.")
        months = int(m)
    else:
        raise ValueError("period must be one of " + ", ".join(PERIODS) + " or custom.")

    rate = _number(d, "annual_rate_pct")
    rate_source = "user"
    if rate is None:
        rate, rate_source = DEFAULT_RATE_PCT, "default"
    if not RATE_MIN_PCT <= rate <= RATE_MAX_PCT:
        raise ValueError(f"annual_rate_pct must be between {RATE_MIN_PCT:g} and {RATE_MAX_PCT:g}.")

    goal = _number(d, "goal")
    if goal is not None and not 0 < goal <= MAX_AMOUNT:
        raise ValueError(f"goal must be above 0 and at most {MAX_AMOUNT:,}.")

    lang = d.get("lang") if d.get("lang") in LABEL else "en"
    return {"initial": initial, "monthly_sip": monthly, "months": months, "annual_rate_pct": rate,
            "goal": goal, "period": period, "rate_source": rate_source, "lang": lang}


# ------------------------------------------------------------------ AI explanation support
def _rupees(x):
    return f"Rs {round(x):,}"


def explain_prompt(res, lang_name):
    """(system, user, allowed_numbers) for the AI. The AI only restates figures computed above."""
    inp, g, months = res["inputs"], res["goal"], res["inputs"]["months"]
    when = f"{months // 12} years" if months % 12 == 0 else f"{months} months"
    plan = [f"lump sum {_rupees(inp['initial'])}" if inp["initial"] else "",
            f"monthly SIP {_rupees(inp['monthly_sip'])}" if inp["monthly_sip"] else ""]
    parts = [f"Plan: {' and '.join(p for p in plan if p)}, for {when}.",
             f"Assumed rate {inp['annual_rate_pct']:g}% a year.",
             f"Total paid in {_rupees(res['total_invested'])}. Illustrated value {_rupees(res['future_value'])}.",
             f"Difference {_rupees(res['profit'])} ({res['return_pct']:g}%)."]
    if g:
        parts.append(f"Goal {_rupees(g['target'])}: {g['completion_pct']:g}% covered, "
                     + ("reached." if g["reached"] else f"short by {_rupees(g['gap'])}."))
    system = (f"You are Saathi in the Paytm app. Reply in {lang_name}, at most 3 short sentences, simple words, for a "
              "first-time investor. Explain the projection using ONLY the numbers given, written exactly as given; "
              "add no other numbers. Say it is an illustration with an assumed rate, not a forecast. Do not promise "
              "returns, do not name funds, do not tell the user to buy, sell or withdraw.")
    allowed = {inp["initial"], inp["monthly_sip"], months, months / 12, inp["annual_rate_pct"],
               res["total_invested"], res["future_value"], res["profit"], abs(res["profit"]), res["return_pct"],
               abs(res["return_pct"])}
    if g:
        allowed |= {g["target"], g["completion_pct"], g["gap"]}
    return system, " ".join(parts), allowed


_DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_ok(text, allowed, tol=0.5):
    """True if every number in the AI's text is one the engine computed (allowing for rounding)."""
    for tok in _NUM.findall(text.translate(_DEVANAGARI)):
        v = float(tok.replace(",", ""))
        if not any(abs(v - a) <= tol for a in allowed):
            return False
    return True
