"""Local alert preferences, cooldowns and goal-projection snapshots."""
import json
import os
import threading
from datetime import datetime, timedelta, timezone

from market_data import MarketDataError, SCHEME_CATEGORIES, get_nav_history

DEFAULT_PREFERENCES = {
    "enabled": False,
    "scheme_code": "118834",
    "drop_pct": 5.0,
    "units": None,
    "value_threshold": None,
    "cooldown_hours": 24,
    "reference_nav": None,
}


class AlertStore:
    def __init__(self, path=None):
        self.path = path or os.getenv("ALERTS_FILE") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "data", "alerts.json")
        self.lock = threading.Lock()

    def _load(self):
        if not os.path.exists(self.path):
            return {"preferences": dict(DEFAULT_PREFERENCES), "sent": {}, "goal_snapshots": {}}
        with open(self.path, encoding="utf-8") as handle:
            data = json.load(handle)
        data.setdefault("preferences", dict(DEFAULT_PREFERENCES))
        data.setdefault("sent", {})
        data.setdefault("goal_snapshots", {})
        return data

    def _save(self, data):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        temporary = self.path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
        os.replace(temporary, self.path)

    def preferences(self):
        with self.lock:
            return dict(self._load()["preferences"])

    def update_preferences(self, values):
        if not isinstance(values, dict):
            raise ValueError("Send preferences as a JSON object")
        prefs = {**DEFAULT_PREFERENCES, **values}
        code = str(prefs["scheme_code"]).strip()
        if code not in SCHEME_CATEGORIES:
            raise ValueError("Choose a supported market-data category")
        try:
            drop = float(prefs["drop_pct"])
            cooldown = int(prefs["cooldown_hours"])
            units = None if prefs["units"] in ("", None) else float(prefs["units"])
            threshold = None if prefs["value_threshold"] in ("", None) else float(prefs["value_threshold"])
            reference = None if prefs["reference_nav"] in ("", None) else float(prefs["reference_nav"])
        except (TypeError, ValueError):
            raise ValueError("Thresholds and quantities must be valid numbers")
        if not 0.1 <= drop <= 90:
            raise ValueError("drop_pct must be between 0.1 and 90")
        if not 1 <= cooldown <= 168:
            raise ValueError("cooldown_hours must be between 1 and 168")
        if units is not None and units < 0:
            raise ValueError("units cannot be negative")
        if threshold is not None and threshold < 0:
            raise ValueError("value_threshold cannot be negative")
        if reference is not None and reference <= 0:
            raise ValueError("reference_nav must be greater than zero")
        clean = {"enabled": bool(prefs["enabled"]), "scheme_code": code, "drop_pct": drop,
                 "units": units, "value_threshold": threshold, "cooldown_hours": cooldown,
                 "reference_nav": reference}
        with self.lock:
            data = self._load()
            data["preferences"] = clean
            self._save(data)
        return clean

    def claim(self, key, now=None, cooldown_hours=24):
        now = now or datetime.now(timezone.utc)
        with self.lock:
            data = self._load()
            previous = data["sent"].get(key)
            if previous:
                try:
                    previous_at = datetime.fromisoformat(previous)
                    if previous_at.tzinfo is None:
                        previous_at = previous_at.replace(tzinfo=timezone.utc)
                    if now - previous_at < timedelta(hours=cooldown_hours):
                        return False
                except ValueError:
                    pass
            data["sent"][key] = now.isoformat(timespec="seconds")
            self._save(data)
            return True

    def goal_snapshot(self, goal_id, current=None):
        with self.lock:
            data = self._load()
            previous = data["goal_snapshots"].get(str(goal_id))
            if current is not None:
                data["goal_snapshots"][str(goal_id)] = current
                self._save(data)
            return previous


STORE = AlertStore()


def build_alerts(store=None, now=None):
    store = store or STORE
    prefs = store.preferences()
    if not prefs["enabled"]:
        return {"enabled": False, "alerts": [], "preferences": prefs}
    try:
        data = get_nav_history(prefs["scheme_code"])
    except MarketDataError as exc:
        return {"enabled": True, "alerts": [], "error": str(exc), "preferences": prefs}
    if data["cache_status"] == "sample":
        return {"enabled": True, "alerts": [],
                "error": "Sample market data cannot trigger real alerts.", "preferences": prefs}

    history = data["history"]
    if not history:
        return {"enabled": True, "alerts": [], "error": "No verified NAV history is available.",
                "preferences": prefs}
    latest = history[-1]
    latest_nav = float(latest["nav"])
    prior = float(history[-2]["nav"]) if len(history) > 1 else None
    reference = prefs["reference_nav"] or prior
    change_pct = ((latest_nav / reference) - 1) * 100 if reference else None
    alerts = []
    cooldown = prefs["cooldown_hours"]

    if change_pct is not None and change_pct <= -prefs["drop_pct"]:
        key = f"nav_fall:{prefs['scheme_code']}"
        if store.claim(key, now=now, cooldown_hours=cooldown):
            alerts.append({"type": "nav_fall", "change_pct": round(change_pct, 2),
                           "reference_nav": reference, "latest_nav": latest_nav})

    if prefs["units"] is not None and prefs["value_threshold"] is not None:
        current_value = prefs["units"] * latest_nav
        if current_value < prefs["value_threshold"]:
            key = f"value_threshold:{prefs['scheme_code']}"
            if store.claim(key, now=now, cooldown_hours=cooldown):
                alerts.append({"type": "value_threshold", "current_value": round(current_value, 2),
                               "threshold": prefs["value_threshold"]})

    if prior is not None and latest["date"] != history[-2]["date"]:
        key = f"new_data:{prefs['scheme_code']}:{latest['date']}"
        if store.claim(key, now=now, cooldown_hours=cooldown):
            alerts.append({"type": "new_data", "date": latest["date"], "latest_nav": latest_nav})
    return {
        "enabled": True,
        "alerts": alerts,
        "scheme_code": prefs["scheme_code"],
        "category": SCHEME_CATEGORIES[prefs["scheme_code"]],
        "source": data["source"],
        "data_date": latest["date"],
        "updated_at": data["fetched_at"],
        "benchmark_status": "No verified benchmark feed is configured.",
        "preferences": prefs,
    }
