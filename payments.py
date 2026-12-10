"""
Payments through Stripe, on the platform's own account (paying each manager directly, Stripe Connect, comes later).

A listing sells plans: each one a recurring Stripe price and the lot limit it buys. A subscription request for a plan
opens a Stripe Checkout, and the webhook approves the request once Stripe says the subscription is paid
(marketplace.approve). A plan can instead be a price per unit of the whole portfolio, as its Master trades it: the
listing's only plan, of which the client buys a quantity (the subscription item's quantity in Stripe). The copy takes
the Master's lots that many times (License.copy_scale, the hub's CFG factor), within a limit of the plan's lots (the
biggest of a strategy) times the quantity. Each renewal Stripe collects extends the license to the paid period's end plus GRACE; a failed
renewal changes nothing, the license just runs out. In the Mirror the client changes the plan (the difference is
charged or credited at once, prorated), raises the units (charged at once, prorated) or lowers them (from the next
renewal, the license keeping the units paid for until then), and cancels or resumes the renewal; the card and the invoices are on Stripe's
portal. Listings without plans keep the manager's checkout link and the approval by hand.

Hosting the client's terminal (hosting.py) is always a subscription of its own on the platform's hosting price,
opened from the license page. Subscriptions created before this change may still carry hosting as a second item of
the portfolio subscription (legacy): those are synced, cancelled and removed as before, but never created nor re-added.

Configuration: STRIPE_SECRET_KEY (sk_test_... or sk_live_...), STRIPE_WEBHOOK_SECRET (whsec_...), PUBLIC_URL and,
to charge for hosting, STRIPE_HOSTING_PRICE_ID (a recurring price_...).
"""
import datetime
import json
import logging
import os
import time
from typing import List, Optional, Tuple

from cryptography.fernet import InvalidToken
import stripe
from sqlalchemy.orm import Session

import hosting
import mailer
import marketplace
import models

logger = logging.getLogger("payments")

GRACE = datetime.timedelta(days=2)  # Stripe retries a failed renewal for days: the copy does not stop at the first try
PAID = ("active", "trialing")
RENEWING = ("active", "trialing", "past_due")  # A live Stripe subscription: no renewal request by hand
PERIOD_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}
MIN_TRIAL = datetime.timedelta(hours=49)  # Stripe takes a trial_end only 48 h ahead or more
TERMS_SECONDS = 600  # How long the hosting price read from Stripe is reused


class PaymentError(Exception):
    """Something to tell the user, in Portuguese, with the HTTP status to answer."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def enabled() -> bool:
    return bool(os.getenv("STRIPE_SECRET_KEY"))


def _client() -> stripe.StripeClient:
    return stripe.StripeClient(os.environ["STRIPE_SECRET_KEY"])


def _client_for_key(api_key: str) -> stripe.StripeClient:
    return stripe.StripeClient(api_key)


def mask_secret(value: str) -> str:
    """Keeps the Stripe prefix up to the second underscore (e.g. sk_live_, whsec_) and the last 4 chars."""
    parts = value.split("_", 2)
    prefix = f"{parts[0]}_{parts[1]}_" if len(parts) == 3 else (f"{parts[0]}_" if len(parts) == 2 else "")
    return f"{prefix}••••{value[-4:]}"


def _decrypt(enc: Optional[str]) -> Optional[str]:
    if not enc:
        return None
    f = hosting.cipher()
    if f is None:
        raise PaymentError("Criptografia não configurada no servidor", 503)
    try:
        return f.decrypt(enc.encode()).decode()
    except InvalidToken:
        raise PaymentError("Credenciais da Stripe ilegíveis: salve novamente na Vitrine", 503)


def verify_api_key(secret_key: str):
    try:
        _client_for_key(secret_key).v1.prices.list({"limit": 1})
    except (stripe.AuthenticationError, stripe.PermissionError):
        raise PaymentError(
            "A chave da Stripe foi recusada. Confira se copiou corretamente e se ela tem permissão em preços, checkout e assinaturas",
            422,
        )
    except stripe.StripeError as e:
        raise _unavailable("verify key", e)


def manager_configured(user: Optional[models.User]) -> bool:
    return bool(user and user.stripe_secret_key_enc and user.stripe_webhook_secret_enc)


def _client_for_listing(listing: models.Listing) -> Tuple[stripe.StripeClient, Optional[int]]:
    owner = listing.portfolio.owner if listing.portfolio else None
    if owner is not None and owner.stripe_secret_key_enc:
        return _client_for_key(_decrypt(owner.stripe_secret_key_enc)), owner.id
    raise PaymentError("Configure sua chave da Stripe na Vitrine antes de adicionar planos", 409)


def _client_for_sub(sub: models.Subscription, db: Optional[Session] = None) -> stripe.StripeClient:
    if sub.stripe_owner_user_id is None:
        return _client()
    owner = sub.listing.portfolio.owner if sub.listing and sub.listing.portfolio else None
    if owner is None or owner.id != sub.stripe_owner_user_id:
        owner = db.get(models.User, sub.stripe_owner_user_id) if db is not None else None
    if owner is None or not owner.stripe_secret_key_enc:
        raise PaymentError("A conta Stripe do trader não está mais configurada", 409)
    return _client_for_key(_decrypt(owner.stripe_secret_key_enc))


def subscription_enabled(sub: models.Subscription, db: Session) -> bool:
    if sub.stripe_owner_user_id is None:
        return enabled()
    owner = db.get(models.User, sub.stripe_owner_user_id)
    return bool(owner and owner.stripe_secret_key_enc and hosting.cipher() is not None)


def _utc(ts: Optional[int]) -> Optional[datetime.datetime]:
    return None if ts is None else datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).replace(tzinfo=None)


def _unavailable(what: str, e: Exception) -> PaymentError:
    logger.warning(f"Stripe {what}: {e}")
    return PaymentError("A Stripe não respondeu. Tente de novo em instantes")


# --- Plans ---

def price_terms(price_id: str, client: Optional[stripe.StripeClient] = None) -> dict:
    """What the plan shows comes from the Stripe price, so the page and the charge never disagree."""
    try:
        price = (client or _client()).v1.prices.retrieve(price_id).to_dict()
    except stripe.InvalidRequestError:
        raise PaymentError(f"O preço {price_id} não existe na Stripe", 422)
    except stripe.StripeError as e:
        raise _unavailable(f"price {price_id}", e)
    recurring = price.get("recurring") or {}
    currency = (price.get("currency") or "").upper()
    if not price.get("active"):
        raise PaymentError(f"O preço {price_id} está arquivado na Stripe", 422)
    if recurring.get("interval") not in PERIOD_DAYS or price.get("unit_amount") is None:
        raise PaymentError(f"O preço {price_id} precisa ser recorrente e com valor fixo", 422)
    if currency not in ("BRL", "USD"):
        raise PaymentError(f"O preço {price_id} precisa ser em BRL ou USD", 422)
    return {"price": price["unit_amount"] / 100, "currency": currency, "nickname": (price.get("nickname") or "").strip(),
            "days": PERIOD_DAYS[recurring["interval"]] * (recurring.get("interval_count") or 1)}


def lots_label(lots: float) -> str:
    n = f"{lots:g}".replace(".", ",")
    return f"Até {n} contrato{'' if lots == 1 else 's'}"


def save_plans(db: Session, listing: models.Listing, plans: List["marketplace.PlanIn"]):
    """Brings the listing's plans in line with the form. A plan left out is archived, not deleted: subscriptions on it
    keep renewing. A price belongs to one listing only. The listing's price becomes the cheapest plan's."""
    ids = [p.stripe_price_id for p in plans]
    if len(set(ids)) != len(ids):
        raise PaymentError("O mesmo preço aparece em dois planos", 422)
    if len(plans) > 1 and any(p.per_contract for p in plans):
        raise PaymentError("O plano por unidade do portfólio precisa ser o único do anúncio", 422)
    client = _client_for_listing(listing)[0] if plans else None
    taken = ids and (db.query(models.ListingPlan.stripe_price_id)  # The listing is flushed: it has its id
                     .filter(models.ListingPlan.stripe_price_id.in_(ids), models.ListingPlan.listing_id != listing.id).first())
    if taken:
        raise PaymentError(f"O preço {taken[0]} já está em outro anúncio", 409)
    terms = [price_terms(p.stripe_price_id, client=client) for p in plans]
    if len({t["currency"] for t in terms}) > 1:
        raise PaymentError("Use preços na mesma moeda em todos os planos", 422)
    existing = {p.stripe_price_id: p for p in listing.plans}
    for position, (data, t) in enumerate(zip(plans, terms)):
        plan = existing.pop(data.stripe_price_id, None)
        if plan is None:
            plan = models.ListingPlan(stripe_price_id=data.stripe_price_id)
            listing.plans.append(plan)
        plan.name = t["nickname"][:80] or ("Por unidade do portfólio" if data.per_contract else lots_label(data.max_lots))
        plan.max_lots, plan.price, plan.currency, plan.days = data.max_lots, t["price"], t["currency"], t["days"]
        plan.per_contract = data.per_contract
        plan.position, plan.archived = position, False
    for plan in existing.values():
        plan.archived = True
    if terms:
        cheapest = min(zip(plans, terms), key=lambda pt: pt[1]["price"])
        listing.price, listing.currency, listing.default_days = cheapest[1]["price"], cheapest[1]["currency"], cheapest[1]["days"]
        listing.default_max_lots = cheapest[0].max_lots


# --- Checkout and portal ---

def _license_of(db: Session, sub: models.Subscription) -> Optional[models.License]:
    if sub.mt5_login is None:
        return None
    return (db.query(models.License).filter(models.License.portfolio_id == sub.listing.portfolio_id,
                                            models.License.client_mt5_login == sub.mt5_login).first())


def expire_checkout(sub: models.Subscription, db: Optional[Session] = None):
    """The request was answered or replaced: its open Checkout must not take a payment anymore."""
    if not sub.stripe_session_id:
        return
    if sub.stripe_owner_user_id is None and not enabled():
        return
    try:
        client = _client_for_sub(sub, db=db)
        session = client.v1.checkout.sessions.retrieve(sub.stripe_session_id)
        if session.status == "open":
            client.v1.checkout.sessions.expire(sub.stripe_session_id)
    except (PaymentError, stripe.StripeError) as e:
        logger.warning(f"Subscription {sub.id}: could not expire Checkout {sub.stripe_session_id}: {e}")


def checkout(db: Session, sub: models.Subscription, now: datetime.datetime) -> str:
    """A Checkout for a pending request: only the plan; hosting is paid apart. A renewal of a license with
    time left starts charging when it ends."""
    listing, user = sub.listing, sub.client
    client, owner_id = _client_for_listing(listing)
    expire_checkout(sub, db=db)
    sub.stripe_owner_user_id = owner_id
    data = {"subscription_id": str(sub.id), "listing_id": str(listing.id)}
    subscription_data: dict = {"metadata": data}
    lic = _license_of(db, sub)
    if sub.kind == "renewal" and lic is not None and lic.expires_at is not None and lic.expires_at > now + MIN_TRIAL:
        subscription_data["trial_end"] = int(lic.expires_at.replace(tzinfo=datetime.timezone.utc).timestamp())
    line_items = [{"price": sub.plan.stripe_price_id, "quantity": marketplace.quantity_for(sub.plan, sub.quantity)}]
    params = {
        "mode": "subscription", "line_items": line_items,
        "client_reference_id": str(sub.id), "metadata": data, "subscription_data": subscription_data,
        "locale": "pt-BR", "allow_promotion_codes": True,
        "success_url": f"{mailer.public_url()}/client/licenses?pagamento=ok",
        "cancel_url": f"{mailer.public_url()}/marketplace/{listing.slug}",
    }
    if owner_id is None:
        if user.stripe_customer_id:
            params["customer"] = user.stripe_customer_id
        else:
            params["customer_email"] = user.email
    else:
        prev = (db.query(models.Subscription.stripe_customer_id)
                .filter(models.Subscription.client_user_id == user.id,
                        models.Subscription.stripe_owner_user_id == owner_id,
                        models.Subscription.stripe_customer_id.isnot(None))
                .order_by(models.Subscription.id.desc()).first())
        if prev:
            params["customer"] = prev[0]
        else:
            params["customer_email"] = user.email
    try:
        session = client.v1.checkout.sessions.create(params)
    except stripe.StripeError as e:
        logger.error(f"Subscription {sub.id}: Checkout failed: {e}")
        raise PaymentError("Não foi possível abrir o pagamento. Tente de novo em instantes")
    sub.stripe_session_id = session.id
    return session.url


def portal(user: models.User) -> str:
    """Stripe's own page for the card and the invoices."""
    if not user.stripe_customer_id:
        raise PaymentError("Você ainda não tem assinaturas pagas pela Stripe", 409)
    try:
        session = _client().v1.billing_portal.sessions.create(
            {"customer": user.stripe_customer_id, "return_url": f"{mailer.public_url()}/client/licenses"})
    except stripe.StripeError as e:
        logger.error(f"User {user.id}: billing portal failed: {e}")
        raise PaymentError("Não foi possível abrir a página de pagamentos. Tente de novo em instantes")
    return session.url


def subscription_portal(db: Session, sub: models.Subscription) -> str:
    """Stripe's own page for the card and the invoices of a specific subscription's account."""
    customer = sub.stripe_customer_id or (sub.client.stripe_customer_id if sub.stripe_owner_user_id is None else None)
    if not customer:
        raise PaymentError("Você ainda não tem assinaturas pagas pela Stripe", 409)
    try:
        session = _client_for_sub(sub, db=db).v1.billing_portal.sessions.create(
            {"customer": customer, "return_url": f"{mailer.public_url()}/client/licenses"})
    except stripe.StripeError as e:
        logger.error(f"Subscription {sub.id}: billing portal failed: {e}")
        raise PaymentError("Não foi possível abrir a página de pagamentos. Tente de novo em instantes")
    return session.url


# --- Managing a paid subscription from the Mirror ---

def _subscription(stripe_id: str, client: Optional[stripe.StripeClient] = None) -> dict:
    return (client or _client()).v1.subscriptions.retrieve(stripe_id).to_dict()


def _update(sub: models.Subscription, params: dict, db: Optional[Session] = None) -> dict:
    try:
        return _client_for_sub(sub, db=db).v1.subscriptions.update(sub.stripe_subscription_id, params).to_dict()
    except stripe.CardError as e:
        raise PaymentError(f"O cartão recusou a cobrança: {e.user_message or 'atualize o cartão em Minhas assinaturas'}", 402)
    except stripe.StripeError as e:
        raise _unavailable(f"update of {sub.stripe_subscription_id}", e)


def change_plan(db: Session, sub: models.Subscription, plan: models.ListingPlan, quantity: int,
                now: datetime.datetime) -> models.Subscription:
    """The client's new plan or number of contracts. Fewer contracts of the same plan are charged from the next
    renewal: Stripe has the new quantity at once, without proration, and the license keeps the contracts already paid
    for until the period ends (sync). Anything else is charged (or credited) now, prorated, and the plan and the lot
    limit only change once the charge goes through."""
    quantity = marketplace.quantity_for(plan, quantity)
    client = _client_for_sub(sub, db=db)
    item = _plan_item(_subscription(sub.stripe_subscription_id, client=client))
    if item is None:
        raise PaymentError("Assinatura sem item na Stripe: fale com o suporte")
    current = sub.quantity or 1
    if plan.id == sub.plan_id and quantity <= current:
        # Fewer contracts from the renewal on, or the same number again: a reduction asked before is called off
        sub.pending_quantity = quantity if quantity < current else None
        db.flush()  # sync reads the row again from the database
        sync(db, _update(sub, {"items": [{"id": item["id"], "quantity": quantity}], "proration_behavior": "none"}, db=db),
             now, owner_user_id=sub.stripe_owner_user_id)
        return sub
    if sub.pending_quantity is not None:
        # Stripe has the reduction already: back to what was paid for, so the proration counts from there
        sub.pending_quantity = None
        db.flush()
        _update(sub, {"items": [{"id": item["id"], "quantity": current}], "proration_behavior": "none"}, db=db)
    updated = _update(sub, {"items": [{"id": item["id"], "price": plan.stripe_price_id, "quantity": quantity}],
                            "proration_behavior": "always_invoice", "payment_behavior": "pending_if_incomplete"}, db=db)
    sync(db, updated, now, owner_user_id=sub.stripe_owner_user_id)
    if updated.get("pending_update"):
        raise PaymentError("A cobrança da diferença não passou. Atualize o cartão em Minhas assinaturas e tente de novo", 402)
    return sub


def set_renewal(db: Session, sub: models.Subscription, renew: bool, now: datetime.datetime) -> models.Subscription:
    """Cancelling ends the subscription with the paid period: the license stays valid until then."""
    sync(db, _update(sub, {"cancel_at_period_end": not renew}, db=db), now, owner_user_id=sub.stripe_owner_user_id)
    return sub


# --- Webhook ---

def paid_until(s: dict) -> Optional[datetime.datetime]:
    if s.get("status") == "trialing" and s.get("trial_end"):
        return _utc(s["trial_end"])
    # Newer API versions keep the period on each item
    ends = [s.get("current_period_end")] + [i.get("current_period_end") for i in (s.get("items") or {}).get("data", [])]
    ends = [e for e in ends if e]
    return _utc(max(ends)) if ends else None


def _items(s: dict) -> list:
    return (s.get("items") or {}).get("data") or []


def _price_id(item: dict) -> Optional[str]:
    price = item.get("price") or {}
    return price.get("id") if isinstance(price, dict) else price


def hosting_item(s: dict) -> Optional[dict]:
    """Legacy: the hosting bought with the portfolio: the subscription's item at the hosting price."""
    price = hosting_price()
    return next((i for i in _items(s) if price is not None and _price_id(i) == price), None)


def _plan_item(s: dict) -> Optional[dict]:
    """The subscription's plan item (filtering out any legacy bundled hosting item)."""
    price = hosting_price()
    return next((i for i in _items(s) if price is None or _price_id(i) != price), None)


def _plan_of(db: Session, sub: models.Subscription, s: dict) -> Optional[models.ListingPlan]:
    item = _plan_item(s)
    price_id = _price_id(item) if item is not None else None
    if not price_id:
        return None
    return (db.query(models.ListingPlan).filter(models.ListingPlan.listing_id == sub.listing_id,
                                                models.ListingPlan.stripe_price_id == price_id).first())


def _quantity(sub: models.Subscription, s: dict, until: datetime.datetime,
              previous_end: Optional[datetime.datetime]) -> int:
    """The contracts the license gets: the plan item's quantity in Stripe, except a reduction the client asked
    (pending_quantity), which waits until Stripe has charged a new period."""
    item = _plan_item(s)
    quantity = max(1, int((item or {}).get("quantity") or 1))
    if sub.pending_quantity is not None:
        if quantity == sub.pending_quantity and previous_end is not None and until <= previous_end:
            return sub.quantity or 1
        sub.pending_quantity = None
    return quantity


def sync(db: Session, s: dict, now: datetime.datetime,
         owner_user_id: Optional[int] = None) -> Tuple[Optional[models.Subscription], bool]:
    """Brings the request and its license in line with a Stripe subscription. Idempotent: Stripe sends an event more
    than once and in any order. Returns the request and whether this call approved it."""
    if owner_user_id is None:
        terminal = _terminal_of(db, s)
        if terminal is not None:
            sync_hosting(db, terminal, s, now)
            return None, False
    ours = (s.get("metadata") or {}).get("subscription_id")
    # Stripe sends a purchase's events at once (checkout.session.completed, customer.subscription.created,
    # invoice.paid), each in a request of its own. The request's row stays locked until this transaction ends, so
    # they go one at a time: otherwise each one finds it pending and approves it, and a request without an MT5
    # account gets a new license every time
    query = db.query(models.Subscription).populate_existing().with_for_update()
    sub = query.filter(models.Subscription.id == int(ours)).first() if ours and str(ours).isdigit() else None
    if sub is None:
        sub = query.filter(models.Subscription.stripe_subscription_id == s["id"]).first()
    if sub is None:
        logger.warning(f"Stripe subscription {s['id']}: no request of ours")
        return None, False
    if owner_user_id is not None:
        listing_owner_id = sub.listing.portfolio.user_id if sub.listing and sub.listing.portfolio else None
        if listing_owner_id != owner_user_id or sub.stripe_owner_user_id not in (None, owner_user_id):
            logger.warning(f"Stripe subscription {s['id']}: webhook owner {owner_user_id} does not match subscription {sub.id}")
            return None, False
    elif sub.stripe_owner_user_id is not None:
        logger.warning(f"Stripe subscription {s['id']}: platform webhook ignored for manager-owned subscription {sub.id}")
        return None, False
    if sub.stripe_subscription_id not in (None, s["id"]):
        logger.error(f"Subscription {sub.id}: paid twice in Stripe ({sub.stripe_subscription_id} and {s['id']}): refund one")
        return sub, False
    if sub.stripe_owner_user_id is None and owner_user_id is not None:
        sub.stripe_owner_user_id = owner_user_id
    sub.stripe_subscription_id, sub.stripe_status = s["id"], s.get("status")
    sub.stripe_cancel_at_period_end = bool(s.get("cancel_at_period_end") or s.get("cancel_at"))
    customer = s.get("customer")
    if isinstance(customer, str):
        sub.stripe_customer_id = customer
        if owner_user_id is None and not sub.client.stripe_customer_id:
            sub.client.stripe_customer_id = customer
    if owner_user_id is None:
        _sync_bundled(db, sub, s, now)
    until = paid_until(s) if s.get("status") in PAID else None
    if until is None:
        return sub, False
    previous_end, sub.stripe_period_end = sub.stripe_period_end, until
    plan = _plan_of(db, sub, s)
    quantity = _quantity(sub, s, until, previous_end)
    if plan is not None and (plan.id != sub.plan_id or quantity != (sub.quantity or 1)):
        logger.info(f"Subscription {sub.id}: plan {sub.plan_id} x{sub.quantity} -> {plan.id} x{quantity}")
        sub.plan, sub.quantity = plan, quantity
        if sub.license is not None:
            marketplace.apply_to_license(sub, sub.license)
    target = until + GRACE
    if sub.status in ("pending", "cancelled"):  # Cancelled here after paying there: the money decides
        lic = marketplace.approve(db, sub, marketplace.Decision(), now)
        lic.expires_at = target  # The period Stripe charged, not the listing's days
        logger.info(f"Subscription {sub.id} paid in Stripe ({s['id']}): license {lic.id} until {target}")
        return sub, True
    if sub.status == "approved" and sub.license is not None:
        if sub.license.expires_at is None or sub.license.expires_at < target:
            sub.license.expires_at = target
            logger.info(f"Subscription {sub.id} renewed in Stripe: license {sub.license_id} until {target}")
        return sub, False
    logger.error(f"Subscription {sub.id} is {sub.status} but paid in Stripe ({s['id']}): refund it")
    return sub, False


def handle(db: Session, payload: bytes, signature: str, now: datetime.datetime,
           webhook_secret: Optional[str] = None, client: Optional[stripe.StripeClient] = None,
           owner_user_id: Optional[int] = None) -> Tuple[Optional[models.Subscription], bool]:
    """A webhook call. Raises stripe.SignatureVerificationError when it did not come from Stripe."""
    stripe.WebhookSignature.verify_header(payload.decode("utf-8"), signature,
                                          webhook_secret or os.environ["STRIPE_WEBHOOK_SECRET"],
                                          stripe.Webhook.DEFAULT_TOLERANCE)
    event = json.loads(payload)
    kind, obj = event.get("type"), event.get("data", {}).get("object", {})
    if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        if obj.get("mode") != "subscription" or not obj.get("subscription"):
            return None, False
        s = _subscription(obj["subscription"], client=client)
        s.setdefault("metadata", {}).setdefault("subscription_id", obj.get("client_reference_id"))
        return sync(db, s, now, owner_user_id=owner_user_id)
    if kind in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"):
        return sync(db, obj, now, owner_user_id=owner_user_id)
    if kind == "invoice.paid":
        stripe_id = (((obj.get("parent") or {}).get("subscription_details") or {}).get("subscription")
                     or obj.get("subscription"))
        return sync(db, _subscription(stripe_id, client=client), now, owner_user_id=owner_user_id) if stripe_id else (None, False)
    return None, False


# --- Hosting ---

def hosting_price() -> Optional[str]:
    """The platform's hosting price: without it (or without Stripe), hosting is not charged."""
    price = os.getenv("STRIPE_HOSTING_PRICE_ID", "").strip()
    return price if price and enabled() else None


_terms_cache: dict = {}


def hosting_terms() -> Optional[dict]:
    """The hosting price as the client sees it (price, currency, days), read from Stripe and reused for a while.
    None when hosting is not charged or Stripe does not answer."""
    price_id = hosting_price()
    if price_id is None:
        return None
    cached = _terms_cache.get(price_id)
    if cached is not None and time.monotonic() - cached[0] < TERMS_SECONDS:
        return cached[1]
    try:
        terms = price_terms(price_id)
    except PaymentError as e:
        logger.error(f"STRIPE_HOSTING_PRICE_ID: {e}")
        return None
    terms.pop("nickname", None)
    _terms_cache[price_id] = (time.monotonic(), terms)
    return terms


def _terminal_of(db: Session, s: dict) -> Optional[models.HostedTerminal]:
    """The terminal whose hosting is this whole subscription; one paid with the portfolio is synced with it."""
    ours = (s.get("metadata") or {}).get("hosted_terminal_id")
    if ours and str(ours).isdigit():
        return db.get(models.HostedTerminal, int(ours))
    return db.query(models.HostedTerminal).filter(models.HostedTerminal.stripe_subscription_id == s["id"],
                                                  models.HostedTerminal.stripe_item_id.is_(None)).first()


def _sync_bundled(db: Session, sub: models.Subscription, s: dict, now: datetime.datetime):
    """Legacy: the hosting paid with the portfolio follows its subscription while the item is there; an item removed
    leaves the terminal running until the paid period ends."""
    if sub.license_id is None:
        return
    t = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == sub.license_id).first()
    if t is None or t.exempt:
        return
    item = hosting_item(s)
    if item is not None:
        attach_bundled(db, t, s, item, now)
    elif t.stripe_item_id is not None and t.stripe_subscription_id == s["id"] and not t.stripe_cancel_at_period_end:
        t.stripe_cancel_at_period_end = True
        logger.info(f"Hosted terminal {t.id}: hosting left Stripe subscription {s['id']}, runs until {t.stripe_period_end}")


def attach_bundled(db: Session, t: models.HostedTerminal, s: dict, item: dict, now: datetime.datetime) -> bool:
    """Legacy: links the terminal to the hosting item of the portfolio's subscription. Whether it did: not when the
    terminal pays for its hosting on a live subscription of its own."""
    if not sync_hosting(db, t, s, now):
        return False
    if t.stripe_item_id != item["id"]:
        logger.info(f"Hosted terminal {t.id}: hosting paid with the portfolio ({s['id']}, item {item['id']})")
    t.stripe_item_id = item["id"]
    if t.stripe_session_id:  # A Checkout of its own opened before: never paid twice
        try:
            session = _client().v1.checkout.sessions.retrieve(t.stripe_session_id)
            if session.status == "open":
                _client().v1.checkout.sessions.expire(t.stripe_session_id)
        except stripe.StripeError as e:
            logger.warning(f"Hosted terminal {t.id}: could not expire Checkout {t.stripe_session_id}: {e}")
    return True


def bundled_hosting(db: Session, license_id: int) -> Optional[Tuple[dict, dict]]:
    """Legacy: the license's live portfolio subscription with a hosting item, read from Stripe: (subscription, item)."""
    if hosting_price() is None:
        return None
    subs = (db.query(models.Subscription)
            .filter(models.Subscription.license_id == license_id, models.Subscription.stripe_subscription_id.isnot(None),
                    models.Subscription.stripe_status.in_(RENEWING))
            .order_by(models.Subscription.id.desc()).all())
    for sub in subs:
        try:
            s = _subscription(sub.stripe_subscription_id)
        except stripe.StripeError as e:
            logger.warning(f"Subscription {sub.id}: could not read {sub.stripe_subscription_id}: {e}")
            continue
        item = hosting_item(s)
        if item is not None and s.get("status") in RENEWING:
            return s, item
    return None


def link_bundled(db: Session, t: models.HostedTerminal, now: datetime.datetime) -> bool:
    """Legacy: a terminal set up after its hosting was paid with the portfolio: links it. Whether it did."""
    if t.exempt or t.stripe_item_id is not None:
        return False
    found = bundled_hosting(db, t.license_id)
    return found is not None and attach_bundled(db, t, found[0], found[1], now)


def hosting_checkout(t: models.HostedTerminal, user: models.User, now: datetime.datetime) -> str:
    """A Checkout for the terminal's hosting; the previous one, if still open, is closed so it is never paid twice.
    When migrating from a cancelled legacy bundled item still within its paid period, sets trial_end so the separate
    subscription only starts charging once that period ends."""
    price_id = hosting_price()
    if price_id is None:
        raise PaymentError("A cobrança da hospedagem não está configurada no servidor", 409)
    if t.stripe_session_id:
        try:
            session = _client().v1.checkout.sessions.retrieve(t.stripe_session_id)
            if session.status == "open":
                _client().v1.checkout.sessions.expire(t.stripe_session_id)
        except stripe.StripeError as e:
            logger.warning(f"Hosted terminal {t.id}: could not expire Checkout {t.stripe_session_id}: {e}")
    data = {"hosted_terminal_id": str(t.id), "license_id": str(t.license_id)}
    subscription_data: dict = {"metadata": data}
    if t.stripe_item_id is not None and t.stripe_period_end is not None and t.stripe_period_end > now + MIN_TRIAL:
        subscription_data["trial_end"] = int(t.stripe_period_end.replace(tzinfo=datetime.timezone.utc).timestamp())
    page = f"{mailer.public_url()}/client/licenses/{t.license_id}"
    params = {
        "mode": "subscription", "line_items": [{"price": price_id, "quantity": 1}],
        "client_reference_id": f"hosting-{t.id}", "metadata": data, "subscription_data": subscription_data,
        "locale": "pt-BR", "allow_promotion_codes": True,
        "success_url": f"{page}?hospedagem=ok", "cancel_url": page,
    }
    if user.stripe_customer_id:
        params["customer"] = user.stripe_customer_id
    else:
        params["customer_email"] = user.email
    try:
        session = _client().v1.checkout.sessions.create(params)
    except stripe.StripeError as e:
        logger.error(f"Hosted terminal {t.id}: Checkout failed: {e}")
        raise PaymentError("Não foi possível abrir o pagamento. Tente de novo em instantes")
    t.stripe_session_id = session.id
    return session.url


def _remove_item(t: models.HostedTerminal):
    """Legacy: takes the hosting out of the portfolio's subscription: nothing more is charged for it, nor refunded."""
    try:
        _client().v1.subscription_items.delete(t.stripe_item_id, {"proration_behavior": "none"})
    except stripe.InvalidRequestError as e:
        logger.info(f"Hosted terminal {t.id}: item {t.stripe_item_id} already gone: {e}")
    except stripe.StripeError as e:
        raise _unavailable(f"removal of {t.stripe_item_id}", e)


def _set_bundled_renewal(db: Session, t: models.HostedTerminal, renew: bool, now: datetime.datetime):
    """Legacy: a bundled item can only be cancelled (the paid period still runs); resuming is no longer allowed
    because hosting must be subscribed separately."""
    if not renew:
        _remove_item(t)
        t.stripe_cancel_at_period_end = True
        logger.info(f"Hosted terminal {t.id}: hosting removed from {t.stripe_subscription_id}, runs until {t.stripe_period_end}")
        return
    raise PaymentError(
        "A hospedagem agora é uma assinatura separada da Trademetric. Assine a hospedagem à parte: o terminal continua até o fim do período já pago",
        409,
    )


def set_hosting_renewal(db: Session, t: models.HostedTerminal, renew: bool, now: datetime.datetime):
    """Cancelling ends the hosting with the paid period: the terminal runs until then."""
    if t.stripe_item_id is not None:
        return _set_bundled_renewal(db, t, renew, now)
    try:
        s = _client().v1.subscriptions.update(t.stripe_subscription_id, {"cancel_at_period_end": not renew}).to_dict()
    except stripe.StripeError as e:
        raise _unavailable(f"update of {t.stripe_subscription_id}", e)
    sync_hosting(db, t, s, now)


def end_hosting(t: models.HostedTerminal):
    """The hosting was removed: its subscription ends now, so nothing else is charged (legacy bundled items are removed)."""
    if t.stripe_subscription_id is None or t.stripe_status not in RENEWING:
        return
    if t.stripe_item_id is not None:  # Paid with the portfolio, which goes on
        _remove_item(t)
        logger.info(f"Hosted terminal {t.id}: hosting item removed from {t.stripe_subscription_id} with the hosting")
        return
    try:
        _client().v1.subscriptions.cancel(t.stripe_subscription_id)
    except stripe.StripeError as e:
        raise _unavailable(f"cancel of {t.stripe_subscription_id}", e)
    logger.info(f"Hosted terminal {t.id}: Stripe subscription {t.stripe_subscription_id} cancelled with the hosting")


def sync_hosting(db: Session, t: models.HostedTerminal, s: dict, now: datetime.datetime) -> bool:
    """Brings the terminal in line with its Stripe subscription (including legacy bundled items). Idempotent, like sync.
    A terminal that starts running again after stopping for lack of payment gets a new configuration version: the pod
    restarts it. Whether it did: not for an earlier subscription, nor for a second one while another is live."""
    if t.stripe_subscription_id not in (None, s["id"]):
        if s.get("status") not in RENEWING:
            return False  # An earlier subscription of this terminal, ended
        item_removed = t.stripe_item_id is not None and t.stripe_cancel_at_period_end
        if t.stripe_status in RENEWING and not item_removed:
            logger.error(f"Hosted terminal {t.id}: paid twice in Stripe ({t.stripe_subscription_id} and {s['id']}): refund one")
            return False
        t.stripe_item_id = None  # Another subscription: the caller tells when it is an item again
    was_paid = hosting.paid(t, now)
    t.stripe_subscription_id, t.stripe_status = s["id"], s.get("status")
    t.stripe_cancel_at_period_end = bool(s.get("cancel_at_period_end") or s.get("cancel_at"))
    customer, user = s.get("customer"), t.license.client
    if isinstance(customer, str) and user is not None and not user.stripe_customer_id:
        user.stripe_customer_id = customer
    until = paid_until(s) if s.get("status") in PAID else None
    if until is not None and (t.stripe_period_end is None or t.stripe_period_end < until):
        t.stripe_period_end = until
        logger.info(f"Hosted terminal {t.id} paid in Stripe ({s['id']}) until {until}")
    if hosting.paid(t, now) and not was_paid:
        t.config_version += 1
        t.updated_at = now
    return True
