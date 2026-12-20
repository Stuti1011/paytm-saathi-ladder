"""Local alert preferences, cooldowns and goal-projection snapshots."""
import json
import os
import threading
from datetime import datetime, timedelta, timezone

from market_data import MarketDataError, SCHEME_CATEGORIES, get_nav_history

DEFAULT_PREFERENCES = {
    "enabled": False,
    "scheme_code": "119063",
    "drop_pct": 5.0,
    "units": None,
    "value_threshold": None,
    "cooldown_hours": 24,
    "reference_nav": None,
    "benchmark_enabled": False,
    "benchmark_drop_pct": 10.0,
    "benchmark_window_days": 30,
}

# There is no licensed index feed, so the market benchmark is the real NAV of a Nifty 50 index fund (it tracks
# the index minus a small fee). It is always labelled as a proxy, never as the index itself.
BENCHMARK_CODE = "119063"
BENCHMARK_LABEL = "Nifty 50 index fund NAV (used as the market benchmark)"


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
            return {**DEFAULT_PREFERENCES, **self._load()["preferences"]}   # older files lack newer keys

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
            bench_drop = float(prefs["benchmark_drop_pct"])
            bench_days = int(prefs["benchmark_window_days"])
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
        if not 1 <= bench_drop <= 90:
            raise ValueError("benchmark_drop_pct must be between 1 and 90")
        if not 5 <= bench_days <= 365:
            raise ValueError("benchmark_window_days must be between 5 and 365")
        clean = {"enabled": bool(prefs["enabled"]), "scheme_code": code, "drop_pct": drop,
                 "units": units, "value_threshold": threshold, "cooldown_hours": cooldown,
                 "reference_nav": reference, "benchmark_enabled": bool(prefs["benchmark_enabled"]),
                 "benchmark_drop_pct": bench_drop, "benchmark_window_days": bench_days}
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


def benchmark_fall(history, window_days):
    """Fall of the latest NAV from the highest NAV in the last `window_days` calendar days (code only)."""
    rows = [(datetime.strptime(r["date"], "%d-%m-%Y").date(), float(r["nav"])) for r in history]
    latest_d, latest = rows[-1]
    start = latest_d - timedelta(days=window_days)
    peak_d, peak = max(((d, n) for d, n in rows if d >= start), key=lambda x: x[1])
    return {"change_pct": round((latest / peak - 1) * 100, 2), "peak_nav": peak, "peak_date": peak_d.isoformat(),
            "latest_nav": latest, "latest_date": latest_d.isoformat(), "window_days": window_days}


def check_benchmark(store, prefs, now=None):
    """Benchmark alert from verified (live or cached) NAVs. Returns (alert or None, status text)."""
    if not prefs.get("benchmark_enabled"):
        return None, "Benchmark alert is off."
    try:
        data = get_nav_history(BENCHMARK_CODE)
    except MarketDataError as exc:
        return None, f"Benchmark data unavailable: {exc}"
    if data["cache_status"] == "sample" or len(data["history"]) < 2:
        return None, "Benchmark data unavailable: only the synthetic sample is reachable."
    fall = benchmark_fall(data["history"], prefs["benchmark_window_days"])
    status = (f"Benchmark: {BENCHMARK_LABEL}, {fall['change_pct']:g}% from its {fall['window_days']}-day high "
              f"(data of {fall['latest_date']}).")
    if fall["change_pct"] <= -prefs["benchmark_drop_pct"] and store.claim(
            f"benchmark_fall:{BENCHMARK_CODE}", now=now, cooldown_hours=prefs["cooldown_hours"]):
        return {"type": "benchmark_fall", "benchmark": BENCHMARK_LABEL, **fall}, status
    return None, status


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

    bench, bench_status = check_benchmark(store, prefs, now=now)
    if bench:
        alerts.append(bench)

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
        "benchmark_status": bench_status,
        "preferences": prefs,
    }
