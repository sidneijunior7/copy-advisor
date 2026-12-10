"""Stripe (payments.py): a listing's plans, the Checkout, the webhook approving and renewing, and the client changing
the plan or cancelling from the Mirror. Stripe itself is replaced by FakeStripe; the webhook signatures are real."""
import datetime
import json
import time
import uuid
from types import SimpleNamespace

import pytest
import stripe
from cryptography.fernet import Fernet

from fastapi.testclient import TestClient

import database
import keys
import models
import payments
import server
from test_clients import claimed_license, client_headers, fresh_limits  # noqa: F401
from test_hosting import free_pods, license_hash, make_pod, sync
from test_management import make_manager, make_portfolio
from test_marketplace import LISTING, verified_seller

SECRET = "whsec_test"
DAY = 86400


def monthly(cents, nickname=None):
    return {"active": True, "currency": "brl", "unit_amount": cents, "nickname": nickname,
            "recurring": {"interval": "month", "interval_count": 1}}


class FakeStripe:
    def __init__(self):
        self.prices = {"price_avulso": {**monthly(500), "recurring": None}}
        self.sessions, self.subscriptions, self.expired = {}, {}, []
        self.updates, self.cancelled, self.item_changes = [], [], []
        self.decline = False  # The card refuses the next charge
        ns = SimpleNamespace
        self.v1 = ns(
            prices=ns(retrieve=self._price, list=lambda _=None: ns(data=[])),
            checkout=ns(sessions=ns(create=self._create, retrieve=lambda i: ns(status=self.sessions[i]["status"]),
                                    expire=self._expire)),
            subscriptions=ns(retrieve=lambda i: self._dict(self.subscriptions[i]), update=self._update,
                             cancel=self._cancel),
            subscription_items=ns(create=self._add_item, delete=self._delete_item),
            billing_portal=ns(sessions=ns(create=lambda p: ns(url=f"https://billing.stripe.test/{p['customer']}"))))

    @staticmethod
    def _dict(obj):
        return SimpleNamespace(to_dict=lambda: json.loads(json.dumps(obj)))

    def _price(self, price_id):
        if price_id not in self.prices:
            raise stripe.InvalidRequestError("No such price", "id")
        return self._dict(self.prices[price_id])

    def _create(self, params):
        sid = f"cs_{len(self.sessions) + 1}"
        self.sessions[sid] = {"status": "open", "params": params}
        return SimpleNamespace(id=sid, url=f"https://checkout.stripe.test/{sid}")

    def _expire(self, sid):
        self.sessions[sid]["status"] = "expired"
        self.expired.append(sid)

    def _update(self, sub_id, params):
        s = self.subscriptions[sub_id]
        if "items" in params:
            if self.decline:  # pending_if_incomplete: the change waits on the payment
                s["pending_update"] = {"subscription_items": params["items"]}
                return self._dict(s)
            change = params["items"][0]
            item = next(i for i in s["items"]["data"] if i["id"] == change["id"])
            if "price" in change:
                item["price"] = {"id": change["price"]}
            if "quantity" in change:
                item["quantity"] = change["quantity"]
        if "cancel_at_period_end" in params:
            s["cancel_at_period_end"] = params["cancel_at_period_end"]
        self.updates.append((sub_id, params))
        return self._dict(s)

    def _add_item(self, params):
        s = self.subscriptions[params["subscription"]]
        end = s["items"]["data"][0]["current_period_end"]
        item = {"id": f"si_{uuid.uuid4().hex[:10]}", "price": {"id": params["price"]}, "current_period_end": end}
        s["items"]["data"].append(item)
        self.item_changes.append(("add", params))
        return self._dict(item)

    def _delete_item(self, item_id, params):
        for s in self.subscriptions.values():
            if any(i["id"] == item_id for i in s["items"]["data"]):
                s["items"]["data"] = [i for i in s["items"]["data"] if i["id"] != item_id]
                self.item_changes.append(("delete", item_id, params))
                return self._dict({"id": item_id, "deleted": True})
        raise stripe.InvalidRequestError("No such subscription item", "id")

    def _cancel(self, sub_id):
        self.subscriptions[sub_id]["status"] = "canceled"
        self.cancelled.append(sub_id)
        return self._dict(self.subscriptions[sub_id])



    def pay(self, sid, status="active", period_days=30, customer="cus_1"):
        """What Stripe does when the client pays a Checkout: a subscription with the Checkout's metadata."""
        params = self.sessions[sid]["params"]
        now = int(time.time())
        trial_end = params["subscription_data"].get("trial_end")
        sub_id = f"sub_{uuid.uuid4().hex[:14]}"  # Unique, as Stripe's: the test database outlives each FakeStripe
        self.subscriptions[sub_id] = {
            "id": sub_id, "customer": customer, "status": "trialing" if trial_end else status, "trial_end": trial_end,
            "cancel_at_period_end": False, "metadata": params["subscription_data"]["metadata"],
            "items": {"data": [{"id": f"si_{sub_id}_{n}", "price": {"id": line["price"]}, "quantity": line["quantity"],
                                "current_period_end": trial_end or now + period_days * DAY}
                               for n, line in enumerate(params["line_items"])]}}
        self.sessions[sid]["status"] = "complete"
        return {"type": "checkout.session.completed",
                "data": {"object": {"id": sid, "mode": "subscription", "subscription": sub_id,
                                    "client_reference_id": params["client_reference_id"]}}}


@pytest.fixture
def fake(monkeypatch):
    fake = FakeStripe()
    fake.updates, fake.cancelled, fake.item_changes = [], [], []
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("HOSTING_SECRET", Fernet.generate_key().decode())
    monkeypatch.setattr(payments, "_client", lambda: fake)
    monkeypatch.setattr(payments, "_client_for_key", lambda _: fake)
    return fake


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


def configure_manager_stripe(client, mgr, secret_key="sk_test_mgrtest1234", webhook_secret=SECRET):
    r = client.put("/me/stripe", headers=mgr, json={"secret_key": secret_key, "webhook_secret": webhook_secret})
    assert r.status_code == 200, r.text
    return r.json()["webhook_url"].rsplit("/", 1)[1]


def send(client, event, secret=SECRET):
    obj = (event.get("data") or {}).get("object") or {}
    ours = (obj.get("metadata") or {}).get("subscription_id") or obj.get("client_reference_id")
    stripe_id = obj.get("subscription") if obj.get("mode") == "subscription" else obj.get("id")
    path = "/api/stripe/webhook"
    db = database.SessionLocal()
    try:
        sub = None
        if ours and str(ours).isdigit():
            sub = db.get(models.Subscription, int(ours))
        elif stripe_id and str(stripe_id).startswith("sub_"):
            sub = db.query(models.Subscription).filter(models.Subscription.stripe_subscription_id == stripe_id).first()
        if sub is not None and sub.stripe_owner_user_id is not None:
            owner = db.get(models.User, sub.stripe_owner_user_id)
            if owner and owner.stripe_webhook_token:
                path = f"/api/stripe/webhook/{owner.stripe_webhook_token}"
    finally:
        db.close()
    body = json.dumps(event)
    header = stripe.WebhookSignature.generate_signature_header(body, secret)
    return client.post(path, content=body, headers={"stripe-signature": header, "content-type": "application/json"})


def new_prices(fake):
    """Prices of their own: the test database is shared, and a price has one listing."""
    tag = uuid.uuid4().hex[:10]
    small, big = f"price_{tag}a", f"price_{tag}b"
    fake.prices[small], fake.prices[big] = monthly(6990), monthly(22490, "5 contratos")
    return small, big


def stripe_listing(client, fake):
    small, big = new_prices(fake)
    manager_id, mgr = make_manager()
    portfolio_id, _ = make_portfolio(manager_id, with_strategy=True)
    assert client.put("/me/profile", headers=mgr, json={"name": "Gestor Teste"}).status_code == 200
    verified_seller(client, mgr)
    configure_manager_stripe(client, mgr)
    r = client.put(f"/portfolios/{portfolio_id}/listing", headers=mgr,
                   json={**LISTING, "title": f"Stripe {uuid.uuid4().hex[:6]}", "price": 1, "default_days": 7,
                         "plans": [{"stripe_price_id": small, "max_lots": 2}, {"stripe_price_id": big, "max_lots": 5}]})
    assert r.status_code == 200, r.text
    assert client.post(f"/portfolios/{portfolio_id}/listing/publish", headers=mgr).status_code == 200
    return mgr, r.json()


def mine(client, headers, license_id):
    return next(l for l in client.get("/me/licenses", headers=headers).json()["licenses"] if l["id"] == license_id)


def paid_license(client, fake, plan=0, **body):
    """A client that subscribed to a plan and paid: its license, the Checkout's event and the Stripe subscription."""
    mgr, listing = stripe_listing(client, fake)
    cli, _ = client_headers(client)
    sub = client.post(f"/api/marketplace/{listing['slug']}/subscribe", headers=cli,
                      json={"risk_ack": True, "plan_id": listing["plans"][plan]["id"], **body}).json()
    sid = client.post(f"/me/subscriptions/{sub['id']}/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    event = fake.pay(sid)
    assert send(client, event).status_code == 200
    [lic] = client.get("/me/licenses", headers=cli).json()["licenses"]
    return cli, listing, lic, fake.subscriptions[event["data"]["object"]["subscription"]]


def test_plans_take_price_currency_and_period_from_stripe(client, fake):
    mgr, listing = stripe_listing(client, fake)
    small, big = listing["plans"]
    assert (small["name"], small["max_lots"], small["price"]) == ("Até 2 contratos", 2, 69.9)
    assert (big["name"], big["max_lots"], big["price"]) == ("5 contratos", 5, 224.9)  # The nickname in Stripe
    assert (listing["price"], listing["currency"], listing["default_days"]) == (69.9, "BRL", 30)  # From the cheapest
    assert listing["pay_online"]
    public = client.get(f"/api/marketplace/{listing['slug']}").json()
    assert public["pay_online"] and [p["id"] for p in public["plans"]] == [small["id"], big["id"]]
    assert "stripe_price_id" not in public["plans"][0]
    sim = client.get(f"/api/marketplace/{listing['slug']}/simulation").json()
    assert [(s["plan_id"], s["lots"], s["price"], s["recommended_capital"]) for s in sim["steps"]] == [
        (small["id"], 2, 69.9, 5000.0),
        (big["id"], 5, 224.9, 12500.0),
    ]

    url = f"/portfolios/{listing['portfolio_id']}/listing"
    for bad in ("price_nao_existe", "price_avulso", "preco"):
        r = client.put(url, headers=mgr, json={**LISTING, "plans": [{"stripe_price_id": bad, "max_lots": 1}]})
        assert r.status_code == 422, bad
    other_id, other_mgr = make_manager()
    other_portfolio, _ = make_portfolio(other_id)
    r = client.put(f"/portfolios/{other_portfolio}/listing", headers=other_mgr,
                   json={**LISTING, "plans": [{"stripe_price_id": small["stripe_price_id"], "max_lots": 2}]})
    assert r.status_code == 409  # One listing per price

    # A plan left out is archived, and comes back as it was when put back
    r = client.put(url, headers=mgr, json={**LISTING, "plans": [{"stripe_price_id": big["stripe_price_id"], "max_lots": 5}]})
    assert [p["id"] for p in r.json()["plans"]] == [big["id"]]
    r = client.put(url, headers=mgr, json={**LISTING, "plans": [{"stripe_price_id": small["stripe_price_id"], "max_lots": 3},
                                                                {"stripe_price_id": big["stripe_price_id"], "max_lots": 5}]})
    assert r.json()["plans"][0]["id"] == small["id"] and r.json()["plans"][0]["max_lots"] == 3


def test_paying_approves_the_request_and_each_renewal_extends_the_license(client, fake):
    _, listing = stripe_listing(client, fake)
    small, big = listing["plans"]
    cli, email = client_headers(client)
    url = f"/api/marketplace/{listing['slug']}/subscribe"
    assert client.post(url, headers=cli, json={"risk_ack": True}).status_code == 422  # A plan first
    sub = client.post(url, headers=cli, json={"risk_ack": True, "plan_id": small["id"]}).json()
    assert sub["listing"]["pay_online"] and sub["status"] == "pending"
    # Back from the Checkout, on another plan: the same request
    again = client.post(url, headers=cli, json={"risk_ack": True, "plan_id": big["id"]}).json()
    assert again["id"] == sub["id"] and again["plan"]["id"] == big["id"]
    first = client.post(f"/me/subscriptions/{sub['id']}/checkout", headers=cli).json()["url"]
    second = client.post(f"/me/subscriptions/{sub['id']}/checkout", headers=cli).json()["url"]
    sid = second.rsplit("/", 1)[1]
    assert first != second and fake.expired == [first.rsplit("/", 1)[1]]  # One request is never paid twice
    params = fake.sessions[sid]["params"]
    assert params["customer_email"] == email and params["line_items"] == [{"price": big["stripe_price_id"], "quantity": 1}]

    assert send(client, fake.pay(sid), secret="whsec_outro").status_code == 400
    assert client.get("/me/licenses", headers=cli).json()["licenses"] == []
    event = fake.pay(sid)
    assert send(client, event).status_code == 200
    assert send(client, event).status_code == 200  # Stripe sends it again: still one license
    [lic] = client.get("/me/licenses", headers=cli).json()["licenses"]
    assert lic["valid"] and lic["mt5_login"] is None and lic["max_lots"] == 5
    assert lic["billing"]["status"] == "active" and lic["billing"]["plan"]["id"] == big["id"]
    expiry = datetime.datetime.fromisoformat(lic["expires_at"])
    assert 31 <= (expiry - datetime.datetime.utcnow()).days <= 32  # The paid month plus the grace
    [mine] = client.get("/me/subscriptions", headers=cli).json()
    assert mine["status"] == "approved" and mine["paid_online"]

    # The next month: Stripe advances the period and says so
    s = fake.subscriptions[event["data"]["object"]["subscription"]]
    s["items"]["data"][0]["current_period_end"] += 30 * DAY
    assert send(client, {"type": "customer.subscription.updated", "data": {"object": s}}).status_code == 200
    [lic] = client.get("/me/licenses", headers=cli).json()["licenses"]
    assert 61 <= (datetime.datetime.fromisoformat(lic["expires_at"]) - datetime.datetime.utcnow()).days <= 62

    # A failed renewal changes nothing: the license runs out on its own
    s["status"] = "past_due"
    s["items"]["data"][0]["current_period_end"] += 30 * DAY
    send(client, {"type": "customer.subscription.updated", "data": {"object": s}})
    [lic] = client.get("/me/licenses", headers=cli).json()["licenses"]
    assert 61 <= (datetime.datetime.fromisoformat(lic["expires_at"]) - datetime.datetime.utcnow()).days <= 62
    assert lic["billing"]["status"] == "past_due"

    assert client.post(f"/me/subscriptions/{sub['id']}/portal", headers=cli).json()["url"] == "https://billing.stripe.test/cus_1"


def test_the_client_changes_the_plan_in_the_mirror(client, fake):
    cli, listing, lic, s = paid_license(client, fake, plan=0)
    small, big = listing["plans"]
    sub_id = lic["billing"]["subscription_id"]
    assert lic["max_lots"] == 2
    assert client.post(f"/me/subscriptions/{sub_id}/plan", headers=cli, json={"plan_id": small["id"]}).status_code == 409

    fake.decline = True  # The difference is not paid: nothing changes
    r = client.post(f"/me/subscriptions/{sub_id}/plan", headers=cli, json={"plan_id": big["id"]})
    assert r.status_code == 402
    assert mine(client, cli, lic["id"])["max_lots"] == 2

    fake.decline = False
    s.pop("pending_update")
    r = client.post(f"/me/subscriptions/{sub_id}/plan", headers=cli, json={"plan_id": big["id"]})
    assert r.status_code == 200 and r.json()["plan"]["id"] == big["id"]
    _, params = fake.updates[-1]
    assert params["proration_behavior"] == "always_invoice" and params["items"][0]["id"] == f"si_{s['id']}_0"
    after = mine(client, cli, lic["id"])
    assert after["max_lots"] == 5 and after["billing"]["plan"]["id"] == big["id"]

    # Changed on Stripe's side too (the webhook): back to the small plan
    s["items"]["data"][0]["price"] = {"id": small["stripe_price_id"]}
    send(client, {"type": "customer.subscription.updated", "data": {"object": s}})
    assert mine(client, cli, lic["id"])["max_lots"] == 2


def test_the_client_cancels_and_resumes_the_renewal(client, fake):
    cli, _, lic, s = paid_license(client, fake)
    sub_id = lic["billing"]["subscription_id"]
    r = client.post(f"/me/subscriptions/{sub_id}/renewal", headers=cli, json={"renew": False})
    assert r.status_code == 200 and r.json()["stripe_cancel_at_period_end"]
    after = mine(client, cli, lic["id"])
    assert after["valid"] and after["billing"]["cancel_at_period_end"] and after["expires_at"] == lic["expires_at"]
    r = client.post(f"/me/subscriptions/{sub_id}/renewal", headers=cli, json={"renew": True})
    assert not r.json()["stripe_cancel_at_period_end"]
    assert client.post(f"/me/subscriptions/{sub_id}/renewal", headers=client_headers(client)[0],
                       json={"renew": False}).status_code == 404


def test_renewing_a_license_with_time_left_charges_only_when_it_ends(client, fake):
    cli, listing, lic, s = paid_license(client, fake, plan=1, mt5_login=uuid.uuid4().int % 10**8)
    # Renews by itself: no request by hand
    assert client.post(f"/me/licenses/{lic['id']}/renew", headers=cli).status_code == 409

    # Ended in Stripe: renewing again, on the same plan, subscribes from the license's end without charging today
    s["status"] = "canceled"
    send(client, {"type": "customer.subscription.deleted", "data": {"object": s}})
    renewal = client.post(f"/me/licenses/{lic['id']}/renew", headers=cli).json()
    assert renewal["kind"] == "renewal" and renewal["plan"]["id"] == listing["plans"][1]["id"]
    sid = client.post(f"/me/subscriptions/{renewal['id']}/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    trial_end = fake.sessions[sid]["params"]["subscription_data"]["trial_end"]
    expires = datetime.datetime.fromisoformat(lic["expires_at"]).replace(tzinfo=datetime.timezone.utc)
    assert trial_end == int(expires.timestamp())
    send(client, fake.pay(sid))
    after = mine(client, cli, lic["id"])
    assert after["billing"]["status"] == "trialing"
    gained = datetime.datetime.fromisoformat(after["expires_at"]) - datetime.datetime.fromisoformat(lic["expires_at"])
    assert gained == payments.GRACE  # No free month: the charge at the trial's end extends it


def test_a_request_answered_by_hand_closes_its_checkout(client, fake):
    mgr, listing = stripe_listing(client, fake)
    cli, _ = client_headers(client)
    sub = client.post(f"/api/marketplace/{listing['slug']}/subscribe", headers=cli,
                      json={"risk_ack": True, "plan_id": listing["plans"][0]["id"]}).json()
    sid = client.post(f"/me/subscriptions/{sub['id']}/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    assert client.post(f"/subscriptions/{sub['id']}/reject", headers=mgr, json={}).status_code == 200
    assert fake.sessions[sid]["status"] == "expired"
    assert client.post(f"/me/subscriptions/{sub['id']}/checkout", headers=cli).status_code == 409


def test_without_stripe_the_listing_keeps_the_manual_flow(client, monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    manager_id, mgr = make_manager()
    portfolio_id, _ = make_portfolio(manager_id)
    r = client.put(f"/portfolios/{portfolio_id}/listing", headers=mgr,
                   json={**LISTING, "plans": [{"stripe_price_id": "price_x", "max_lots": 1}]})
    assert r.status_code == 409
    r = client.put(f"/portfolios/{portfolio_id}/listing", headers=mgr, json=LISTING)
    assert r.status_code == 200 and not r.json()["pay_online"] and r.json()["plans"] == []
    assert client.post("/api/stripe/webhook", content=b"{}").status_code == 503


def test_platform_stripe_key_never_allows_manager_plans_without_manager_key(client, fake):
    manager_id, mgr = make_manager()
    portfolio_id, _ = make_portfolio(manager_id)
    r = client.put(f"/portfolios/{portfolio_id}/listing", headers=mgr,
                   json={**LISTING, "plans": [{"stripe_price_id": "price_x", "max_lots": 1}]})
    assert r.status_code == 409


# --- Hosting ---

@pytest.fixture
def hosting_on(monkeypatch, fake):
    monkeypatch.setenv("HOSTING_SECRET", Fernet.generate_key().decode())
    fake.prices["price_hosting"] = monthly(4990, "Hospedagem")
    monkeypatch.setenv("STRIPE_HOSTING_PRICE_ID", "price_hosting")
    payments._terms_cache.clear()
    free_pods()
    return fake


def hosting_of(client, cli, license_id):
    return mine(client, cli, license_id)["hosting"]


def terminal_version(license_id):
    db = database.SessionLocal()
    try:
        return db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == license_id).one().config_version
    finally:
        db.close()


def test_the_client_pays_for_hosting_and_the_terminal_runs_only_while_paid(client, hosting_on):
    fake = hosting_on
    _, _, _, lic, cli, email = claimed_license(client)
    old_hash = license_hash(lic["id"])
    offer = client.get("/me/licenses", headers=cli).json()
    assert offer["hosting_price"] == {"price": 49.9, "currency": "BRL", "days": 30} and not offer["hosting_room"]
    pod = make_pod("billing-pod")
    assert sync(client, pod) == []
    assert client.get("/me/licenses", headers=cli).json()["hosting_room"]

    r = client.put(f"/me/licenses/{lic['id']}/hosting", headers=cli, json={"server": "Tickmill-Demo", "password": "p4ss"})
    assert r.status_code == 200
    h = hosting_of(client, cli, lic["id"])
    assert h["state"] == "unpaid" and not h["billing"]["exempt"] and not h["billing"]["paid"]
    assert license_hash(lic["id"]) == old_hash  # Not paid yet: the client's own EA keeps copying
    assert sync(client, pod) == []  # Nothing to run before the payment

    first = client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    sid = client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    assert fake.sessions[first]["status"] == "expired"  # Never paid twice
    params = fake.sessions[sid]["params"]
    assert params["line_items"] == [{"price": "price_hosting", "quantity": 1}] and params["customer_email"] == email
    event = fake.pay(sid)
    assert send(client, event).status_code == 200
    s = fake.subscriptions[event["data"]["object"]["subscription"]]

    view = mine(client, cli, lic["id"])
    assert view["billing"] is None  # Apart from the portfolio's subscription
    assert view["hosting"]["billing"]["paid"] and view["hosting"]["billing"]["status"] == "active"
    [t] = sync(client, pod)
    assert t["enabled"] and t["password"] == "p4ss"
    assert keys.key_hash(t["license_key"]) == license_hash(lic["id"]) != old_hash  # The key moves to the pod now
    assert client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli).status_code == 409

    # Cancelled: runs until the paid period ends
    r = client.post(f"/me/licenses/{lic['id']}/hosting/renewal", headers=cli, json={"renew": False})
    assert r.status_code == 200 and r.json()["hosting"]["billing"]["cancel_at_period_end"]
    assert sync(client, pod)[0]["enabled"]
    s["status"], s["cancel_at_period_end"] = "canceled", True  # Stripe ends it with the period
    send(client, {"type": "customer.subscription.deleted", "data": {"object": s}})
    [t] = sync(client, pod)
    assert not t["enabled"] and "password" not in t
    assert hosting_of(client, cli, lic["id"])["state"] == "unpaid"

    # Subscribing again: a new version, so the pod starts the stopped terminal
    version = terminal_version(lic["id"])
    sid = client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    event = fake.pay(sid)
    send(client, event)
    send(client, {"type": "customer.subscription.deleted", "data": {"object": s}})  # The old one, late: ignored
    [t] = sync(client, pod)
    assert t["enabled"] and t["config_version"] == version + 1

    # Removing the hosting ends its subscription
    assert client.delete(f"/me/licenses/{lic['id']}/hosting", headers=cli).status_code == 200
    assert fake.cancelled == [event["data"]["object"]["subscription"]]
    assert sync(client, pod) == []


def test_a_failed_renewal_stops_the_terminal_after_the_grace():
    now = datetime.datetime(2026, 10, 26)
    t = models.HostedTerminal(exempt=False, stripe_status="past_due", stripe_period_end=now - datetime.timedelta(days=1))
    assert payments.hosting.paid(t, now)
    assert not payments.hosting.paid(t, now + payments.hosting.GRACE)
    t.stripe_status = "unpaid"  # Stripe gave up: at once
    assert not payments.hosting.paid(t, now)
    assert payments.hosting.paid(models.HostedTerminal(exempt=True), now)


def test_hosting_by_the_manager_is_exempt(client, hosting_on):
    _, mgr, _, lic, cli, _ = claimed_license(client)
    old_hash = license_hash(lic["id"])
    assert client.put(f"/licenses/{lic['id']}/hosting", headers=mgr, json={"server": "Demo", "password": "x"}).status_code == 200
    assert license_hash(lic["id"]) != old_hash
    h = hosting_of(client, cli, lic["id"])
    assert h["billing"]["exempt"] and h["billing"]["paid"] and h["state"] == "pending"
    assert client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli).status_code == 409
    [t] = sync(client, make_pod("exempt-pod"))
    assert t["enabled"]


def test_the_admin_sees_every_terminal_and_decides_who_pays(client, hosting_on):
    _, mgr, _, lic, cli, email = claimed_license(client)
    client.put(f"/licenses/{lic['id']}/hosting", headers=mgr, json={"server": "Demo", "password": "x"})
    pod = make_pod("admin-pod")
    [t] = sync(client, pod)
    _, admin = make_manager(role="TDM_DEV")
    assert client.get("/admin/hosting", headers=cli).status_code == 403
    out = client.get("/admin/hosting", headers=admin).json()
    assert out["charged"] and out["price"]["price"] == 49.9
    row = next(r for r in out["terminals"] if r["license_id"] == lic["id"])
    assert row["client"]["email"] == email and row["billing"]["exempt"] and "password" not in row
    assert next(p for p in out["pods"] if p["name"] == "admin-pod")["running"] == 1

    # Charged from now on: without a paid subscription, it stops
    r = client.put(f"/admin/hosting/{row['id']}/exempt", headers=admin, json={"exempt": False})
    assert r.status_code == 200 and r.json()["state"] == "unpaid"
    assert not sync(client, pod)[0]["enabled"]
    # Exempt again: a new version, so the pod starts it
    client.put(f"/admin/hosting/{row['id']}/exempt", headers=admin, json={"exempt": True})
    [again] = sync(client, pod)
    assert again["enabled"] and again["config_version"] == t["config_version"] + 1


def test_no_room_in_the_pods_no_hosting_for_sale(client, hosting_on):
    fake = hosting_on
    _, _, _, lic, cli, _ = claimed_license(client)
    body = {"server": "Tickmill-Demo", "password": "p4ss"}
    assert client.put(f"/me/licenses/{lic['id']}/hosting", headers=cli, json=body).status_code == 409  # No pod online
    pod = make_pod("full-pod")
    sync(client, pod, capacity=1)
    assert client.put(f"/me/licenses/{lic['id']}/hosting", headers=cli, json=body).status_code == 200

    # A manager's terminal takes the only room before the client pays
    _, mgr, _, other, _, _ = claimed_license(client)
    assert client.put(f"/licenses/{other['id']}/hosting", headers=mgr, json={"server": "Demo", "password": "x"}).status_code == 200
    assert len(sync(client, pod, capacity=1)) == 1
    assert not client.get("/me/licenses", headers=cli).json()["hosting_room"]
    opened = len(fake.sessions)
    assert client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli).status_code == 409
    assert len(fake.sessions) == opened  # Refused before Stripe

    sync(client, pod, capacity=2)  # Room again
    assert client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli).status_code == 200


def test_the_admins_hear_of_a_paid_terminal_waiting_for_a_pod(client, hosting_on):
    fake = hosting_on
    _, _, _, lic, cli, email = claimed_license(client)
    pod = make_pod("busy-pod")
    sync(client, pod, capacity=1)
    client.put(f"/me/licenses/{lic['id']}/hosting", headers=cli, json={"server": "Tickmill-Demo", "password": "p4ss"})
    sid = client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    send(client, fake.pay(sid))
    free_pods()  # The pod is gone before it took the terminal
    h = hosting_of(client, cli, lic["id"])
    assert h["state"] == "pending" and "preparando" in h["detail"]

    db = database.SessionLocal()
    try:
        t = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic["id"]).one()
        now = datetime.datetime.utcnow()
        assert payments.hosting.queue_alerts(db, now) == []  # Not long enough yet
        later = now + payments.hosting.QUEUE_ALERT_AFTER + datetime.timedelta(seconds=1)
        assert [x.id for x in payments.hosting.queue_alerts(db, later)] == [t.id]
        db.commit()
        assert payments.hosting.queue_alerts(db, later) == []  # Once
    finally:
        db.close()

    [taken] = sync(client, make_pod("new-pod"))  # A pod takes it: the mark goes, for a later wait
    assert taken["enabled"]
    db = database.SessionLocal()
    try:
        assert db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic["id"]).one().queue_alerted_at is None
    finally:
        db.close()


def legacy_bundle(client, s):
    """Simulates a portfolio subscription created on the platform account before hosting became a separate checkout."""
    db = database.SessionLocal()
    try:
        sub = db.query(models.Subscription).filter(models.Subscription.stripe_subscription_id == s["id"]).one()
        sub.stripe_owner_user_id = None
        if sub.stripe_customer_id and not sub.client.stripe_customer_id:
            sub.client.stripe_customer_id = sub.stripe_customer_id
        db.commit()
    finally:
        db.close()
    s["items"]["data"].append({
        "id": f"si_{s['id']}_h", "price": {"id": "price_hosting"}, "quantity": 1,
        "current_period_end": s["items"]["data"][0]["current_period_end"],
    })
    assert send(client, {"type": "customer.subscription.updated", "data": {"object": s}}).status_code == 200


def test_the_portfolio_checkout_never_charges_hosting(client, hosting_on):
    fake = hosting_on
    login = int(uuid.uuid4().int % 10**9)
    cli, listing, lic, _ = paid_license(client, fake, plan=0, wants_hosting=True, mt5_login=login)
    small, _ = listing["plans"]
    params = fake.sessions[next(reversed(fake.sessions))]["params"]
    assert params["line_items"] == [{"price": small["stripe_price_id"], "quantity": 1}]
    assert lic["valid"] and lic["max_lots"] == 2 and lic["billing"]["plan"]["id"] == small["id"]

    # Hosting is set up and paid separately on the license
    pod = make_pod("separate-pod")
    sync(client, pod, capacity=2)
    r = client.put(f"/me/licenses/{lic['id']}/hosting", headers=cli, json={"server": "Tickmill-Demo", "password": "p4ss"})
    assert r.status_code == 200, r.text
    assert not r.json()["billing"]["paid"] and r.json()["billing"]["status"] is None

    opened = len(fake.sessions)
    r = client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli)
    assert r.status_code == 200 and len(fake.sessions) == opened + 1
    h_sid = r.json()["url"].rsplit("/", 1)[1]
    h_params = fake.sessions[h_sid]["params"]
    assert h_params["line_items"] == [{"price": "price_hosting", "quantity": 1}]
    assert "trial_end" not in h_params["subscription_data"]


def test_a_legacy_hosting_item_keeps_working_but_is_not_resumed(client, hosting_on):
    fake = hosting_on
    login = int(uuid.uuid4().int % 10**9)
    cli, listing, lic, s = paid_license(client, fake, plan=0, wants_hosting=False, mt5_login=login)
    _, big = listing["plans"]
    legacy_bundle(client, s)

    # Set up after paying: already paid, so it does not wait for room, and no second payment is opened
    old_hash = license_hash(lic["id"])
    r = client.put(f"/me/licenses/{lic['id']}/hosting", headers=cli, json={"server": "Tickmill-Demo", "password": "p4ss"})
    assert r.status_code == 200, r.text
    assert r.json()["billing"]["paid"] and r.json()["billing"]["status"] == "active" and r.json()["billing"]["bundled"]
    opened = len(fake.sessions)
    r = client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli)
    assert r.status_code == 409 and len(fake.sessions) == opened  # Already paid
    pod = make_pod("bundled-pod")
    [t] = sync(client, pod)
    assert t["enabled"] and keys.key_hash(t["license_key"]) == license_hash(lic["id"]) != old_hash

    # The plan changes on its own item; the legacy hosting stays
    r = client.post(f"/me/subscriptions/{lic['billing']['subscription_id']}/plan", headers=cli, json={"plan_id": big["id"]})
    assert r.status_code == 200, r.text
    assert sorted(i["price"]["id"] for i in s["items"]["data"]) == sorted([big["stripe_price_id"], "price_hosting"])
    assert mine(client, cli, lic["id"])["max_lots"] == 5

    # Cancelling the hosting takes its item out: the terminal runs until the period paid, the portfolio goes on
    r = client.post(f"/me/licenses/{lic['id']}/hosting/renewal", headers=cli, json={"renew": False})
    assert r.status_code == 200 and r.json()["hosting"]["billing"]["cancel_at_period_end"]
    assert [c[0] for c in fake.item_changes] == ["delete"] and fake.cancelled == []
    send(client, {"type": "customer.subscription.updated", "data": {"object": s}})
    assert sync(client, pod)[0]["enabled"] and mine(client, cli, lic["id"])["valid"]

    # Resuming back into the portfolio subscription is refused
    r = client.post(f"/me/licenses/{lic['id']}/hosting/renewal", headers=cli, json={"renew": True})
    assert r.status_code == 409
    assert all(c[0] != "add" for c in fake.item_changes)

    # Subscribing separately starts charging only when the paid period ends (trial_end)
    r = client.post(f"/me/licenses/{lic['id']}/hosting/checkout", headers=cli)
    assert r.status_code == 200, r.text
    h_sid = r.json()["url"].rsplit("/", 1)[1]
    h_params = fake.sessions[h_sid]["params"]
    assert h_params["line_items"] == [{"price": "price_hosting", "quantity": 1}]
    assert abs(h_params["subscription_data"]["trial_end"] - s["items"]["data"][0]["current_period_end"]) <= 5

    event = fake.pay(h_sid)
    new_sub_id = event["data"]["object"]["subscription"]
    assert send(client, event).status_code == 200
    db = database.SessionLocal()
    try:
        row = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic["id"]).one()
        assert row.stripe_item_id is None and row.stripe_subscription_id == new_sub_id
    finally:
        db.close()
    assert sync(client, pod)[0]["enabled"]


def test_the_portfolio_ending_stops_the_hosting_paid_with_it(client, hosting_on):
    fake = hosting_on
    login = int(uuid.uuid4().int % 10**9)
    cli, _, lic, s = paid_license(client, fake, wants_hosting=False, mt5_login=login)
    legacy_bundle(client, s)
    pod = make_pod("bundled-end-pod")
    client.put(f"/me/licenses/{lic['id']}/hosting", headers=cli, json={"server": "Tickmill-Demo", "password": "p4ss"})
    assert sync(client, pod)[0]["enabled"]
    s["status"] = "canceled"
    send(client, {"type": "customer.subscription.deleted", "data": {"object": s}})
    [t] = sync(client, pod)
    assert not t["enabled"]
    assert hosting_of(client, cli, lic["id"])["state"] == "unpaid"


def test_without_the_cloud_the_checkout_has_only_the_plan(client, hosting_on):
    fake = hosting_on
    paid_license(client, fake, wants_hosting=False)
    params = fake.sessions[next(reversed(fake.sessions))]["params"]
    assert len(params["line_items"]) == 1 and params["line_items"][0]["price"] != "price_hosting"


# --- Per unit: one price for the whole portfolio as its Master trades it, the client buys a quantity ---

def copy_scale(license_id):
    db = database.SessionLocal()
    try:
        return db.get(models.License, license_id).copy_scale
    finally:
        db.close()


def per_contract_listing(client, fake, cents=2990, unit_lots=1):
    price = f"price_{uuid.uuid4().hex[:10]}c"
    fake.prices[price] = monthly(cents)
    manager_id, mgr = make_manager()
    portfolio_id, _ = make_portfolio(manager_id, with_strategy=True)
    assert client.put("/me/profile", headers=mgr, json={"name": "Gestor Teste"}).status_code == 200
    verified_seller(client, mgr)
    configure_manager_stripe(client, mgr)
    r = client.put(f"/portfolios/{portfolio_id}/listing", headers=mgr,
                   json={**LISTING, "title": f"Por contrato {uuid.uuid4().hex[:6]}", "price": 1, "default_days": 7,
                         "plans": [{"stripe_price_id": price, "max_lots": unit_lots, "per_contract": True}]})
    assert r.status_code == 200, r.text
    assert client.post(f"/portfolios/{portfolio_id}/listing/publish", headers=mgr).status_code == 200
    return mgr, r.json()


def per_contract_license(client, fake, quantity, unit_lots=1):
    mgr, listing = per_contract_listing(client, fake, unit_lots=unit_lots)
    cli, _ = client_headers(client)
    sub = client.post(f"/api/marketplace/{listing['slug']}/subscribe", headers=cli,
                      json={"risk_ack": True, "plan_id": listing["plans"][0]["id"], "quantity": quantity}).json()
    sid = client.post(f"/me/subscriptions/{sub['id']}/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    event = fake.pay(sid)
    assert send(client, event).status_code == 200
    [lic] = client.get("/me/licenses", headers=cli).json()["licenses"]
    return cli, listing, lic, fake.subscriptions[event["data"]["object"]["subscription"]], sid


def test_a_per_contract_plan_is_the_only_one_and_the_simulator_counts_contracts(client, fake):
    mgr, listing = per_contract_listing(client, fake)
    [plan] = listing["plans"]
    assert plan["per_contract"] and plan["name"] == "Por unidade do portfólio" and plan["price"] == 29.9
    assert listing["price"] == 29.9
    sim = client.get(f"/api/marketplace/{listing['slug']}/simulation").json()
    assert len(sim["steps"]) == 100
    third = sim["steps"][2]
    assert (third["plan_id"], third["quantity"], third["lots"], third["price"], third["unit_price"]) == (plan["id"], 3, 3, 89.7, 29.9)
    assert third["name"] == "3× o portfólio"
    assert third["recommended_capital"] == 3 * sim["steps"][0]["recommended_capital"]

    small, _ = new_prices(fake)
    r = client.put(f"/portfolios/{listing['portfolio_id']}/listing", headers=mgr,
                   json={**LISTING, "plans": [{"stripe_price_id": plan["stripe_price_id"], "max_lots": 1, "per_contract": True},
                                              {"stripe_price_id": small, "max_lots": 2}]})
    assert r.status_code == 422


def test_the_checkout_charges_the_units_chosen_and_the_copy_takes_them(client, fake):
    # The Master trades 3, 4 and 3 lots: one unit is that, limited to 4 a strategy
    cli, listing, lic, s, sid = per_contract_license(client, fake, 3, unit_lots=4)
    assert fake.sessions[sid]["params"]["line_items"] == [{"price": listing["plans"][0]["stripe_price_id"], "quantity": 3}]
    assert lic["max_lots"] == 12 and copy_scale(lic["id"]) == 3  # 9, 12 and 9 lots
    assert (lic["billing"]["quantity"], lic["billing"]["lots"], lic["billing"]["pending_quantity"]) == (3, 12, None)


def test_more_contracts_are_charged_now_and_fewer_from_the_renewal(client, fake):
    cli, listing, lic, s, _ = per_contract_license(client, fake, 3)
    plan_id, sub_id = listing["plans"][0]["id"], lic["billing"]["subscription_id"]
    url = f"/me/subscriptions/{sub_id}/plan"
    assert client.post(url, headers=cli, json={"plan_id": plan_id, "quantity": 3}).status_code == 409

    fake.decline = True  # The difference is not paid: still 3
    assert client.post(url, headers=cli, json={"plan_id": plan_id, "quantity": 5}).status_code == 402
    assert mine(client, cli, lic["id"])["max_lots"] == 3
    fake.decline = False
    s.pop("pending_update")

    r = client.post(url, headers=cli, json={"plan_id": plan_id, "quantity": 5})
    assert r.status_code == 200 and r.json()["quantity"] == 5
    _, params = fake.updates[-1]
    assert params["proration_behavior"] == "always_invoice" and params["items"][0]["quantity"] == 5
    assert mine(client, cli, lic["id"])["max_lots"] == 5

    # Fewer: Stripe charges 2 from the renewal on, and the license keeps the 5 paid for until then
    r = client.post(url, headers=cli, json={"plan_id": plan_id, "quantity": 2})
    assert r.status_code == 200 and (r.json()["quantity"], r.json()["pending_quantity"]) == (5, 2)
    _, params = fake.updates[-1]
    assert params == {"items": [{"id": f"si_{s['id']}_0", "quantity": 2}], "proration_behavior": "none"}
    send(client, {"type": "customer.subscription.updated", "data": {"object": s}})  # The same period: still 5
    after = mine(client, cli, lic["id"])
    assert after["max_lots"] == 5 and after["billing"]["pending_quantity"] == 2

    # Changed its mind: 5 again, with nothing charged
    r = client.post(url, headers=cli, json={"plan_id": plan_id, "quantity": 5})
    assert r.status_code == 200 and r.json()["pending_quantity"] is None
    assert fake.updates[-1][1]["proration_behavior"] == "none" and s["items"]["data"][0]["quantity"] == 5

    # Fewer again, then more while the reduction waits: back to 5 in Stripe first, so the proration counts from there
    client.post(url, headers=cli, json={"plan_id": plan_id, "quantity": 2})
    r = client.post(url, headers=cli, json={"plan_id": plan_id, "quantity": 7})
    assert r.status_code == 200 and (r.json()["quantity"], r.json()["pending_quantity"]) == (7, None)
    (_, restore), (_, raise_) = fake.updates[-2:]
    assert restore["items"][0]["quantity"] == 5 and restore["proration_behavior"] == "none"
    assert raise_["items"][0]["quantity"] == 7 and raise_["proration_behavior"] == "always_invoice"
    assert mine(client, cli, lic["id"])["max_lots"] == 7

    # The reduction reaches the license when Stripe charges the next period
    client.post(url, headers=cli, json={"plan_id": plan_id, "quantity": 4})
    assert mine(client, cli, lic["id"])["max_lots"] == 7
    s["items"]["data"][0]["current_period_end"] += 30 * DAY
    send(client, {"type": "customer.subscription.updated", "data": {"object": s}})
    after = mine(client, cli, lic["id"])
    assert after["max_lots"] == 4 and (after["billing"]["quantity"], after["billing"]["pending_quantity"]) == (4, None)
    assert copy_scale(lic["id"]) == 4


def test_a_client_of_the_old_plans_moves_to_the_price_per_contract(client, fake):
    mgr, listing = stripe_listing(client, fake)
    cli, _ = client_headers(client)
    sub = client.post(f"/api/marketplace/{listing['slug']}/subscribe", headers=cli,
                      json={"risk_ack": True, "plan_id": listing["plans"][1]["id"]}).json()  # 5 lots
    sid = client.post(f"/me/subscriptions/{sub['id']}/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    assert send(client, fake.pay(sid)).status_code == 200
    [lic] = client.get("/me/licenses", headers=cli).json()["licenses"]

    # The manager replaces the plans with one per contract: the old ones are archived and keep renewing
    price = f"price_{uuid.uuid4().hex[:10]}c"
    fake.prices[price] = monthly(2990)
    r = client.put(f"/portfolios/{listing['portfolio_id']}/listing", headers=mgr,
                   json={**LISTING, "plans": [{"stripe_price_id": price, "max_lots": 1, "per_contract": True}]})
    assert r.status_code == 200, r.text
    [new] = r.json()["plans"]
    assert mine(client, cli, lic["id"])["max_lots"] == 5  # Nothing changes for whoever pays the old plan

    r = client.post(f"/me/subscriptions/{lic['billing']['subscription_id']}/plan", headers=cli,
                    json={"plan_id": new["id"], "quantity": 4})
    assert r.status_code == 200, r.text
    _, params = fake.updates[-1]
    assert params["items"][0]["price"] == price and params["items"][0]["quantity"] == 4
    after = mine(client, cli, lic["id"])
    assert after["max_lots"] == 4 and after["billing"]["plan"]["id"] == new["id"] and copy_scale(lic["id"]) == 4


def test_manager_stripe_config_save_validate_and_delete(client, monkeypatch):
    monkeypatch.setenv("HOSTING_SECRET", Fernet.generate_key().decode())
    mgr_fake = FakeStripe()

    def fake_for_key(key):
        if key == "sk_test_badkey9999":
            raise stripe.AuthenticationError("Invalid API Key", None, None)
        return mgr_fake

    monkeypatch.setattr(payments, "_client_for_key", fake_for_key)
    _, mgr = make_manager()

    r = client.get("/me/stripe", headers=mgr)
    assert r.status_code == 200
    body = r.json()
    assert body["configured"] is False and body["encryption_ready"] is True
    assert "/api/stripe/webhook/" in body["webhook_url"]

    assert client.put("/me/stripe", headers=mgr, json={"secret_key": "not_a_key"}).status_code == 422
    assert client.put("/me/stripe", headers=mgr, json={"webhook_secret": "not_whsec"}).status_code == 422
    assert client.put("/me/stripe", headers=mgr, json={"secret_key": "sk_test_badkey9999"}).status_code == 422

    r = client.put("/me/stripe", headers=mgr, json={"secret_key": "sk_test_mgr1234", "webhook_secret": "whsec_mgr5678"})
    assert r.status_code == 200
    saved = r.json()
    assert saved["configured"] is True
    assert saved["key_hint"] == "sk_test_••••1234"
    assert saved["webhook_hint"] == "whsec_••••5678"
    assert "sk_test_mgr1234" not in r.text and "whsec_mgr5678" not in r.text

    r = client.delete("/me/stripe", headers=mgr)
    assert r.status_code == 200
    assert r.json()["configured"] is False and r.json()["key_hint"] is None and r.json()["webhook_hint"] is None


def test_manager_stripe_full_flow_isolated_from_platform(client, fake, monkeypatch):
    monkeypatch.setenv("HOSTING_SECRET", Fernet.generate_key().decode())
    mgr_fake = FakeStripe()
    mgr_secret = "sk_test_mgrlive1111"
    mgr_whsec = "whsec_mgrsecret2222"
    clients_by_key = {mgr_secret: mgr_fake}
    monkeypatch.setattr(payments, "_client_for_key", lambda k: clients_by_key[k])

    p1 = f"price_{uuid.uuid4().hex[:10]}m1"
    p2 = f"price_{uuid.uuid4().hex[:10]}m2"
    mgr_fake.prices[p1], mgr_fake.prices[p2] = monthly(9900, "2 contratos"), monthly(19900, "5 contratos")

    manager_id, mgr = make_manager()
    _, other_mgr = make_manager()
    portfolio_id, _ = make_portfolio(manager_id, with_strategy=True)
    assert client.put("/me/profile", headers=mgr, json={"name": "Trader Próprio"}).status_code == 200
    verified_seller(client, mgr)

    assert client.put("/me/stripe", headers=mgr, json={"secret_key": mgr_secret, "webhook_secret": mgr_whsec}).status_code == 200
    webhook_token = client.get("/me/stripe", headers=mgr).json()["webhook_url"].rsplit("/", 1)[1]
    assert client.put("/me/stripe", headers=other_mgr, json={"secret_key": mgr_secret, "webhook_secret": "whsec_other9999"}).status_code == 200
    other_token = client.get("/me/stripe", headers=other_mgr).json()["webhook_url"].rsplit("/", 1)[1]

    r = client.put(f"/portfolios/{portfolio_id}/listing", headers=mgr,
                   json={**LISTING, "title": f"Trader Stripe {uuid.uuid4().hex[:6]}", "price": 1, "default_days": 7,
                         "plans": [{"stripe_price_id": p1, "max_lots": 2}, {"stripe_price_id": p2, "max_lots": 5}]})
    assert r.status_code == 200, r.text
    listing = r.json()
    assert listing["pay_online"] is True
    assert client.post(f"/portfolios/{portfolio_id}/listing/publish", headers=mgr).status_code == 200

    # Client already has a platform customer_id: manager checkout must NOT send cus_platform to manager's Stripe
    cli, email = client_headers(client)
    db = database.SessionLocal()
    try:
        u = db.query(models.User).filter(models.User.email == email).one()
        u.stripe_customer_id = "cus_platform"
        db.commit()
    finally:
        db.close()

    sub = client.post(f"/api/marketplace/{listing['slug']}/subscribe", headers=cli,
                      json={"risk_ack": True, "plan_id": listing["plans"][0]["id"]}).json()
    platform_sessions_before = len(fake.sessions)
    r = client.post(f"/me/subscriptions/{sub['id']}/checkout", headers=cli)
    assert r.status_code == 200
    assert len(fake.sessions) == platform_sessions_before
    sid = r.json()["url"].rsplit("/", 1)[1]
    assert mgr_fake.sessions[sid]["params"].get("customer") is None
    assert mgr_fake.sessions[sid]["params"]["customer_email"] == email

    # Wrong signature -> 400; another manager's webhook cannot touch this subscription
    event = mgr_fake.pay(sid, customer="cus_mgr")
    body = json.dumps(event)
    bad_sig = stripe.WebhookSignature.generate_signature_header(body, "whsec_wrong")
    assert client.post(f"/api/stripe/webhook/{webhook_token}", content=body,
                       headers={"stripe-signature": bad_sig, "content-type": "application/json"}).status_code == 400
    other_sig = stripe.WebhookSignature.generate_signature_header(body, "whsec_other9999")
    assert client.post(f"/api/stripe/webhook/{other_token}", content=body,
                       headers={"stripe-signature": other_sig, "content-type": "application/json"}).status_code == 200
    assert client.get("/me/licenses", headers=cli).json()["licenses"] == []

    # Manager's valid webhook approves it without overwriting user.stripe_customer_id
    mgr_sig = stripe.WebhookSignature.generate_signature_header(body, mgr_whsec)
    assert client.post(f"/api/stripe/webhook/{webhook_token}", content=body,
                       headers={"stripe-signature": mgr_sig, "content-type": "application/json"}).status_code == 200
    [lic] = client.get("/me/licenses", headers=cli).json()["licenses"]
    assert lic["valid"] and lic["max_lots"] == 2

    db = database.SessionLocal()
    try:
        u = db.query(models.User).filter(models.User.email == email).one()
        s_row = db.get(models.Subscription, sub["id"])
        assert u.stripe_customer_id == "cus_platform"
        assert s_row.stripe_customer_id == "cus_mgr" and s_row.stripe_owner_user_id == manager_id
    finally:
        db.close()

    # Plan change, renewal toggle and portal all hit mgr_fake (not platform fake)
    sub_id = lic["billing"]["subscription_id"]
    assert client.post(f"/me/subscriptions/{sub_id}/plan", headers=cli,
                       json={"plan_id": listing["plans"][1]["id"]}).status_code == 200
    assert len(mgr_fake.updates) == 1 and len(fake.updates) == 0
    assert client.post(f"/me/subscriptions/{sub_id}/renewal", headers=cli, json={"renew": False}).status_code == 200
    assert len(mgr_fake.updates) == 2 and len(fake.updates) == 0
    portal_res = client.post(f"/me/subscriptions/{sub_id}/portal", headers=cli)
    assert portal_res.status_code == 200 and portal_res.json()["url"] == "https://billing.stripe.test/cus_mgr"

    # Second checkout for the same manager reuses cus_mgr
    sub2 = client.post(f"/api/marketplace/{listing['slug']}/subscribe", headers=cli,
                       json={"risk_ack": True, "plan_id": listing["plans"][0]["id"], "mt5_login": 998877}).json()
    sid2 = client.post(f"/me/subscriptions/{sub2['id']}/checkout", headers=cli).json()["url"].rsplit("/", 1)[1]
    assert mgr_fake.sessions[sid2]["params"]["customer"] == "cus_mgr"
