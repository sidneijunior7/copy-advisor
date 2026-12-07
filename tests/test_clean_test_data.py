"""The launch's clean-up of test data (tools/clean_test_data.py): what is named stays, the rest goes with everything
that hangs on it, and nothing is left pointing at a row that went."""
import datetime
import os
import sys
import uuid

import pytest

os.environ["HUB_HEALTH_URL"] = "http://127.0.0.1:9/health"
os.environ["HUB_EVENTS_URL"] = "tcp://127.0.0.1:9"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import and_, select  # noqa: E402

import database  # noqa: E402
import models  # noqa: E402
import server  # noqa: E402
from test_clients import client_headers  # noqa: E402
from test_marketplace import published  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import clean_test_data  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


def user_id(email):
    db = database.SessionLocal()
    try:
        return db.query(models.User).filter(models.User.email == email).one().id
    finally:
        db.close()


def redeem(client, headers, listing, code):
    r = client.post(f"/api/marketplace/{listing['slug']}/redeem", headers=headers, json={"risk_ack": True, "code": code})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def dangling(db):
    """Every foreign key whose target row is gone: (table, column, how many)."""
    out = []
    for table in models.Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            col, target = fk.parent, fk.column
            q = select(col).where(col.isnot(None), ~col.in_(select(target)))
            n = len(db.execute(q).all())
            if n:
                out.append((table.name, col.name, n))
    return out


def test_what_is_named_stays_and_the_rest_goes_whole(client):
    keeper_id, keeper, kept_portfolio, kept_listing = published(client, title=f"Fica {uuid.uuid4().hex[:6]}")
    tester_id, tester, test_portfolio, test_listing = published(client, title=f"Teste {uuid.uuid4().hex[:6]}")
    for mgr, pid in ((keeper, kept_portfolio), (tester, test_portfolio)):
        assert client.post(f"/portfolios/{pid}/listing/promos", headers=mgr, json={"code": "LIMPA", "free_days": 30}).status_code == 200
    real, real_email = client_headers(client)
    fake, fake_email = client_headers(client)
    real_id, fake_id = user_id(real_email), user_id(fake_email)
    real_kept = redeem(client, real, kept_listing, "LIMPA")
    real_on_test = redeem(client, real, test_listing, "LIMPA")
    fake_kept = redeem(client, fake, kept_listing, "LIMPA")

    now = datetime.datetime.utcnow()
    db = database.SessionLocal()
    try:
        db.add_all([
            models.MasterAccount(manager_id=tester_id, master_login=uuid.uuid4().int % 10**8, trade_mode="demo"),
            models.AccessLog(user_id=fake_id, event="login", ip="127.0.0.1", created_at=now),
            models.AccountSnapshot(kind="slave", owner_id=fake_kept, login=1, hour=now.replace(minute=0, second=0, microsecond=0)),
        ])
        db.commit()
    finally:
        db.close()

    # Everybody else in this test database stays too: only the tester trader and the fake client go
    db = database.SessionLocal()
    try:
        everyone = {u.id for u in db.query(models.User)}
        keep = everyone - {tester_id, fake_id}
        c = clean_test_data.Cleaner(db, keep)
        assert set(c.users) == {tester_id, fake_id}
        assert set(c.portfolios) == {test_portfolio}
        assert [l.id for l in c.licenses] == [fake_kept]
        assert c.stripe_live() == []
        before = dangling(db)
        c.run()
        assert dangling(db) == before  # Nothing left pointing at a row that went
        q = db.query
        assert q(models.User).filter(models.User.id.in_([tester_id, fake_id])).count() == 0
        assert q(models.Portfolio).filter(models.Portfolio.id == test_portfolio).count() == 0
        assert q(models.Listing).filter(models.Listing.portfolio_id == test_portfolio).count() == 0
        assert q(models.License).filter(models.License.id.in_([fake_kept, real_on_test])).count() == 0
        assert q(models.MasterAccount).filter(models.MasterAccount.manager_id == tester_id).count() == 0
        assert q(models.AccessLog).filter(models.AccessLog.user_id == fake_id).count() == 0
        assert q(models.AccountSnapshot).filter(and_(models.AccountSnapshot.kind == "slave",
                                                     models.AccountSnapshot.owner_id == fake_kept)).count() == 0
        # The kept trader's portfolio, listing and its real client stay
        assert q(models.Portfolio).filter(models.Portfolio.id == kept_portfolio).count() == 1
        assert q(models.Listing).filter(models.Listing.portfolio_id == kept_portfolio).count() == 1
        assert q(models.License).filter(models.License.id == real_kept).count() == 1
        assert q(models.User).filter(models.User.id.in_([keeper_id, real_id])).count() == 2
        assert c.counts["users"] == 2 and c.counts["portfolios"] == 1
    finally:
        db.rollback()  # The rest of the suite keeps its data
        db.close()


def test_a_kept_portfolio_needs_its_trader(client):
    keeper_id, _, kept_portfolio, _ = published(client, title=f"Orfao {uuid.uuid4().hex[:6]}")
    db = database.SessionLocal()
    try:
        others = {u.id for u in db.query(models.User)} - {keeper_id}
        with pytest.raises(SystemExit):
            clean_test_data.Cleaner(db, others, {kept_portfolio})
    finally:
        db.close()
