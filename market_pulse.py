import datetime
import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import clients
import models
import performance

logger = logging.getLogger(__name__)

TOP_STRATEGIES_TTL = 300.0
QUOTES_TTL = 180.0
NEWS_TTL = 900.0

_cache_lock = threading.Lock()
_top_cache: Dict[int, Tuple[float, List[dict]]] = {}
_quotes_cache: Tuple[float, Dict[str, Tuple[Optional[float], Optional[float]]]] = (0.0, {})
_news_cache: Tuple[float, List[dict]] = (0.0, [])

EXCHANGES = [
    {
        "code": "B3",
        "name": "Ibovespa",
        "symbol": "^BVSP",
        "city": "São Paulo",
        "lat": -23.55,
        "lon": -46.63,
        "tz": "America/Sao_Paulo",
        "fallback_offset": -3,
        "regular": (10 * 60, 17 * 60 + 55),
        "pre": (9 * 60 + 45, 10 * 60),
    },
    {
        "code": "CME",
        "name": "Nasdaq",
        "symbol": "^IXIC",
        "city": "Chicago",
        "lat": 41.88,
        "lon": -87.63,
        "tz": "America/New_York",
        "fallback_offset": -5,
        "regular": (9 * 60 + 30, 16 * 60),
        "pre": (8 * 60, 9 * 60 + 30),
    },
    {
        "code": "NYSE",
        "name": "S&P 500",
        "symbol": "^GSPC",
        "city": "Nova York",
        "lat": 40.71,
        "lon": -74.01,
        "tz": "America/New_York",
        "fallback_offset": -5,
        "regular": (9 * 60 + 30, 16 * 60),
        "pre": (8 * 60, 9 * 60 + 30),
    },
    {
        "code": "LSE",
        "name": "FTSE 100",
        "symbol": "^FTSE",
        "city": "Londres",
        "lat": 51.51,
        "lon": -0.13,
        "tz": "Europe/London",
        "fallback_offset": 0,
        "regular": (8 * 60, 16 * 60 + 30),
        "pre": (7 * 60 + 50, 8 * 60),
    },
    {
        "code": "XETRA",
        "name": "DAX",
        "symbol": "^GDAXI",
        "city": "Frankfurt",
        "lat": 50.11,
        "lon": 8.68,
        "tz": "Europe/Berlin",
        "fallback_offset": 1,
        "regular": (9 * 60, 17 * 60 + 30),
        "pre": (8 * 60, 9 * 60),
    },
    {
        "code": "SSE",
        "name": "Xangai",
        "symbol": "000001.SS",
        "city": "Xangai",
        "lat": 31.23,
        "lon": 121.47,
        "tz": "Asia/Shanghai",
        "fallback_offset": 8,
        "regular": (9 * 60 + 30, 15 * 60),
        "pre": (9 * 60 + 15, 9 * 60 + 30),
    },
    {
        "code": "JPX",
        "name": "Nikkei 225",
        "symbol": "^N225",
        "city": "Tóquio",
        "lat": 35.68,
        "lon": 139.69,
        "tz": "Asia/Tokyo",
        "fallback_offset": 9,
        "regular": (9 * 60, 15 * 60 + 30),
        "pre": (8 * 60, 9 * 60),
    },
    {
        "code": "ASX",
        "name": "ASX 200",
        "symbol": "^AXJO",
        "city": "Sydney",
        "lat": -33.87,
        "lon": 151.21,
        "tz": "Australia/Sydney",
        "fallback_offset": 11,
        "regular": (10 * 60, 16 * 60),
        "pre": (9 * 60, 10 * 60),
    },
]

_IMPACT_ORDER = {"high": 0, "medium": 1, "low": 2, "holiday": 3}


def _tz(name: str, fallback_offset: int) -> datetime.tzinfo:
    try:
        return ZoneInfo(name)
    except Exception:
        return datetime.timezone(datetime.timedelta(hours=fallback_offset))


def _session_status(ex: dict, now_utc: datetime.datetime) -> Tuple[str, str]:
    aware_utc = (
        now_utc.replace(tzinfo=datetime.timezone.utc)
        if now_utc.tzinfo is None
        else now_utc.astimezone(datetime.timezone.utc)
    )
    local_dt = aware_utc.astimezone(_tz(ex["tz"], ex["fallback_offset"]))
    local_time = local_dt.strftime("%H:%M")
    if local_dt.weekday() >= 5:
        return "closed", local_time

    mins = local_dt.hour * 60 + local_dt.minute
    pre_start, pre_end = ex["pre"]
    reg_start, reg_end = ex["regular"]
    if reg_start <= mins < reg_end:
        return "open", local_time
    if pre_start <= mins < pre_end:
        return "pre", local_time
    return "closed", local_time


def _parse_yahoo_chart(payload: dict) -> Tuple[Optional[float], Optional[float]]:
    try:
        results = (payload.get("chart") or {}).get("result") or []
        if not results:
            return None, None
        meta = results[0].get("meta") or {}
        price = meta.get("regularMarketPrice")
        if not isinstance(price, (int, float)):
            return None, None
        # The day's change is against the session before the last bar. chartPreviousClose is the close before the
        # whole range (5 days back), so it turned a daily change into a five-day one
        closes = [c for c in ((results[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
                  if isinstance(c, (int, float))]
        prev = closes[-2] if len(closes) >= 2 else (meta.get("chartPreviousClose") or meta.get("previousClose"))
        price_f = round(float(price), 2)
        if isinstance(prev, (int, float)) and prev > 0:
            change = round(((float(price) - float(prev)) / float(prev)) * 100, 2)
        else:
            change = None
        return price_f, change
    except Exception:
        return None, None


def _fetch_yahoo_quote(symbol: str) -> Tuple[Optional[float], Optional[float]]:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?interval=1d&range=5d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=4) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return _parse_yahoo_chart(payload)
    except Exception as exc:
        logger.debug("Yahoo quote fetch failed for %s: %s", symbol, exc)
        return None, None


def global_indices(now_utc: datetime.datetime) -> List[dict]:
    global _quotes_cache
    now_ts = time.monotonic()
    with _cache_lock:
        cached_ts, cached_quotes = _quotes_cache
        fresh = (now_ts - cached_ts) < QUOTES_TTL and bool(cached_quotes)

    if not fresh:
        symbols = [ex["symbol"] for ex in EXCHANGES]
        fetched: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
        try:
            with ThreadPoolExecutor(max_workers=len(symbols)) as pool:
                for sym, quote in zip(symbols, pool.map(_fetch_yahoo_quote, symbols)):
                    if quote[0] is not None:
                        fetched[sym] = quote
                    elif sym in cached_quotes:
                        fetched[sym] = cached_quotes[sym]
                    else:
                        fetched[sym] = (None, None)
        except Exception as exc:
            logger.debug("Global indices fetch failed: %s", exc)
            fetched = dict(cached_quotes)

        with _cache_lock:
            _quotes_cache = (now_ts, fetched)
            cached_quotes = fetched

    out = []
    for ex in EXCHANGES:
        price, change_pct = cached_quotes.get(ex["symbol"], (None, None))
        status, local_time = _session_status(ex, now_utc)
        out.append({
            "code": ex["code"],
            "name": ex["name"],
            "symbol": ex["symbol"],
            "city": ex["city"],
            "lat": ex["lat"],
            "lon": ex["lon"],
            "price": price,
            "change_pct": change_pct,
            "status": status,
            "local_time": local_time,
        })
    return out


def _filter_news_events(raw_events: list, now_utc: datetime.datetime) -> dict:
    brt = _tz("America/Sao_Paulo", -3)
    aware_utc = (
        now_utc.replace(tzinfo=datetime.timezone.utc)
        if now_utc.tzinfo is None
        else now_utc.astimezone(datetime.timezone.utc)
    )
    today_brt = aware_utc.astimezone(brt).date()

    parsed = []
    for item in raw_events:
        if not isinstance(item, dict):
            continue
        raw_date = item.get("date")
        title = (item.get("title") or "").strip()
        if not raw_date or not title:
            continue
        try:
            dt = datetime.datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        dt_brt = dt.astimezone(brt)
        raw_impact = str(item.get("impact") or "").strip().lower()
        impact = raw_impact if raw_impact in _IMPACT_ORDER else "low"
        parsed.append({
            "dt": dt_brt,
            "date": dt_brt.date(),
            "time": dt_brt.strftime("%H:%M"),
            "country": str(item.get("country") or "").strip().upper(),
            "title": title,
            "impact": impact,
            "forecast": (str(item.get("forecast")).strip() or None) if item.get("forecast") is not None else None,
            "previous": (str(item.get("previous")).strip() or None) if item.get("previous") is not None else None,
        })

    day_label = "Hoje"
    day_events = [e for e in parsed if e["date"] == today_brt]
    if not day_events:
        future_dates = sorted({
            e["date"] for e in parsed if e["date"] > today_brt and e["impact"] in ("high", "medium")
        })
        if future_dates:
            next_day = future_dates[0]
            day_label = "Próximo pregão"
            day_events = [e for e in parsed if e["date"] == next_day]

    if len(day_events) > 8:
        important = [e for e in day_events if e["impact"] in ("high", "medium")]
        if important:
            day_events = important

    day_events.sort(key=lambda e: (e["dt"], _IMPACT_ORDER.get(e["impact"], 9)))
    return {
        "day_label": day_label,
        "events": [
            {
                "time": e["time"],
                "country": e["country"],
                "title": e["title"],
                "impact": e["impact"],
                "forecast": e["forecast"],
                "previous": e["previous"],
            }
            for e in day_events[:10]
        ],
    }


def today_news(now_utc: datetime.datetime) -> dict:
    global _news_cache
    now_ts = time.monotonic()
    with _cache_lock:
        cached_ts, cached_raw = _news_cache
        fresh = (now_ts - cached_ts) < NEWS_TTL and cached_ts > 0

    if not fresh:
        req = urllib.request.Request(
            "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, list):
                with _cache_lock:
                    _news_cache = (now_ts, data)
                    cached_raw = data
        except Exception as exc:
            logger.debug("Economic calendar fetch failed: %s", exc)

    return _filter_news_events(cached_raw, now_utc)


def _dedupe_top_strategies(items: List[dict]) -> List[dict]:
    ordered = sorted(items, key=lambda x: (-x["per_lot"], -x["net"]))
    by_id: Dict[int, dict] = {}
    by_name: Dict[Tuple[str, str], dict] = {}
    unique: List[dict] = []

    for item in ordered:
        name_key = ((item.get("manager_name") or "").strip().lower(), item["strategy_name"].strip().lower())
        existing = by_id.get(item["strategy_id"]) or by_name.get(name_key)
        if existing is not None:
            if item["portfolio_id"] not in existing["portfolio_ids"]:
                existing["portfolio_ids"].append(item["portfolio_id"])
            if item["portfolio_name"] not in existing["portfolio_names"]:
                existing["portfolio_names"].append(item["portfolio_name"])
            continue

        entry = {
            **item,
            "portfolio_ids": [item["portfolio_id"]],
            "portfolio_names": [item["portfolio_name"]],
        }
        by_id[item["strategy_id"]] = entry
        by_name[name_key] = entry
        unique.append(entry)

    return unique


def top_strategies(
    db: Session,
    user: models.User,
    now: datetime.datetime,
    days: int = 30,
    limit: int = 5,
) -> List[dict]:
    now_ts = time.monotonic()
    with _cache_lock:
        cached = _top_cache.get(days)
        raw_items = cached[1] if cached and (now_ts - cached[0]) < TOP_STRATEGIES_TTL else None

    if raw_items is None:
        start = performance.since(days, now)
        listings = (
            db.query(models.Listing)
            .filter(models.Listing.status == "published")
            .all()
        )
        aggregated = []
        strategy_ids = set()

        for listing in listings:
            portfolio = listing.portfolio
            if portfolio is None:
                continue
            rows, _, track, _, _ = performance._official(db, portfolio, start)
            by_strat: Dict[int, Dict[str, float]] = {}
            for _, result, strat_id, _, volume in rows:
                if strat_id is None:
                    continue
                bucket = by_strat.setdefault(strat_id, {"net": 0.0, "lots": 0.0, "trades": 0})
                bucket["net"] += result
                bucket["lots"] += volume
                bucket["trades"] += 1

            for strat_id, agg in by_strat.items():
                if agg["lots"] <= 0:
                    continue
                strategy_ids.add(strat_id)
                aggregated.append({
                    "strategy_id": strat_id,
                    "portfolio_id": portfolio.id,
                    "portfolio_name": listing.title or portfolio.name or f"Portfólio #{portfolio.id}",
                    "listing_slug": listing.slug,
                    "manager_name": clients.manager_name(portfolio),
                    "per_lot": round(agg["net"] / agg["lots"], 2),
                    "net": round(agg["net"], 2),
                    "lots": round(agg["lots"], 2),
                    "trades": int(agg["trades"]),
                    "currency": track.get("currency") or listing.currency or "BRL",
                })

        names = (
            {
                s.id: s.name
                for s in db.query(models.Strategy).filter(models.Strategy.id.in_(sorted(strategy_ids))).all()
            }
            if strategy_ids
            else {}
        )
        for item in aggregated:
            item["strategy_name"] = names.get(item["strategy_id"], f"Estratégia #{item['strategy_id']}")

        raw_items = _dedupe_top_strategies(aggregated)
        with _cache_lock:
            _top_cache[days] = (now_ts, raw_items)

    copied_by_portfolio: Dict[int, int] = {}
    for lic in db.query(models.License).filter(models.License.client_user_id == user.id).all():
        if lic.portfolio_id and clients.license_valid(lic, now):
            copied_by_portfolio.setdefault(lic.portfolio_id, lic.id)

    out = []
    for item in raw_items[:limit]:
        portfolio_ids = item.get("portfolio_ids") or [item["portfolio_id"]]
        lic_id = next((copied_by_portfolio[pid] for pid in portfolio_ids if pid in copied_by_portfolio), None)
        extra = len(portfolio_ids) - 1
        portfolio_label = f"{item['portfolio_name']} (+{extra})" if extra > 0 else item["portfolio_name"]
        out.append({
            "strategy_id": item["strategy_id"],
            "strategy_name": item["strategy_name"],
            "portfolio_name": portfolio_label,
            "listing_slug": item["listing_slug"],
            "manager_name": item["manager_name"],
            "per_lot": item["per_lot"],
            "net": item["net"],
            "lots": item["lots"],
            "trades": item["trades"],
            "currency": item["currency"],
            "copied": lic_id is not None,
            "license_id": lic_id,
        })
    return out


def results_widgets(db: Session, user: models.User, now_utc: datetime.datetime) -> dict:
    return {
        "top_strategies": top_strategies(db, user, now_utc, days=30, limit=5),
        "news": today_news(now_utc),
        "indices": global_indices(now_utc),
        "updated_at": now_utc.isoformat() + "Z",
    }
