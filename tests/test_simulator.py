"""The Ambiente de Testes: a Conta Simulação on a portfolio's real trades, for a month (simulator.py)."""
import datetime
import itertools
import os
import uuid

import pytest

os.environ["HUB_HEALTH_URL"] = "http://127.0.0.1:9/health"  # Nothing listens here: hub unreachable
os.environ["HUB_EVENTS_URL"] = "tcp://127.0.0.1:9"

from fastapi.testclient import TestClient  # noqa: E402

import database  # noqa: E402
import funnel  # noqa: E402
import marketplace  # noqa: E402
import models  # noqa: E402
import privacy  # noqa: E402
import server  # noqa: E402
import simulator  # noqa: E402
from test_clients import client_headers, fresh_limits  # noqa: E402,F401
from test_marketplace import _valid_cpf, published  # noqa: E402

MON = datetime.datetime(2026, 3, 2, 13, 0)  # 10:00 in Brasília: the day stays the same on both sides of the offset
DEAL_IDS = itertools.count(50_000)


def at(day: int, hour: int = 13) -> datetime.datetime:
    """March 2026: the 2nd is a Monday."""
    return datetime.datetime(2026, 3, day, hour, 0)


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


@pytest.fixture(autouse=True)
def clean():
    simulator.clear_cache()
    marketplace.clear_cache()
    yield


def make_listing(client, factor=None):
    """A published portfolio sold by the unit, with one strategy (at this factor, when given)."""
    manager_id, mgr, portfolio_id, listing = published(client, title=f"Teste {uuid.uuid4().hex[:6]}")
    with database.SessionLocal() as db:
        db.add(models.ListingPlan(listing_id=listing["id"], stripe_price_id=f"price_{uuid.uuid4().hex}", name="Unidade",
                                  max_lots=1.0, price=100.0, currency="BRL", days=30, per_contract=True))
        strategy = db.get(models.Portfolio, portfolio_id).strategies[0]
        if factor:
            db.execute(models.portfolio_items.update().where(models.portfolio_items.c.portfolio_id == portfolio_id)
                       .values(lot_factor=factor))
        db.commit()
        strategy_id = strategy.id
    return manager_id, portfolio_id, strategy_id, listing


def trade(manager_id, portfolio_id, strategy_id, pos_id, sent, closed=None, profit=0.0, volume=1.0, login=900,
          symbol="WINJ26"):
    with database.SessionLocal() as db:
        db.add(models.MasterPosition(manager_id=manager_id, strategy_id=strategy_id, master_login=login, pos_id=pos_id,
                                     symbol=symbol, type=0, volume=volume, price_open=100.0, opened_at=sent,
                                     closed_at=closed))
        db.add(models.PortfolioTrade(portfolio_id=portfolio_id, manager_id=manager_id, master_login=login, pos_id=pos_id,
                                     strategy_id=strategy_id, sent_at=sent))
        db.add(models.MasterDeal(manager_id=manager_id, master_login=login, deal_id=next(DEAL_IDS), pos_id=pos_id, entry=0,
                                 type=0, volume=volume, price=100.0, profit=0, swap=0, commission=0, time=sent))
        if closed is not None:
            db.add(models.MasterDeal(manager_id=manager_id, master_login=login, deal_id=next(DEAL_IDS), pos_id=pos_id,
                                     entry=1, type=1, volume=volume, price=101.0, profit=profit, swap=0, commission=0,
                                     time=closed))
        db.commit()


def new_client(client, with_cpf=True, with_phone=True):
    headers, email = client_headers(client)
    with database.SessionLocal() as db:
        user = db.query(models.User).filter(models.User.email == email).first()
        if with_cpf:
            user.cpf = _valid_cpf(str(uuid.uuid4().int)[:9])
        if with_phone:
            user.phone = "5511912345678"
        db.commit()
        return headers, user.id


def begin(user_id, listing, now=MON, quantity=2, capital=10_000.0, guess=20.0):
    """Starts a simulation directly, at a chosen moment."""
    with database.SessionLocal() as db:
        user = db.get(models.User, user_id)
        listing_row = db.get(models.Listing, listing["id"])
        sim = simulator.start(db, user, listing_row, simulator.StartIn(slug=listing["slug"], capital=capital,
                                                                       quantity=quantity, dd_guess_pct=guess),
                              None, None, now)
        db.commit()
        return sim.id


def read(sim_id, now, visit=False):
    with database.SessionLocal() as db:
        out = simulator.view(db, db.get(models.Simulation, sim_id), now, visit=visit)
        db.commit()
        return out


def test_starting_asks_cpf_and_whatsapp_and_one_per_portfolio(client, fresh_limits):
    _, _, _, listing = make_listing(client)
    _, _, _, other = make_listing(client)
    headers, user_id = new_client(client, with_cpf=False, with_phone=False)
    body = {"slug": listing["slug"], "capital": 10000, "quantity": 2, "dd_guess_pct": 20}

    assert client.post("/api/simulator", json=body).status_code == 401
    assert client.post("/api/simulator", headers=headers, json=body).status_code == 422  # No CPF
    cpf, phone = _valid_cpf("123456789"), "(11) 91234-5678"
    assert client.post("/api/simulator", headers=headers, json={**body, "cpf": "111.111.111-11"}).status_code == 422
    assert client.post("/api/simulator", headers=headers, json={**body, "cpf": cpf}).status_code == 422  # No phone

    r = client.post("/api/simulator", headers=headers, json={**body, "cpf": cpf, "phone": phone, "whatsapp_opt_in": True})
    assert r.status_code == 200, r.text
    sim = r.json()
    assert sim["status"] == "active" and sim["days"] == 30 and sim["balance"] == 10000 and sim["quantity"] == 2
    assert sim["missions_total"] == 4 and sim["missions_done"] == 1  # The thermometer; no risk lesson yet
    with database.SessionLocal() as db:
        user = db.get(models.User, user_id)
        assert user.cpf == cpf and user.phone == "5511912345678" and user.whatsapp_opt_in_at is not None

    again = client.post("/api/simulator", headers=headers, json=body)  # The same portfolio twice
    assert again.status_code == 409 and "já usou" in again.json()["detail"]
    parallel = client.post("/api/simulator", headers=headers, json={**body, "slug": other["slug"]})  # Another portfolio runs alongside
    assert parallel.status_code == 200, parallel.text
    assert {s["id"] for s in client.get("/api/simulator", headers=headers).json()} == {sim["id"], parallel.json()["id"]}

    # The CPF is one person's: another account cannot use it
    other_headers, _ = new_client(client, with_cpf=False)
    taken = client.post("/api/simulator", headers=other_headers, json={**body, "cpf": cpf})
    assert taken.status_code == 409
    # Someone else's simulation is not found
    assert client.get(f"/api/simulator/{sim['id']}", headers=other_headers).status_code == 404


def test_up_to_five_run_at_once_and_a_finished_one_frees_a_place(client):
    listings = [make_listing(client)[3] for _ in range(6)]
    headers, user_id = new_client(client)
    now = datetime.datetime.utcnow()  # The route judges 'running' by the real clock
    first = begin(user_id, listings[0], now=now)
    for listing in listings[1:5]:
        begin(user_id, listing, now=now)
    body = {"slug": listings[5]["slug"], "capital": 10000, "quantity": 2, "dd_guess_pct": 20}
    full = client.post("/api/simulator", headers=headers, json=body)
    assert full.status_code == 409 and "5 Ambientes de Testes em andamento" in full.json()["detail"]
    with database.SessionLocal() as db:  # The first one ends: its place is free
        db.get(models.Simulation, first).ends_at = datetime.datetime.utcnow() - datetime.timedelta(days=1)
        db.commit()
    assert client.post("/api/simulator", headers=headers, json=body).status_code == 200


def test_only_portfolios_sold_by_the_unit_have_the_test_environment(client):
    manager_id, mgr, portfolio_id, listing = published(client, title=f"Sem plano {uuid.uuid4().hex[:6]}")
    headers, _ = new_client(client)
    r = client.post("/api/simulator", headers=headers, json={"slug": listing["slug"], "capital": 5000, "quantity": 1})
    assert r.status_code == 422 and "Ambiente de Testes" in r.json()["detail"]
    assert client.post("/api/simulator", headers=headers,
                       json={"slug": "nao-existe", "capital": 5000, "quantity": 1}).status_code == 404
    assert client.post("/api/simulator", headers=headers,
                       json={"slug": listing["slug"], "capital": 0, "quantity": 1}).status_code == 422


def test_the_result_is_the_trades_after_the_start_by_factor_and_units(client):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client, factor=2.0)
    _, user_id = new_client(client)
    trade(manager_id, portfolio_id, strategy_id, 1, at(2, 10), at(2, 11), profit=500)  # Before the start: not in
    sim_id = begin(user_id, listing, now=MON, quantity=2)
    trade(manager_id, portfolio_id, strategy_id, 2, at(2, 15), at(2, 16), profit=100)
    trade(manager_id, portfolio_id, strategy_id, 3, at(3, 15), at(3, 16), profit=-80)
    trade(manager_id, portfolio_id, strategy_id, 4, at(3, 17))  # Still open
    with database.SessionLocal() as db:  # The Dash history of a portfolio before its copy is not the simulation
        db.add(models.IncubationTrade(portfolio_id=portfolio_id, dash_id="h1", traded_at=at(3, 12), pnl=9999, lots=1))
        db.commit()

    v = read(sim_id, at(3, 18))
    # One unit is the Master's trade at the strategy's factor (2); the simulation holds 2 units
    assert (v["trades"], v["wins"], v["losses"]) == (2, 1, 1)
    assert v["net"] == (100 - 80) * 2 * 2 and v["balance"] == 10_000 + 80
    assert v["max_drawdown"] == 320 and v["max_drawdown_pct"] == 3.2
    assert [t["result"] for t in v["closed"]] == [-320, 400]
    assert len(v["open"]) == 1 and v["open"][0]["result"] is None and v["open"][0]["lots"] == 4  # 1 lot × 2 × 2
    assert v["open"][0]["asset"] == "WIN" and v["open"][0]["side"] == "buy"
    assert [d["net"] for d in v["daily"]] == [400, -320]
    assert v["curve"][0]["v"] == 10_000 and v["curve"][-1]["v"] == 10_080
    assert v["day"] == 2 and v["days_left"] == 29 and v["fee"]["amount"] == 200.0


def test_streak_counts_trading_days_and_the_weekend_does_not_break_it(client):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    _, user_id = new_client(client)
    sim_id = begin(user_id, listing, now=MON)
    assert read(sim_id, at(2, 14), visit=True)["streak"] == 1  # Monday
    assert read(sim_id, at(2, 18), visit=True)["streak"] == 1  # Same day again
    assert read(sim_id, at(3, 14), visit=True)["streak"] == 2
    assert read(sim_id, at(6, 14), visit=True)["streak"] == 1  # Friday: Thursday was missed
    assert read(sim_id, at(7, 14), visit=True)["streak"] == 1  # Saturday: neither adds nor breaks
    v = read(sim_id, at(9, 14), visit=True)  # Monday after the Friday
    assert v["streak"] == 2 and v["best_streak"] == 2
    assert "streak_5" not in {b["code"] for b in v["badges"]}
    for day in (10, 11, 12):  # Tuesday to Thursday: five trading days in a row
        v = read(sim_id, at(day, 14), visit=True)
    assert v["streak"] == 5 and "streak_5" in {b["code"] for b in v["badges"]}
    mission = next(m for m in v["missions"] if m["code"] == "streak")
    assert mission["done"] is True


def test_steady_hand_is_for_coming_back_after_the_first_losing_day(client):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    _, user_id = new_client(client)
    sim_id = begin(user_id, listing, now=MON)
    trade(manager_id, portfolio_id, strategy_id, 1, at(3, 14), at(3, 15), profit=-50)  # Tuesday closes negative
    trade(manager_id, portfolio_id, strategy_id, 2, at(3, 16), at(3, 17), profit=10)

    same_day = read(sim_id, at(3, 18), visit=True)
    assert "steady_hand" not in {b["code"] for b in same_day["badges"]} and "first_trade" in {b["code"] for b in same_day["badges"]}
    v = read(sim_id, at(4, 14), visit=True)  # Wednesday: back after the loss
    assert "steady_hand" in {b["code"] for b in v["badges"]}
    assert next(m for m in v["missions"] if m["code"] == "steady")["done"] is True

    # Too late is too late: coming back three trading days after
    late_id = begin(new_client(client)[1], listing, now=MON)
    assert "steady_hand" not in {b["code"] for b in read(late_id, at(9, 14), visit=True)["badges"]}


def test_the_thermometer_replay_and_xray(client):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    _, user_id = new_client(client)
    # A track record of the copy: the worst fall of one unit is 100
    trade(manager_id, portfolio_id, strategy_id, 1, at(2, 1), at(2, 2), profit=-100)
    now = datetime.datetime.utcnow()
    with database.SessionLocal() as db:
        # Within three points of the real fall (1% of 10 000 per unit, 2 units: 2%): on the mark
        sim = simulator.start(db, db.get(models.User, user_id), db.get(models.Listing, listing["id"]),
                              simulator.StartIn(slug=listing["slug"], capital=10_000, quantity=2, dd_guess_pct=4), None,
                              None, now - datetime.timedelta(days=1))
        db.commit()
        sim_id = sim.id
        assert sim.dd_real_pct is not None
        real = sim.dd_real_pct
    assert read(sim_id, now)["thermometer"] == {"guess_pct": 4, "real_pct": real}
    assert abs(4 - real) <= 3 and "bullseye" in {b["code"] for b in read(sim_id, now)["badges"]}

    # Three trades' details open the Raio-X; a trade that is not the simulation's is refused
    for pos_id in (11, 12, 13):
        trade(manager_id, portfolio_id, strategy_id, pos_id, now + datetime.timedelta(minutes=pos_id))
    simulator.clear_cache()
    v = read(sim_id, now + datetime.timedelta(hours=1))
    mine = [t["id"] for t in v["open"]]
    assert len(mine) == 3
    with database.SessionLocal() as db:
        sim = db.get(models.Simulation, sim_id)
        with pytest.raises(simulator.SimulatorError):
            simulator.mark_trade_seen(db, sim, 999_999, now + datetime.timedelta(hours=1))
        for trade_id in mine:
            simulator.mark_trade_seen(db, sim, trade_id, now + datetime.timedelta(hours=1))
            simulator.mark_trade_seen(db, sim, trade_id, now + datetime.timedelta(hours=1))  # Twice counts once
        db.commit()
    assert "xray" in {b["code"] for b in read(sim_id, now + datetime.timedelta(hours=1))["badges"]}

    with database.SessionLocal() as db:
        simulator.mark_replay(db, db.get(models.Simulation, sim_id), now)
        db.commit()
    v = read(sim_id, now + datetime.timedelta(hours=1))
    assert next(m for m in v["missions"] if m["code"] == "replay")["done"] is True
    assert v["level"] == "apprentice"  # Two missions of four


def test_the_end_freezes_the_result_and_shows_the_fee(client):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    _, user_id = new_client(client)
    sim_id = begin(user_id, listing, now=MON, quantity=2)
    trade(manager_id, portfolio_id, strategy_id, 1, at(3, 14), at(3, 15), profit=300)
    after_end = MON + datetime.timedelta(days=30, hours=2)
    trade(manager_id, portfolio_id, strategy_id, 2, at(4, 14), after_end + datetime.timedelta(days=1), profit=900)  # Closes later
    trade(manager_id, portfolio_id, strategy_id, 3, after_end - datetime.timedelta(hours=1), after_end, profit=900)  # Opens after the end... of the month

    v = read(sim_id, after_end + datetime.timedelta(days=2))
    assert v["status"] == "finished" and v["days_left"] == 0 and v["day"] == 30
    assert v["net"] == 600 and v["trades"] == 1  # What had closed by the end; the rest is not counted
    assert v["fee"] == {"amount": 200.0, "currency": "BRL", "same_currency": True} and v["net_after_fee"] == 400.0
    assert len(v["open"]) == 1  # Still open at the end: shown, not counted
    # Reading it again later gives the same
    assert read(sim_id, after_end + datetime.timedelta(days=20))["net"] == 600
    # A finished simulation does not take new visits
    assert read(sim_id, after_end + datetime.timedelta(days=3), visit=True)["streak"] == 0
    assert "graduate" not in {b["code"] for b in v["badges"]}


def test_a_month_without_a_losing_day_does_not_ask_the_steady_mission(client):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    _, user_id = new_client(client)
    sim_id = begin(user_id, listing, now=MON)
    trade(manager_id, portfolio_id, strategy_id, 1, at(3, 14), at(3, 15), profit=50)
    v = read(sim_id, MON + datetime.timedelta(days=31))
    steady = next(m for m in v["missions"] if m["code"] == "steady")
    assert steady["na"] is True and v["missions_total"] == 3


def test_the_risk_lesson_mission_exists_only_with_its_lesson(client, monkeypatch):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    _, user_id = new_client(client)
    sim_id = begin(user_id, listing, now=MON)
    monkeypatch.setenv("SIM_RISK_LESSON_ID", "987654")  # No such lesson
    assert "lesson" not in {m["code"] for m in read(sim_id, MON)["missions"]}
    with database.SessionLocal() as db:
        module = models.EduModule(manager_id=None, title="Risco", published=True)
        db.add(module)
        db.flush()
        lesson = models.EduLesson(module_id=module.id, title="Gestão de risco", published=True)
        db.add(lesson)
        db.commit()
        lesson_id = lesson.id
    monkeypatch.setenv("SIM_RISK_LESSON_ID", str(lesson_id))
    v = read(sim_id, MON)
    assert "lesson" in {m["code"] for m in v["missions"]} and v["missions_total"] == 5
    with database.SessionLocal() as db:
        db.add(models.EduProgress(user_id=user_id, lesson_id=lesson_id, completed_at=MON))
        db.commit()
    assert next(m for m in read(sim_id, MON)["missions"] if m["code"] == "lesson")["done"] is True


def test_the_replay_is_the_last_month_of_history_by_unit(client):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    now = datetime.datetime.utcnow()
    trade(manager_id, portfolio_id, strategy_id, 1, now - datetime.timedelta(days=5), now - datetime.timedelta(days=4), profit=120)
    trade(manager_id, portfolio_id, strategy_id, 2, now - datetime.timedelta(days=3), now - datetime.timedelta(days=2), profit=-40)
    url = f"/api/marketplace/{listing['slug']}/replay"
    assert client.get(url).status_code in (401, 403)  # Not public: no login, no trades
    headers, user_id = new_client(client)
    assert client.get(url, headers=headers).status_code == 403  # Registered, but without the portfolio in a simulation
    begin(user_id, listing, now=now)
    r = client.get(url, headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["days"] == 30 and [t["result"] for t in body["trades"]] == [120, -40]
    assert body["net"] == 80 and body["max_drawdown"] == 40
    assert client.get("/api/marketplace/nao-existe/replay", headers=headers).status_code == 404
    other_headers, _ = new_client(client, with_cpf=True)
    assert client.get(url, headers=other_headers).status_code == 403  # Another client's simulation does not open it


def test_the_funnel_knows_where_the_client_is_and_the_day_closes_for_whatsapp(client, monkeypatch):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    headers, user_id = new_client(client)
    with database.SessionLocal() as db:
        user = db.get(models.User, user_id)
        user.name, user.whatsapp_opt_in_at = "Maria Souza", datetime.datetime.utcnow()
        db.commit()
    with database.SessionLocal() as db:
        assert funnel.describe(db, [db.get(models.User, user_id)], datetime.datetime.utcnow())[0]["simulation"] is None

    now = datetime.datetime.utcnow()
    with database.SessionLocal() as db:
        sim = simulator.start(db, db.get(models.User, user_id), db.get(models.Listing, listing["id"]),
                              simulator.StartIn(slug=listing["slug"], capital=10_000, quantity=1, dd_guess_pct=10), None, None,
                              now - datetime.timedelta(hours=1))
        db.commit()
    trade(manager_id, portfolio_id, strategy_id, 1, now - datetime.timedelta(minutes=20), now - datetime.timedelta(minutes=10), profit=70)
    with database.SessionLocal() as db:
        info = funnel.describe(db, [db.get(models.User, user_id)], now)[0]["simulation"]
        assert info["status"] == "active" and info["missions_done"] == 1 and info["missions_total"] == 4
        assert info["listing"] == listing["title"] and info["level"] == "observer" and info["converted"] is False
        found = funnel.contact(db, "5511912345678", now)
        assert found["simulation"]["status"] == "active" and "email" not in found

        closing = simulator.daily(db, now)
    mine = [c for c in closing if c["user_id"] == user_id]
    assert len(mine) == 1 and mine[0]["simulation_id"] > 0 and mine[0]["trades"] == 1 and mine[0]["net"] == 70 and mine[0]["balance"] == 10_070
    assert mine[0]["first_name"] == "Maria" and mine[0]["phone"] == "5511912345678"

    monkeypatch.setenv("FUNNEL_API_KEY", "chave-de-teste")
    assert client.get("/integrations/funnel/simulations/daily").status_code == 401
    r = client.get("/integrations/funnel/simulations/daily", headers={"X-Funnel-Key": "chave-de-teste"})
    assert r.status_code == 200 and any(s["user_id"] == user_id for s in r.json()["simulations"])


def test_closing_the_account_and_exporting_cover_the_simulations(client):
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    headers, user_id = new_client(client)
    sim_id = begin(user_id, listing, now=datetime.datetime.utcnow())
    exported = client.get("/me/export", headers=headers).json()
    assert exported["ambiente_de_testes"][0]["portfolio"] == listing["title"]
    assert exported["ambiente_de_testes"][0]["units"] == 2

    with database.SessionLocal() as db:
        user = db.get(models.User, user_id)
        counts = privacy.close(db, user, datetime.datetime.utcnow())
        db.commit()
        assert counts["simulator"] == 1
        assert db.query(models.Simulation).filter(models.Simulation.user_id == user_id).count() == 0
        assert db.query(models.SimulationBadge).filter(models.SimulationBadge.simulation_id == sim_id).count() == 0


def test_deleting_the_portfolio_takes_its_simulations_with_it(client):
    import deletion
    manager_id, portfolio_id, strategy_id, listing = make_listing(client)
    _, user_id = new_client(client)
    begin(user_id, listing, now=datetime.datetime.utcnow())
    with database.SessionLocal() as db:
        portfolio = db.get(models.Portfolio, portfolio_id)
        assert deletion.summary(db, portfolio)["simulations"] == 1
        deletion.delete(db, portfolio)
        db.commit()
        assert db.query(models.Simulation).filter(models.Simulation.portfolio_id == portfolio_id).count() == 0
        assert db.get(models.Portfolio, portfolio_id) is None


def test_the_admin_sees_the_funnel_from_start_to_purchase(client):
    from test_clients import make_manager
    with database.SessionLocal() as db:  # The admin counts the whole platform: start from none
        db.query(models.SimulationBadge).delete()
        db.query(models.Simulation).delete()
        db.commit()
    _, listing_a = make_listing(client)[::3]
    _, listing_b = make_listing(client)[::3]
    now = datetime.datetime.utcnow()
    _, bought = new_client(client)
    _, curious = new_client(client)
    _, quit_early = new_client(client)
    sim_bought = begin(bought, listing_a, now=now - datetime.timedelta(days=40), guess=10.0)  # Finished a while ago
    sim_curious = begin(curious, listing_a, now=now, guess=20.0)
    begin(quit_early, listing_b, now=now, guess=5.0)
    with database.SessionLocal() as db:
        done = db.get(models.Simulation, sim_bought)
        done.replay_done_at, done.best_streak, done.details_seen = now - datetime.timedelta(days=39), 3, "[1]"
        db.add(models.Subscription(listing_id=listing_a["id"], client_user_id=bought, status="approved", kind="new",
                                   created_at=now - datetime.timedelta(days=5)))
        db.get(models.Simulation, sim_curious).replay_done_at = now
        db.commit()

    _, admin = make_manager(role="TDM_DEV")
    headers, _ = new_client(client)
    assert client.get("/admin/simulations").status_code == 401
    assert client.get("/admin/simulations", headers=headers).status_code == 403  # A client does not see it
    r = client.get("/admin/simulations", headers=admin)
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["totals"]["started"] == 3 and m["totals"]["active"] == 2 and m["totals"]["finished"] == 1
    assert m["totals"]["converted"] == 1 and m["totals"]["conversion_pct"] == 33.3
    assert m["totals"]["finished_conversion_pct"] == 100.0 and m["totals"]["started_7d"] == 2
    steps = {f["code"]: f["count"] for f in m["funnel"]}
    assert steps == {"started": 3, "replay": 2, "xray": 1, "returned": 1, "finished": 1, "converted": 1}
    by_title = {p["title"]: p for p in m["portfolios"]}
    assert by_title[listing_a["title"]]["started"] == 2 and by_title[listing_a["title"]]["converted"] == 1
    assert by_title[listing_b["title"]]["started"] == 1 and by_title[listing_b["title"]]["conversion_pct"] == 0.0
    assert m["thermometer"]["answered"] == 3 and m["whatsapp"]["clients"] == 3
    assert [x["id"] for x in m["recent"]][0] > [x["id"] for x in m["recent"]][-1]  # The latest first
    assert next(x for x in m["recent"] if x["id"] == sim_bought)["converted"] is True
