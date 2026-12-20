"""Code-extracted behaviour evidence for the investor comfort profile."""

from scenario_engine import BEHAVIOUR_CHOICES


def clamp_comfort(score):
    try:
        value = int(round(float(score)))
    except (TypeError, ValueError):
        value = 2
    return max(1, min(5, value))


def extract_signals(rows, classifications, analysis=None, extra_signals=None):
    extra = extra_signals or {}
    facts = []

    for r in rows:
        info = classifications.get(r["desc"], {"cat": "other", "label": r["desc"][:30]})
        if r["amount"] < 0 and info["cat"] in ("investment", "gold"):
            facts.append("An investment or gold debit was recorded.")
        text = r["desc"].upper()
        if r["amount"] < 0 and ("BROKE FD" in text or "PREMATURE FD" in text or "FD BREAK" in text):
            facts.append("An early FD break was recorded.")

    if extra.get("redeem_started"):
        facts.append("A redemption started.")
    if extra.get("opens_today", 0) >= 4:
        facts.append("The app was opened repeatedly during a fall.")

    sip_stops = extra.get("sip_stops", 0)
    if sip_stops:
        facts.append(f"{sip_stops} SIP pause or stop action(s) were recorded.")

    for choice in BEHAVIOUR_CHOICES[-5:]:
        facts.append(f"The {choice['choice']} choice was recorded in a dip practice.")

    idle = (analysis or {}).get("idle", 0)
    latest = (analysis or {}).get("latest_balance", 0)
    if latest > 0:
        share = idle / latest
        facts.append(f"Idle cash is {share:.0%} of the latest balance.")

    if not facts:
        facts.append("No clear behaviour event was recorded.")
    return facts[:2]
