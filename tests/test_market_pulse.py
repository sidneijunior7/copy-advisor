import datetime

import market_pulse


def test_parse_yahoo_chart_valid_and_invalid():
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "regularMarketPrice": 128450.5,
                        "chartPreviousClose": 127000.0,
                    }
                }
            ]
        }
    }
    price, change = market_pulse._parse_yahoo_chart(payload)
    assert price == 128450.5
    assert change == 1.14

    assert market_pulse._parse_yahoo_chart({}) == (None, None)
    assert market_pulse._parse_yahoo_chart({"chart": {"result": []}}) == (None, None)


def test_parse_yahoo_chart_change_is_against_the_previous_session():
    payload = {"chart": {"result": [{
        "meta": {"regularMarketPrice": 163840.14, "chartPreviousClose": 168867.0},
        "indicators": {"quote": [{"close": [167726.0, 165566.0, 165174.0, None, 163840.14]}]},
    }]}}
    price, change = market_pulse._parse_yahoo_chart(payload)
    assert price == 163840.14
    assert change == -0.81  # Not -2.97, which is against the close before the 5 days


def test_session_status_open_pre_and_weekend():
    b3 = next(ex for ex in market_pulse.EXCHANGES if ex["code"] == "B3")
    # Wednesday 14:00 UTC -> 11:00 BRT (B3 open 10:00-17:55)
    status, local_time = market_pulse._session_status(b3, datetime.datetime(2026, 12, 9, 14, 0))
    assert status == "open"
    assert local_time == "11:00"

    # Wednesday 12:50 UTC -> 09:50 BRT (B3 pre-market 09:45-10:00)
    status_pre, _ = market_pulse._session_status(b3, datetime.datetime(2026, 12, 9, 12, 50))
    assert status_pre == "pre"

    # Saturday 14:00 UTC -> closed regardless of hour
    status_wknd, _ = market_pulse._session_status(b3, datetime.datetime(2026, 12, 12, 14, 0))
    assert status_wknd == "closed"


def test_filter_news_events_today_and_fallback():
    now_utc = datetime.datetime(2026, 12, 10, 15, 0)  # 12:00 BRT on 2026-12-10
    raw = [
        {"title": "CPI m/m", "country": "USD", "date": "2026-12-10T10:30:00-03:00", "impact": "High", "forecast": "0.3%", "previous": "0.2%"},
        {"title": "IPCA", "country": "BRL", "date": "2026-12-10T09:00:00-03:00", "impact": "Medium"},
        {"title": "Old Event", "country": "EUR", "date": "2026-12-09T10:00:00-03:00", "impact": "High"},
    ]
    res = market_pulse._filter_news_events(raw, now_utc)
    assert res["day_label"] == "Hoje"
    assert [e["title"] for e in res["events"]] == ["IPCA", "CPI m/m"]
    assert res["events"][1]["impact"] == "high"

    # Weekend fallback to next trading day with high/medium events
    saturday_utc = datetime.datetime(2026, 12, 12, 15, 0)
    raw_future = [
        {"title": "BoJ Rate", "country": "JPY", "date": "2026-12-14T08:00:00-03:00", "impact": "High"},
    ]
    res_wknd = market_pulse._filter_news_events(raw_future, saturday_utc)
    assert res_wknd["day_label"] == "Próximo pregão"
    assert len(res_wknd["events"]) == 1


def test_dedupe_top_strategies_unique_seat():
    items = [
        {"strategy_id": 8, "strategy_name": "TDM 08", "manager_name": "Sidnei", "portfolio_id": 1, "portfolio_name": "Portfolio TDM", "per_lot": 356.0, "net": 712.0},
        {"strategy_id": 8, "strategy_name": "TDM 08", "manager_name": "Sidnei", "portfolio_id": 2, "portfolio_name": "TDM Select", "per_lot": 324.0, "net": 648.0},
        {"strategy_id": 1, "strategy_name": "TDM 01", "manager_name": "Sidnei", "portfolio_id": 1, "portfolio_name": "Portfolio TDM", "per_lot": 132.75, "net": 531.0},
        {"strategy_id": 5, "strategy_name": "TDM 05", "manager_name": "Sidnei", "portfolio_id": 3, "portfolio_name": "TDM Starter", "per_lot": 102.0, "net": 204.0},
        {"strategy_id": 5, "strategy_name": "TDM 05", "manager_name": "Sidnei", "portfolio_id": 2, "portfolio_name": "TDM Select", "per_lot": 50.31, "net": 150.93},
    ]
    deduped = market_pulse._dedupe_top_strategies(items)
    assert [d["strategy_name"] for d in deduped] == ["TDM 08", "TDM 01", "TDM 05"]
    assert deduped[0]["per_lot"] == 356.0
    assert deduped[0]["portfolio_ids"] == [1, 2]
    assert deduped[2]["per_lot"] == 102.0
    assert deduped[2]["portfolio_ids"] == [3, 2]

