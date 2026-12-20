"""Paytm Saathi Ladder - prototype backend (v3: AI is required).

Rule of this product: if the AI is removed, it stops working. There is NO scripted offline mode.

  AI does (needs OPENAI_API_KEY or OPENAI_BASE_URL)   | Code does (deterministic, auditable)
  --------------------------------------------------+-----------------------------------------------
  Reads messy bank/UPI text (English/Hindi/mixed)   | All arithmetic: income, spend, surplus, idle cash
  and classifies every line                         | Decides which categories are "essential"
  Runs the chat, turns answers into a profile       | Clamps/validates the profile
  Writes the explanation and the panic-guard text   | Ladder sizing, SIP caps, hold rules (short goal,
                                                    |   no safety fund), panic-signal scoring
                                                    | Blocks unsafe AI text (guarantees, fund names)

Educational prototype only. Not investment advice. Transaction data here is synthetic.
The auto-SIP mandate is a MOCK.
"""
import csv
import io
import json
import os
import re
import statistics
import types
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from market_data import MarketDataError, category_for_scheme, get_market_data
import scenario_engine
from scenario_engine import calculate_decision, practice_sip, replay_sip
from signals import clamp_comfort, extract_signals

from flask import Flask, jsonify, request, send_from_directory

import goal_tracker as goals
import investment_simulator as sim
import market_alerts as market_alerts
import scenario_engine as scen
import spend
from memory_cache import TTLCache, key_of

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover
    OpenAI = None

def _load_env(path):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k:
                os.environ.setdefault(k, v)


_load_env(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

app = Flask(__name__, static_folder="static")
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini") or "gpt-4o-mini"
BASE_URL = (os.getenv("OPENAI_BASE_URL") or "").strip() or "https://api.openai.com/v1"
API_KEY = (os.getenv("OPENAI_API_KEY") or "").strip()
HAS_CUSTOM_BASE_URL = bool((os.getenv("OPENAI_BASE_URL") or "").strip())
client = OpenAI(api_key=API_KEY or "not-needed", base_url=BASE_URL) if (OpenAI and (API_KEY or HAS_CUSTOM_BASE_URL)) else None
SAMPLE = os.path.join(os.path.dirname(__file__), "sample_data", "transactions.csv")
LANG_NAME = {"en": "English", "hi": "Hindi (Devanagari script)"}
SAFETY_MONTHS = 3          # emergency fund = 3 months of essential spending
MIN_GOAL_YEARS = 3         # money needed sooner than this stays in FD / liquid savings
MAX_CHAT_TURNS = 3


class AIUnavailable(Exception):
    """The AI could not be reached, or its answer was unusable or blocked. The product stops here."""


@app.errorhandler(AIUnavailable)
def _ai_down(e):
    return jsonify({"error": "Saathi's AI is not available right now, so Saathi cannot continue. "
                             f"Please try again. ({e})", "ai_unavailable": True}), 503


def _ask(system, messages, max_tokens=400):
    if not client:
        raise AIUnavailable("no OPENAI_API_KEY set")
    try:
        r = client.chat.completions.create(
            model=MODEL,
            max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, *messages],
        )
        return (r.choices[0].message.content or "").strip()
    except Exception as e:  # network, auth, rate limit ...
        app.logger.warning("LLM call failed: %s", e)
        raise AIUnavailable("AI call failed")


# ---------------------------------------------------------------- output guardrail
BANNED = re.compile(
    r"guarante|assured return|risk[- ]?free|no risk|will (?:recover|rise|bounce|go up|double)|definitely|"
    r"sure[- ]?shot|buy now|sell now|\b(?:nippon|parag parikh|ppfas|mirae|motilal|quant|\buti\b|franklin|"
    r"aditya birla|sbi mutual|hdfc mutual|icici prudential|axis mutual|kotak mutual|tata mutual|dsp)\b|"
    r"गारंटी|जोखिम[- ]?मुक्त|बिना जोखिम", re.I)


def safe_text(text):
    return bool(text) and not BANNED.search(text)


def ai_text(system, user, max_tokens=300):
    """AI-written message that must pass the guardrail (one retry), else the product stops."""
    for _ in range(2):
        t = _ask(system, [{"role": "user", "content": user}], max_tokens)
        if safe_text(t):
            return t
        app.logger.warning("AI text blocked by guardrail")
    raise AIUnavailable("reply blocked by the safety filter")


def rs(n):
    return f"Rs {n:,.0f}"


def _num(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(default)


# ------------------------------------------------------------------ 1. AI reads the transactions
CATS = ["salary", "other_income", "rent", "emi", "utilities", "telecom", "groceries", "food_delivery",
        "transport", "shopping", "entertainment", "health", "education", "transfer", "investment",
        "cash", "fd_maturity", "gold", "other",
        "luxury_goods", "vehicle", "dining_out", "gadgets", "speculative_transfer"]   # F8 finer categories
ESSENTIAL = {"rent", "emi", "utilities", "telecom", "groceries", "transport", "health", "education"}
CLASSIFY_SYSTEM = (
    "You classify Indian bank and UPI transaction descriptions. They may be English, Hindi (Devanagari) "
    "or mixed, with noisy reference codes. Return ONLY a JSON array, no prose, one object per input in the "
    'same order: {"i": <index>, "cat": <one of: ' + ", ".join(CATS) + '>, "label": <clean name, max 3 words, '
    "identical for the same merchant or bill every month>}. Salary credits = salary. Rent = rent. Loan EMI or "
    "ACH debit = emi. Electricity, water, gas, broadband, DTH = utilities. Mobile recharge = telecom. "
    "FD maturity, fixed-deposit closure/credit or FD maturity credit = fd_maturity. "
    "Person-to-person transfers = transfer. Restaurants, cafes, dhabas, bars = dining_out (food delivery apps "
    "stay food_delivery). Watches, jewellery, handbags, designer brands = luxury_goods. Buying, upgrading or "
    "accessorising a car or bike = vehicle (fuel stays transport, a loan EMI stays emi). Phones, laptops and "
    "electronics = gadgets. Betting, fantasy games, rummy, crypto or trading-app top-ups = speculative_transfer. "
    "If unsure use other. Never invent categories.")
CLASSIFY_CACHE = TTLCache(ttl_seconds=1800)   # same statement read again (F8, F9) costs no extra AI call
LAST_STATEMENT = TTLCache(ttl_seconds=1800, max_items=1)


def _json_array(text):
    s, e = text.find("["), text.rfind("]")
    if s < 0 or e <= s:
        raise ValueError("no array")
    return json.loads(text[s:e + 1])


def classify_transactions(descs, chunk=70, cap=160):
    """AI step. Returns {description: {cat, label}}. Amounts never pass through the AI."""
    uniq = sorted(set(descs))[:cap]
    ck = key_of(MODEL, BASE_URL, uniq)
    cached = CLASSIFY_CACHE.get(ck)
    if cached is not None:
        return dict(cached)
    out = {}
    for k in range(0, len(uniq), chunk):
        part = uniq[k:k + chunk]
        payload = json.dumps([{"i": i, "d": d} for i, d in enumerate(part)], ensure_ascii=False)
        items = None
        for _ in range(2):
            try:
                items = _json_array(_ask(CLASSIFY_SYSTEM, [{"role": "user", "content": payload}], 3000))
                break
            except (ValueError, json.JSONDecodeError):
                continue
        if items is None:
            raise AIUnavailable("could not read the AI's classification")
        got = 0
        for it in items:
            try:
                d = part[int(it["i"])]
            except (KeyError, ValueError, IndexError, TypeError):
                continue
            cat = it.get("cat") if it.get("cat") in CATS else "other"
            label = re.sub(r"\s+", " ", str(it.get("label") or d))[:30].strip() or "Other"
            out[d] = {"cat": cat, "label": label}
            got += 1
        if got < len(part) * 0.5:
            raise AIUnavailable("the AI classified too few lines")
    CLASSIFY_CACHE.set(ck, dict(out))
    return out


def parse_csv(text):
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        rows.append({"date": date.fromisoformat(r["date"]), "desc": r["description"].strip(),
                     "amount": float(r["amount"]), "balance": float(r["balance"])})
    rows.sort(key=lambda x: x["date"])
    if not rows:
        raise ValueError("no rows")
    return rows


def analyze_rows(rows, cls):
    """Pure arithmetic on AI-classified rows. The AI supplies categories, never numbers."""
    def info(r):
        return cls.get(r["desc"], {"cat": "other", "label": r["desc"][:30]})

    by_month = defaultdict(lambda: {"salary": 0.0, "out": 0.0, "ess": 0.0, "sal_day": None, "sal_amt": 0.0})
    cat_out = defaultdict(float)
    for r in rows:
        m, i = by_month[(r["date"].year, r["date"].month)], info(r)
        if r["amount"] > 0:
            if i["cat"] == "salary":
                m["salary"] += r["amount"]
                if r["amount"] > m["sal_amt"]:
                    m["sal_amt"], m["sal_day"] = r["amount"], r["date"].day
        else:
            a = -r["amount"]
            m["out"] += a
            cat_out[i["cat"]] += a
            if i["cat"] in ESSENTIAL:
                m["ess"] += a
    n = len(by_month)
    if not any(m["salary"] for m in by_month.values()):
        raise ValueError("no salary credit was found in this statement")
    avg_in = sum(m["salary"] for m in by_month.values()) / n
    avg_out = sum(m["out"] for m in by_month.values()) / n
    essential = sum(m["ess"] for m in by_month.values()) / n
    salary_day = int(statistics.median(m["sal_day"] for m in by_month.values() if m["sal_day"]))

    groups = defaultdict(list)
    for r in rows:
        if r["amount"] < 0:
            groups[info(r)["label"].upper()].append(((r["date"].year, r["date"].month), -r["amount"]))
    fixed = []
    for k, v in groups.items():
        if len({mm for mm, _ in v}) >= n and len(v) <= n + 1:
            amts = [a for _, a in v]
            if statistics.pstdev(amts) <= 0.2 * statistics.mean(amts):
                fixed.append({"name": k.title(), "amount": round(statistics.mean(amts) * len(v) / n)})
    fixed.sort(key=lambda x: -x["amount"])

    seen = {}
    for r in rows:
        i = info(r)
        s = seen.setdefault(i["label"], {"raw": r["desc"], "label": i["label"], "cat": i["cat"], "total": 0.0})
        s["total"] += abs(r["amount"])
    understood = sorted(seen.values(), key=lambda x: -x["total"])[:10]
    for u in understood:
        u["total"] = round(u["total"])

    daily = {r["date"]: r["balance"] for r in rows}
    series, last, d = [], rows[0]["balance"], rows[0]["date"]
    while d <= rows[-1]["date"]:
        last = daily.get(d, last)
        series.append({"d": d.isoformat(), "b": round(last)})
        d += timedelta(days=1)

    latest = rows[-1]["balance"]
    buffer = SAFETY_MONTHS * essential
    idle = max(0.0, latest - buffer)
    return {
        "months": n, "avg_income": round(avg_in), "avg_outflow": round(avg_out),
        "surplus": round(max(0.0, avg_in - avg_out)), "salary_day": salary_day, "fixed": fixed[:5],
        "essential_monthly": round(essential), "safety_months": SAFETY_MONTHS,
        "latest_balance": round(latest), "buffer": round(buffer), "idle": round(idle),
        "cushion_ok": idle > 0, "categories": {k: round(v / n) for k, v in sorted(cat_out.items(), key=lambda x: -x[1])},
        "understood": understood, "series": series,
    }


def explain_analysis(a, lang):
    facts = {k: v for k, v in a.items() if k not in ("series", "understood", "categories")}
    system = (f"You are Saathi in the Paytm app. Reply in {LANG_NAME.get(lang, 'English')}, 3 short sentences, "
              "very simple words. Explain what the numbers show: salary, what is left each month, the "
              f"{SAFETY_MONTHS}-month safety fund kept aside first, and the idle money beyond it. If idle money is 0, "
              "say the first step is to build the safety fund. Do not recommend funds or promise returns.")
    return ai_text(system, f"Facts from the user's consented transactions: {json.dumps(facts, ensure_ascii=False)}")


@app.post("/api/analyze")
def analyze():
    lang = request.form.get("lang", "en")
    try:
        f = request.files.get("file")
        text = f.read().decode("utf-8-sig") if f else open(SAMPLE, encoding="utf-8").read()
        rows = parse_csv(text)
    except Exception as e:
        return jsonify({"error": f"Could not read the statement: {e}. Use columns date, description, amount, balance."}), 400
    cls = classify_transactions([r["desc"] for r in rows])      # AI
    try:
        a = analyze_rows(rows, cls)                              # code
    except ValueError as e:
        return jsonify({"error": f"Could not analyse the statement: {e}."}), 400
    LAST_STATEMENT.set("text", {"text": text, "source": "uploaded" if f else "sample"})   # memory only, 30 min
    return jsonify({"analysis": a, "message": explain_analysis(a, lang), "mode": "ai"})


def fd_maturity_split(rows, cls, reference_date=None):
    """Code computes the maturity split; the caller decides whether to show it."""
    latest = reference_date or rows[-1]["date"]
    cutoff = latest - timedelta(days=30)
    maturity = 0.0
    maturity_date = None
    for r in rows:
        info = cls.get(r["desc"], {"cat": "other", "label": r["desc"][:30]})
        if r["amount"] > 0 and info["cat"] == "fd_maturity" and cutoff <= r["date"] <= latest:
            maturity += r["amount"]
            maturity_date = r["date"]
    if maturity <= 0:
        return None

    try:
        analysis = analyze_rows(rows, cls)
        surplus = float(analysis["surplus"])
        ceiling = surplus * 0.30
    except ValueError:
        surplus = 0.0
        ceiling = 0.0

    rung1 = min(maturity * 0.10, ceiling, 10000.0)
    rung1 = int(rung1 // 100 * 100)   # round DOWN to Rs 100 so it never exceeds the ceiling
    rung1 = max(0, min(rung1, int(maturity)))
    return {
        "maturity_amount": round(maturity),
        "maturity_date": maturity_date.isoformat(),
        "rung1_amount": rung1,
        "fd_amount": round(maturity - rung1),
        "monthly_surplus": round(surplus),
        "safe_ceiling": round(ceiling),
    }


@app.post("/api/moment")
def moment():
    d = request.get_json(force=True)
    lang = d.get("lang", "en")
    if d.get("consent") is not True:
        return jsonify({"consent": False, "detected": False, "message": None, "mode": "none"})

    try:
        rows = parse_csv(open(SAMPLE, encoding="utf-8").read())
    except Exception as e:
        return jsonify({"error": f"Could not read the statement: {e}"}), 400

    cls = classify_transactions([r["desc"] for r in rows])
    split = fd_maturity_split(rows, cls)
    if not split:
        return jsonify({"consent": True, "detected": False, "message": None, "mode": "none"})

    offer = ai_text(
        f"You are Saathi. Reply in {LANG_NAME.get(lang, 'English')}, 2 short sentences. "
        "Use only the computed maturity, FD and Rung 1 amounts below. Do not promise returns.",
        json.dumps(split, ensure_ascii=False),
        200,
    )
    return jsonify({"consent": True, "detected": True, "mode": "ai",
                    "offer": offer, "split": split,
                    "label": "Your FD matured. What next?"})


# ------------------------------------------------------------------ 2. chat (AI required)
CHAT_SYSTEM = """You are Saathi, a friendly money guide inside the Paytm app for people who only used
FDs, gold and savings and fear markets. Reply in {lang} (the user may write Hindi, English or Hinglish),
1-3 short, simple sentences.
We ALREADY know from the user's consented transactions: {facts}. Never ask for those again.
Ask only ONE question: what the money is for and in how many years they need it.
Never name funds, never promise returns, never say buy or sell.
{force}When you have both answers, end with one final line, exactly:
PROFILE_JSON: {{"comfort": <1-5, 1=very fearful, 5=comfortable>, "goal": "<short text>", "goal_years": <number>}}"""


def clean_profile(d):
    return {"comfort": max(1, min(5, int(_num(d.get("comfort"), 2)))),
            "goal": str(d.get("goal") or "savings goal")[:60],
            "goal_years": max(0.5, min(40.0, _num(d.get("goal_years"), 5)))}


@app.post("/api/chat")
def chat():
    d = request.get_json(force=True)
    lang, msgs, a = d.get("lang", "en"), d.get("messages", []), d.get("analysis") or {}
    n_user = sum(1 for m in msgs if m.get("role") == "user")
    force = ("You have enough information. Ask nothing more: write one friendly closing sentence and the "
             "PROFILE_JSON line now, using your best estimate.\n") if n_user >= MAX_CHAT_TURNS else ""
    facts = (f"income {rs(a.get('avg_income', 0))}/month, surplus {rs(a.get('surplus', 0))}/month, "
             f"idle cash {rs(a.get('idle', 0))}")
    hist = msgs if (msgs and msgs[0]["role"] == "user") else [{"role": "user", "content": "Hi"}] + msgs
    system = CHAT_SYSTEM.format(lang=LANG_NAME.get(lang, "English"), facts=facts, force=force)
    text = _ask(system, hist, 400)
    m = re.search(r"PROFILE_JSON:\s*(\{.*\})", text, re.S)
    profile = None
    if m:
        try:
            profile = clean_profile(json.loads(m.group(1)))
        except (json.JSONDecodeError, TypeError, AttributeError):
            profile = None
        text = text[: m.start()].strip()
    if force and not profile:
        raise AIUnavailable("the AI did not return a profile")
    if not text:
        text = "धन्यवाद, यह रही आपकी सीढ़ी।" if lang == "hi" else "Thanks, here is your ladder."
    if not safe_text(text):
        raise AIUnavailable("reply blocked by the safety filter")
    return jsonify({"reply": text, "profile": profile, "mode": "ai"})


# ------------------------------------------------------------------ 3. plan (rules, auditable)
LADDER = [
    {"name": "Rung 1: Test the water", "months": "Months 1-3", "up": 1.0,
     "mix": {"Low-volatility (liquid / arbitrage)": 100}},
    {"name": "Rung 2: Get comfortable", "months": "Months 4-9", "up": 1.5,
     "mix": {"Low-volatility (liquid / arbitrage)": 70, "Balanced / hybrid": 30}},
    {"name": "Rung 3: Grow steadily", "months": "Months 10-18", "up": 2.0,
     "mix": {"Low-volatility (liquid / arbitrage)": 50, "Balanced / hybrid": 30, "Broad index fund": 20}},
]
BETA = {"Low-volatility (liquid / arbitrage)": 0.05, "Balanced / hybrid": 0.4, "Broad index fund": 1.0}
HI = {
    "Rung 1: Test the water": "पहली सीढ़ी: पानी में पैर डालें", "Rung 2: Get comfortable": "दूसरी सीढ़ी: सहज बनें",
    "Rung 3: Grow steadily": "तीसरी सीढ़ी: धीरे-धीरे बढ़ें",
    "Months 1-3": "महीने 1-3", "Months 4-9": "महीने 4-9", "Months 10-18": "महीने 10-18",
    "Low-volatility (liquid / arbitrage)": "कम उतार-चढ़ाव (लिक्विड / आर्बिट्राज)",
    "Balanced / hybrid": "संतुलित / हाइब्रिड", "Broad index fund": "ब्रॉड इंडेक्स फंड",
    "rule": "तभी ऊपर की सीढ़ी चढ़ें जब सहज महसूस करें। कभी भी रोकें या एक सीढ़ी नीचे आएँ।",
}
RULE_EN = "Move up a rung only when you feel comfortable. Pause or step back any time."
HOLD = {
    "practice_required": {
        "en": "Complete the no-money Practice SIP and stay calm to unlock Rung 1.",
        "hi": "पहली सीढ़ी खोलने के लिए बिना पैसे वाली SIP प्रैक्टिस पूरी करें और शांत रहें।"},
    "short_goal": {
        "en": f"Money you need within {MIN_GOAL_YEARS} years is best kept in an FD or liquid savings, where it is safe "
              "and easy to withdraw. Saathi will be here when you have money for a longer goal.",
        "hi": f"जो पैसा {MIN_GOAL_YEARS} साल के अंदर चाहिए, उसे FD या लिक्विड बचत में रखना बेहतर है, जहाँ वह सुरक्षित "
              "और आसानी से निकल सके। लंबे लक्ष्य के लिए पैसा हो तो साथी यहीं है।"},
    "no_cushion": {
        "en": f"First, build a safety fund of {SAFETY_MONTHS} months of essential spending. Saathi will help you "
              "invest once that is in place.",
        "hi": f"पहले {SAFETY_MONTHS} महीने के ज़रूरी खर्च का सुरक्षित फंड बनाइए। वह बन जाए तो साथी निवेश में मदद करेगा।"},
}


def rung_exposure(i):
    total = sum(Decimal(w) / Decimal(100) * Decimal(str(BETA[k])) for k, w in LADDER[i]["mix"].items())
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def build_plan(p, lang="en"):
    years = _num(p.get("goal_years"), 5)
    hold = None
    if years < MIN_GOAL_YEARS:
        hold = "short_goal"
    elif p.get("idle") is not None and _num(p.get("idle"), 1) <= 0:
        hold = "no_cushion"
    elif not scenario_engine.PRACTICE_UNLOCKED:
        hold = "practice_required"
    if hold:
        msg = HOLD[hold]["hi" if lang == "hi" else "en"]
        return {"hold": hold, "message": msg, "rungs": [], "start_sip": 0, "safe_ceiling": 0,
                "labels": {}, "rule": msg}
    comfort = max(1, min(5, int(_num(p.get("comfort"), 2))))
    surplus = max(0.0, _num(p.get("monthly_surplus"), 5000))
    start = 500 if comfort <= 2 else 1000
    start = min(start, max(100, int(surplus * 0.3 // 100 * 100)))
    rungs = []
    for i, r in enumerate(LADDER):
        sip = int(round(start * r["up"] / 50) * 50)
        rungs.append({**r, "sip": sip, "exposure": rung_exposure(i)})
    ceiling = int(surplus * 0.3 // 100 * 100)
    if lang == "hi":
        rungs = [{**r, "name": HI[r["name"]], "months": HI[r["months"]]} for r in rungs]
    labels = {k: (HI[k] if lang == "hi" else k) for k in BETA}
    return {"hold": None, "rungs": rungs, "start_sip": start, "safe_ceiling": ceiling, "labels": labels,
            "rule": HI["rule"] if lang == "hi" else RULE_EN}


@app.post("/api/plan")
def plan():
    d = request.get_json(force=True)
    return jsonify(build_plan(d.get("profile", {}), d.get("lang", "en")))


# ------------------------------------------------------------------ 4. auto-SIP (MOCK)
@app.post("/api/autosip")
def autosip():
    d = request.get_json(force=True)
    day = max(1, min(28, int(_num(d.get("salary_day"), 1)) + 1))  # the day after salary lands
    today = date.today()
    nxt = date(today.year, today.month, day)
    if nxt <= today:
        nxt = date(today.year + (today.month == 12), (today.month % 12) + 1, day)
    return jsonify({
        "mandate_id": "DEMO-" + uuid.uuid4().hex[:8].upper(),
        "amount": int(_num(d.get("amount"), 500)), "day": day, "first_debit": nxt.isoformat(), "mock": True,
        "note": "Mock mandate for the prototype. Production would use UPI AutoPay via the licensed partner, with explicit user consent."})


# ------------------------------------------------------------------ 5. panic guard
@app.post("/api/guard")
def guard():
    d = request.get_json(force=True)
    p, lang = d.get("profile", {}), d.get("lang", "en")
    dip = _num(d.get("dip_pct"), 8)
    invested = _num(d.get("invested"), 6000)
    rung = max(0, min(2, int(_num(d.get("rung"), 0))))
    sig = d.get("signals", {})
    loss = invested * rung_exposure(rung) * dip / 100
    years = _num(p.get("goal_years"), 5)
    goal = p.get("goal", "your goal")

    hi = lang == "hi"
    opens = int(_num(sig.get("opens_today"), 0))
    score, reasons = 0, []
    if dip >= 5:
        score += 1; reasons.append(f"बाजार {dip:g}% गिरा" if hi else f"market down {dip:g}%")
    if opens >= 4:
        score += 2; reasons.append(f"आज ऐप {opens} बार खोला" if hi else f"opened the app {opens} times today")
    if sig.get("redeem_started"):
        score += 3; reasons.append("रिडेम्पशन शुरू किया" if hi else "started a redemption")
    if int(_num(p.get("comfort"), 2)) <= 2:
        score += 1; reasons.append("गिरावट से घबराहट बताई थी" if hi else "told us they feel nervous about falls")
    risk = "high" if score >= 4 else ("watch" if score >= 2 else "calm")
    safety_intact = p.get("safety_fund_intact", p.get("cushion_ok"))
    if safety_intact is None:
        safety_intact = p.get("idle") is not None and _num(p.get("idle"), 0) > 0
    if years < 1.5:
        guide = {"decision": "human", "actions": ["human"],
                 "reason": "यह पैसा जल्द चाहिए हो सकता है।" if hi else "This money may be needed soon."}
    elif not safety_intact:
        guide = {"decision": "human", "actions": ["human"],
                 "reason": "फैसले से पहले सुरक्षित फंड फिर बनाइए।" if hi else "Rebuild the safety fund before making a decision."}
    elif years >= MIN_GOAL_YEARS:
        guide = {"decision": "hold", "actions": ["hold", "pause_sip"],
                 "reason": "लक्ष्य तुरंत नहीं है और सुरक्षित फंड मौजूद है।" if hi else
                 "Your goal is not immediate and your safety fund is intact."}
    else:
        guide = {"decision": "human", "actions": ["human"],
                 "reason": "लक्ष्य 3 साल से कम दूर है; मानव सहायता से बात करें।" if hi else
                 "Your goal is less than 3 years away; talk with a human."}

    msg = None
    if risk != "calm" or sig.get("redeem_started"):   # a redemption attempt always gets an AI explanation
        msg = ai_text(
            f"You are Saathi in the Paytm app. Reply in {LANG_NAME.get(lang, 'English')}, 3 short sentences, "
            "simple words. The user may be about to sell in a panic. Use their own numbers, be honest that "
            "markets can fall further, do not promise returns, do not name funds. Offer 'pause the SIP "
            "instead of selling' as a gentle option. Never pressure them.",
            f"Market fell {dip:g}%. Invested {rs(invested)}, shows {rs(loss)} lower. Goal: {goal}, "
            f"{years:g} years away. Signals: {', '.join(reasons)}.")
    return jsonify({"risk": risk, "score": score, "reasons": reasons, "loss": round(loss),
                    "after": round(invested - loss), "message": msg, "mode": "ai" if msg else "none",
                    "actions": ["keep", "pause", "human"] if risk != "calm" else [],
                    "guide": {**guide, "change_rupees": round(loss),
                              "goal_years": years, "safety_fund_intact": bool(safety_intact)}})


# ------------------------------------------------------------------ F1. investment calculator
@app.post("/api/simulator/calculate")
def simulator_calculate():
    """Code computes the projection (works without AI). With "explain": true the AI explains it, quoting only
    computed figures; if it cannot, the explanation stops like every other AI step."""
    d = request.get_json(silent=True)
    try:
        res = sim.project(**sim.parse_inputs(d))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    if isinstance(d, dict) and d.get("explain"):
        res["explanation"] = _explain(*sim.explain_prompt(res, LANG_NAME.get(d.get("lang"), "English")))
    return jsonify(res)


def _explain(system, user, allowed, accept=None):
    """AI explanation of computed results: must pass the guardrail AND quote only computed numbers (one retry).
    `accept(text)` can add a format check (for example the two-line STYLE/NOTE reply of F8)."""
    for _ in range(2):
        t = _ask(system, [{"role": "user", "content": user}], 300)
        if safe_text(t) and sim.numbers_ok(t, allowed) and (accept is None or accept(t)):
            return t
        app.logger.warning("AI explanation blocked: unsafe wording or a number the engine did not compute")
    raise AIUnavailable("explanation blocked by the safety filter")


# ------------------------------------------------------------------ F4. scenario graph
@app.post("/api/simulator/scenarios")
def simulator_scenarios():
    """Positive, neutral, negative and stress paths (code). The browser redraws with the same maths in
    static/scenarios.js; this route gives the first draw, the assumptions, and the optional AI explanation."""
    d = request.get_json(silent=True)
    try:
        res = scen.scenarios(**scen.parse_inputs(d))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    if isinstance(d, dict) and d.get("explain"):
        res["explanation"] = _explain(*scen.explain_prompt(res, LANG_NAME.get(d.get("lang"), "English")))
    return jsonify(res)


@app.post("/api/simulator/history")
def simulator_history():
    """F4 + F2: the user's SIP replayed on real NAVs, plus volatility, drawdown and history-sized assumptions.
    Takes no assumed rate, so changing an assumption can never change the history. Never uses the sample."""
    d = request.get_json(silent=True) or {}
    try:
        x = sim.parse_inputs({k: d.get(k) for k in ("initial", "monthly_sip", "period", "months") if k in d})
        code = str(d.get("scheme_code") or "119063")
        category_for_scheme(code)
    except (ValueError, MarketDataError) as e:
        return jsonify({"error": str(e)}), 400
    try:
        return jsonify(scen.real_history(code, x["initial"], x["monthly_sip"], x["months"]))
    except (ValueError, MarketDataError) as e:
        return jsonify({"error": str(e), "history_unavailable": True}), 503


@app.post("/api/simulator/range")
def simulator_range():
    """F4 optional: Monte Carlo range around the neutral rate (code only, seeded, never a probability)."""
    d = request.get_json(silent=True) or {}
    try:
        x = sim.parse_inputs({k: d.get(k) for k in ("initial", "monthly_sip", "period", "months", "annual_rate_pct")
                              if k in d})
        res = scen.monte_carlo(x["initial"], x["monthly_sip"], x["months"], x["annual_rate_pct"],
                               _num(d.get("volatility_pct"), scen.DEFAULT_VOL_PCT))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(res)


@app.post("/api/saathi/explain-simulation")
def explain_simulation():
    d = request.get_json(silent=True) or {}
    question = str(d.get("question") or "").strip()[:500]
    if not question:
        return jsonify({"error": "Ask a question about the simulator."}), 400
    inputs = d.get("inputs") if isinstance(d.get("inputs"), dict) else {}
    body = {
        "initial": inputs.get("initial", 0),
        "monthly_sip": inputs.get("monthly_sip", 500),
        "months": inputs.get("months", 12),
        "period": "custom",
        "goal": inputs.get("goal"),
        "rates": inputs.get("rates") or scen.DEFAULT_RATES,
        "stress": inputs.get("stress") or {},
        "lang": d.get("lang", "en"),
    }
    amounts = re.findall(r"(?:₹|rs\.?\s*)\s*([\d,]+(?:\.\d+)?)", question, re.I)
    if amounts:
        amount = float(amounts[0].replace(",", ""))
        if re.search(r"\b(month|monthly|sip)\b", question, re.I):
            body["monthly_sip"] = amount
        elif re.search(r"\b(today|lump.?sum|one.?time)\b", question, re.I):
            body["initial"], body["monthly_sip"] = amount, 0
    period = re.search(r"\b(\d+)\s*(months?|years?)\b", question, re.I)
    words = {"one": 1, "two": 2, "three": 3, "five": 5}
    word_period = re.search(r"\b(one|two|three|five)\s+years?\b", question, re.I)
    if period:
        count, unit = int(period.group(1)), period.group(2).lower()
        body["months"] = count * (12 if unit.startswith("year") else 1)
    elif word_period:
        body["months"] = words[word_period.group(1).lower()] * 12
    fall = re.search(r"\b(?:fall|drop|declin)\w*\D{0,20}(\d+(?:\.\d+)?)\s*%", question, re.I)
    if fall:
        body["stress"] = {"fall_pct": float(fall.group(1)),
                          "month": max(1, int(body["months"]) // 2)}
    try:
        result = scen.scenarios(**scen.parse_inputs(body))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    system, facts, allowed = scen.explain_prompt(result, LANG_NAME.get(body["lang"], "English"))
    system = system.replace("Explain what the graph shows:", "Answer the user's question using the graph facts:")
    answer = _explain(system, f"Question: {question}\nComputed graph facts: {facts}", allowed)
    return jsonify({"answer": answer, "inputs": result["inputs"], "scenarios": result["scenarios"],
                    "label": result["assumptions"]["label"], "mode": "ai"})


@app.post("/api/alerts/preferences")
def alert_preferences():
    try:
        prefs = market_alerts.STORE.update_preferences(request.get_json(silent=True))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"preferences": prefs})


@app.get("/api/alerts")
def alerts_list():
    result = market_alerts.build_alerts()
    if result.get("error"):
        return jsonify(result), 503
    lang = request.args.get("lang", "en")
    for alert in result["alerts"]:
        if alert["type"] == "nav_fall":
            facts = (f"Verified NAV change {alert['change_pct']:g}%, reference NAV "
                     f"{alert['reference_nav']:g}, current NAV {alert['latest_nav']:g}.")
            allowed = {abs(alert["change_pct"]), alert["reference_nav"], alert["latest_nav"]}
        elif alert["type"] == "benchmark_fall":
            facts = (f"Verified benchmark ({alert['benchmark']}) is {alert['change_pct']:g}% below its highest NAV of "
                     f"the last {alert['window_days']} days ({alert['peak_nav']:g}); latest NAV {alert['latest_nav']:g}.")
            allowed = {abs(alert["change_pct"]), alert["peak_nav"], alert["latest_nav"], alert["window_days"]}
        elif alert["type"] == "value_threshold":
            facts = (f"Computed current value Rs {alert['current_value']:g}, user threshold "
                     f"Rs {alert['threshold']:g}.")
            allowed = {alert["current_value"], alert["threshold"]}
        else:
            facts = f"New verified NAV data is available. Current NAV {alert['latest_nav']:g}."
            allowed = {alert["latest_nav"]}
        alert["explanation"] = _explain(
            f"You are Saathi. Reply in {LANG_NAME.get(lang, 'English')}, 2 calm short sentences. "
            "Explain this verified change without implying permanent loss, state uncertainty, and say the cause "
            "is unknown. Use only supplied numbers. Do not promise returns or name funds.",
            facts,
            allowed,
        )
    return jsonify(result)


# ------------------------------------------------------------------ F6. goal tracker (routes live in goal_tracker.py)
app.register_blueprint(goals.make_blueprint(_explain, LANG_NAME))


@app.post("/api/goals/<gid>/impact")
def goal_impact(gid):
    stored = goals.STORE.get(gid)
    if not stored:
        return jsonify({"error": "No goal with that id."}), 404
    body = request.get_json(silent=True) or {}
    try:
        rates = goals.parse_rates(body.get("rates"))
        projected = goals.project_goal(stored, rates)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    current_value = float(projected["projected_value"] if projected["projected_value"] is not None
                          else projected["progress"]["saved"])
    snapshot = {
        "value": current_value,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "gap": float(projected["progress"]["remaining"]),
        "rates": rates,
    }
    previous = market_alerts.STORE.goal_snapshot(gid)
    previous_value = previous.get("value") if previous else None
    changed = previous_value is not None and abs(current_value - float(previous_value)) >= 0.01
    result = {
        "goal_id": gid,
        "changed": changed,
        "previous": previous,
        "current": snapshot,
        "goal": {"name": stored["name"], "target": stored["target"],
                 "remaining": projected["progress"]["remaining"],
                 "paths": projected["paths"], "monthly": stored["monthly"],
                 "target_date": stored["target_date"]},
    }
    if changed:
        paths = {key: value["value_at_deadline"] for key, value in projected["paths"].items()}
        vals = [current_value, float(previous_value), float(projected["progress"]["remaining"]),
                float(stored["target"]), float(stored["monthly"])]
        vals.extend(float(v) for v in paths.values())
        facts = {
            "previous_projection": previous_value,
            "current_projection": current_value,
            "goal_target": stored["target"],
            "remaining_gap": projected["progress"]["remaining"],
            "path_values": paths,
            "monthly_contribution": stored["monthly"],
        }
        result["explanation"] = _explain(
            f"You are Saathi. Reply in {LANG_NAME.get(body.get('lang'), 'English')}, 2 calm sentences. "
            "Explain the changed projection using only supplied computed numbers. Do not frighten, "
            "promise returns, or name funds. Say the result depends on assumptions.",
            json.dumps(facts, ensure_ascii=False),
            set(vals),
        )
    # Saved only now: if the explanation failed (503), the change is still reported on the next check.
    market_alerts.STORE.goal_snapshot(gid, snapshot)
    return jsonify(result)


# ------------------------------------------------------------------ F8 spending mirror, F9 weekly check-in (spend.py)
def _load_rows(f):
    """An uploaded file, else the statement last analysed (memory, 30 min), else the sample."""
    if f:
        return parse_csv(f.read().decode("utf-8-sig")), "uploaded"
    last = LAST_STATEMENT.get("text")
    if last:
        return parse_csv(last["text"]), "last_analysed"
    return parse_csv(open(SAMPLE, encoding="utf-8").read()), "sample"


app.register_blueprint(spend.make_blueprint(types.SimpleNamespace(
    load_rows=_load_rows, classify=classify_transactions, explain=_explain, lang_names=LANG_NAME)))


@app.post("/api/consent/withdraw")
def consent_withdraw():
    """One-tap withdrawal of the "read my transactions" / "analyse my spending" consent: forget the statement
    text and the AI's reading of it now, instead of waiting for the 30-minute expiry. Nothing else is kept."""
    CLASSIFY_CACHE.clear()
    LAST_STATEMENT.clear()
    return jsonify({"withdrawn": True, "forgotten": ["statement", "classification"]})


@app.get("/api/status")
def status():
    return jsonify({"ai": client is not None, "model": MODEL})


@app.route("/api/market-data", methods=["GET", "POST"])
@app.route("/api/market", methods=["GET", "POST"])
def market_data():
    if request.method == "POST":
        d = request.get_json(silent=True) or {}
        raw_codes = d.get("scheme_codes") or d.get("codes")
    else:
        raw_codes = request.args.get("codes")
    codes = None
    if isinstance(raw_codes, str):
        codes = [code.strip() for code in raw_codes.split(",") if code.strip()]
    elif isinstance(raw_codes, list):
        codes = [str(code).strip() for code in raw_codes if str(code).strip()]
    try:
        return jsonify(get_market_data(codes=codes))
    except MarketDataError as e:
        return jsonify({"error": str(e), "ai_unavailable": False}), 503


@app.post("/api/simulate")
def simulate():
    d = request.get_json(force=True)
    lang = d.get("lang", "en")
    try:
        result = replay_sip(
            d.get("sip_amount", d.get("sip", 500)),
            d.get("start_date"),
            d.get("scenario", "covid_2020"),
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    computed = {
        "sip": result["sip_amount"],
        "dip_date": result["dip_date"],
        "lines": [
            {"name": line["name"], "contributed": line["contributed"],
             "final_value": line["final_value"], "profit_loss": line["profit_loss"],
             "max_drawdown_pct": line["max_drawdown_pct"]}
            for line in result["lines"]
        ],
    }
    story = ai_text(
        f"You are Saathi. Reply in {LANG_NAME.get(lang, 'English')}, exactly 3 short sentences. "
        "Use only the computed rupee values given below. Do not promise returns or name funds.",
        json.dumps(computed, ensure_ascii=False),
        300,
    )
    result["story"] = story
    result["mode"] = "ai"
    return jsonify(result)


@app.post("/api/decision")
def decision():
    d = request.get_json(force=True)
    lang = d.get("lang", "en")
    try:
        result = calculate_decision(
            d.get("sip_amount", d.get("sip", 500)),
            d.get("start_date"),
            d.get("scenario", "covid_2020"),
            d.get("choice"),
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    outcome = result["outcome"]
    reaction = ai_text(
        f"You are Saathi. Reply in {LANG_NAME.get(lang, 'English')}, exactly 2 kind short sentences. "
        "Use only the computed rupee values given below. Do not blame, promise returns, or name funds.",
        json.dumps({
            "choice": result["choice"],
            "dip_date": result["dip_date"],
            "contributed": outcome["contributed"],
            "final_value": outcome["final_value"],
            "profit_loss": outcome["profit_loss"],
            "all_outcomes": [
                {"name": line["name"], "final_value": line["final_value"]}
                for line in result["all_outcomes"]
            ],
        }, ensure_ascii=False),
        200,
    )
    result["reaction"] = reaction
    result["mode"] = "ai"
    return jsonify(result)


@app.post("/api/practice")
def practice():
    if not client:
        raise AIUnavailable("no OPENAI_API_KEY set")
    d = request.get_json(force=True)
    lang = d.get("lang", "en")
    try:
        result = practice_sip(
            d.get("sip_amount", d.get("sip", 500)),
            d.get("decisions", []),
            d.get("scenario", "covid_2020"),
            d.get("start_date"),
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    if not result["completed"]:
        result["mode"] = "practice"
        return jsonify(result)

    summary = ai_text(
        f"You are Saathi. Reply in {LANG_NAME.get(lang, 'English')}, 2 short encouraging sentences. "
        "Use only the computed calm score and streak below. Do not promise returns or name funds.",
        json.dumps({
            "completed": result["completed"],
            "calm_score": result["calm_score"],
            "calm_streak": result["calm_streak"],
            "rung1_unlocked": result["rung1_unlocked"],
        }, ensure_ascii=False),
        200,
    )
    if result["rung1_unlocked"]:
        scenario_engine.PRACTICE_UNLOCKED = True
    result["summary"] = summary
    result["mode"] = "ai"
    return jsonify(result)


@app.post("/api/signals")
def signals():
    d = request.get_json(force=True)
    lang = d.get("lang", "en")
    try:
        rows = parse_csv(open(SAMPLE, encoding="utf-8").read())
    except Exception as e:
        return jsonify({"error": f"Could not build the behaviour profile: {e}"}), 400
    cls = classify_transactions([r["desc"] for r in rows])
    try:
        analysis = analyze_rows(rows, cls)
    except ValueError as e:
        return jsonify({"error": f"Could not build the behaviour profile: {e}"}), 400

    evidence = extract_signals(rows, cls, analysis, d.get("signals", {}))
    text = ai_text(
        f"You are Saathi. Reply in {LANG_NAME.get(lang, 'English')}, 2 short evidence lines, "
        "then JSON only on a final line: PROFILE_SCORE: {{\"comfort\": <1-5>, \"evidence\": [<two short lines>]}}. "
        "Use only the evidence supplied. Do not invent behaviour, promise returns, or name funds.",
        json.dumps({"evidence": evidence}, ensure_ascii=False),
        200,
    )
    match = re.search(r"PROFILE_SCORE:\s*(\{.*\})", text, re.S)
    if not match:
        raise AIUnavailable("the AI did not return a behaviour score")
    try:
        payload = json.loads(match.group(1))
        score = clamp_comfort(payload.get("comfort"))
        ai_evidence = payload.get("evidence")
        if not isinstance(ai_evidence, list):
            ai_evidence = evidence
        safe_evidence = [str(line)[:120] for line in ai_evidence[:2] if str(line) in evidence]
    except (json.JSONDecodeError, TypeError, AttributeError):
        raise AIUnavailable("the AI's behaviour score was invalid")
    if len(safe_evidence) < 2:
        safe_evidence = evidence[:2]
    profile = clean_profile({"comfort": score, "goal": d.get("goal", "savings goal"),
                             "goal_years": d.get("goal_years", 5)})
    profile["comfort"] = score
    return jsonify({"profile": profile, "comfort": score, "evidence": safe_evidence, "mode": "ai"})


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


if __name__ == "__main__":
    if not client:
        print("\n*** OPENAI_API_KEY (or OPENAI_BASE_URL) is not set. Saathi needs the AI to work; the UI will say so. ***\n")
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=False)
