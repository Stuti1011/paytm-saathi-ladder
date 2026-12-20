"""Market NAV data integration for Saathi.

The provider response is cached locally for 10 minutes. Cached or sample data
is returned explicitly and is never presented as live data.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


CACHE_TTL_SECONDS = 10 * 60
MFAPI_BASE_URL = "https://api.mfapi.in/mf"
CATEGORIES = (
    "Low-volatility",
    "Balanced / hybrid",
    "Broad index fund",
)

# Only category labels are exposed. Scheme names and provider fund names are not.
# Each code is a Direct Plan GROWTH option (checked against MFAPI's scheme category, 2026-12-20):
# 103734 = a liquid fund, 118968 = a balanced-advantage (dynamic asset allocation) hybrid fund,
# 119063 = a Nifty 50 index fund. Never use IDCW/dividend plans: their NAV drops at each payout, which
# would show up as fake losses in replays, drawdowns and alerts.
SCHEME_CATEGORIES = {
    "103734": "Low-volatility",
    "118968": "Balanced / hybrid",
    "119063": "Broad index fund",
}

ROOT = Path(__file__).resolve().parent
CACHE_DIR = ROOT / "cache"
SAMPLE_FILE = ROOT / "sample_data" / "market_navs.json"


class MarketDataError(Exception):
    pass


def category_for_scheme(scheme_code: str) -> str:
    code = str(scheme_code).strip()
    category = SCHEME_CATEGORIES.get(code)
    if category in CATEGORIES:
        return category
    raise MarketDataError(f"Unknown scheme code: {code}")


def _cache_path(scheme_code: str) -> Path:
    code = str(scheme_code).strip()
    if not code.isdigit():
        raise MarketDataError("Scheme code must contain digits only")
    return CACHE_DIR / f"nav_{code}.json"


def _read_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_cache(scheme_code: str, payload: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(scheme_code)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
    temporary.replace(path)


def _parse_nav_history(payload: dict) -> list[dict]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise MarketDataError("Provider returned invalid NAV data")

    history = []
    for row in payload["data"]:
        if not isinstance(row, dict):
            continue
        date_text = str(row.get("date") or "").strip()
        nav_text = str(row.get("nav") or "").strip()
        if not date_text or not nav_text:
            continue
        try:
            nav = float(nav_text)
            datetime.strptime(date_text, "%d-%m-%Y")
        except (TypeError, ValueError):
            continue
        if nav <= 0:
            continue
        history.append({"date": date_text, "nav": round(nav, 4)})

    if not history:
        raise MarketDataError("Provider returned no valid NAV records")

    history.sort(key=lambda row: datetime.strptime(row["date"], "%d-%m-%Y"))
    return history


def _provider_fetch(scheme_code: str, timeout: float = 10) -> dict:
    code = str(scheme_code).strip()
    if not code.isdigit():
        raise MarketDataError("Scheme code must contain digits only")

    request = Request(
        f"{MFAPI_BASE_URL}/{code}",
        headers={"Accept": "application/json", "User-Agent": "Saathi-Prototype/1.0"},
    )
    last_error = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            history = _parse_nav_history(payload)
            meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
            return {
                "scheme_code": code,
                "category": category_for_scheme(code),
                "history": history,
                "fetched_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "source": "MFAPI",
                "provider_url": f"{MFAPI_BASE_URL}/{code}",
                "provider_scheme_name": meta.get("scheme_name"),
            }
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(0.25 * (attempt + 1))
        except MarketDataError:
            raise
    raise MarketDataError(f"Could not reach MFAPI: {last_error}")


def get_nav_history(
    scheme_code: str,
    timeout: float = 10,
    cache_ttl: int = CACHE_TTL_SECONDS,
    allow_sample: bool = True,
) -> dict:
    """Get NAV history, using fresh cache, provider, stale cache, then sample."""
    code = str(scheme_code).strip()
    category_for_scheme(code)
    cache_path = _cache_path(code)

    if cache_path.exists():
        try:
            cached = _read_json(cache_path)
            fetched = datetime.fromisoformat(cached["fetched_at"].replace("Z", "+00:00"))
            age = time.time() - fetched.timestamp()
            if age >= 0 and age < cache_ttl:
                result = dict(cached)
                result["cache_status"] = "fresh"
                result["category"] = category_for_scheme(code)
                result.pop("provider_scheme_name", None)
                return result
            stale = cached
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            stale = None
    else:
        stale = None

    try:
        result = _provider_fetch(code, timeout=timeout)
        _write_cache(code, result)
        result["cache_status"] = "live"
        result.pop("provider_scheme_name", None)
        return result
    except MarketDataError as provider_error:
        if stale:
            result = dict(stale)
            result["cache_status"] = "stale"
            result["category"] = category_for_scheme(code)
            result["source"] = "Cached MFAPI data"
            result.pop("provider_scheme_name", None)
            return result
        if allow_sample:
            sample = _read_sample()[code]
            sample["category"] = category_for_scheme(code)
            sample["cache_status"] = "sample"
            sample.pop("provider_scheme_name", None)
            return sample
        raise provider_error


def _read_sample() -> dict:
    if not SAMPLE_FILE.exists():
        raise MarketDataError("Market data unavailable and no sample backup exists")
    try:
        payload = _read_json(SAMPLE_FILE)
    except (OSError, json.JSONDecodeError) as exc:
        raise MarketDataError(f"Could not read market-data sample: {exc}")
    if not isinstance(payload, dict):
        raise MarketDataError("Market-data sample has invalid format")

    validated = {}
    for code, category in SCHEME_CATEGORIES.items():
        item = payload.get(code)
        if not isinstance(item, dict) or not isinstance(item.get("history"), list):
            continue
        history = []
        for row in item["history"]:
            try:
                nav = float(row["nav"])
                datetime.strptime(str(row["date"]), "%d-%m-%Y")
            except (KeyError, TypeError, ValueError):
                continue
            if nav > 0:
                history.append({"date": str(row["date"]), "nav": round(nav, 4)})
        if not history:
            continue
        history.sort(key=lambda row: datetime.strptime(row["date"], "%d-%m-%Y"))
        validated[code] = {
            "scheme_code": code,
            "category": category,
            "history": history,
            "fetched_at": str(item.get("fetched_at") or "2026-01-01T00:00:00Z"),
            "source": "Synthetic sample backup",
            "cache_status": "sample",
        }
    if not validated:
        raise MarketDataError("Market-data sample has no valid records")
    return validated


def get_market_data(codes: Iterable[str] | None = None, **kwargs) -> dict:
    selected = [str(code).strip() for code in (codes or SCHEME_CATEGORIES)]
    if not selected:
        selected = list(SCHEME_CATEGORIES)

    items = []
    unavailable = []
    for code in selected:
        try:
            items.append(get_nav_history(code, **kwargs))
        except MarketDataError as exc:
            unavailable.append({"scheme_code": code, "error": str(exc)})

    response = {
        "categories": list(CATEGORIES),
        "items": items,
        "unavailable": unavailable,
        "nav_update_notice": "Mutual fund NAVs update once per business day.",
        "label": "Actual NAV history",
    }
    return response


fetch_nav_history = get_nav_history
fetch_market_data = get_market_data


def get_latest_nav(scheme_code: str, **kwargs):
    data = get_nav_history(scheme_code, **kwargs)
    history = data["history"]
    latest = history[-1] if history else None
    return {
        "scheme_code": str(scheme_code),
        "category": data["category"],
        "latest_nav": latest["nav"] if latest else None,
        "date": latest["date"] if latest else None,
        "source": data["source"],
        "cache_status": data["cache_status"],
        "fetched_at": data["fetched_at"],
    }

