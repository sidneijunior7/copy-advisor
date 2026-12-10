"""
Marketplace: a manager publishes a portfolio as a listing; anyone sees the published listings and their real
performance (the Master's deals, performance.py); a client asks for one with its MT5 account, and the manager
approves it, which creates the license already linked to the client, or extends the one it has.

Payment happens in Stripe when the listing has plans (payments.py): paying approves the request by itself.
Otherwise the listing carries the manager's checkout link (Hotmart, Kiwify...) and the manager approves once paid.
A TDM_DEV can suspend a listing; its manager cannot publish it again.
"""
import datetime
import os
import re
import threading
import time
import unicodedata
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

import backtest
import followers
import hosting
import models
import performance

MARKETS = ("B3", "Forex", "Cripto", "Índices", "Commodities")
BROKERS = ("XP", "Clear", "Rico", "Genial", "other", "none")
BrokerChoice = Literal["XP", "Clear", "Rico", "Genial", "other", "none"]
PUBLIC_DAYS = 90  # The period the catalog shows
SIMULATION_DAYS = 180  # The default period for the checkout contract simulator
CACHE_SECONDS = 300  # Public performance is computed at most this often per listing and period
MAX_PENDING_PER_CLIENT = 10
POPULAR_MIN = 3  # Paid subscriptions a plan needs before the simulator calls it the most chosen
CURVE_POINTS = 40  # Sparkline of a catalog card

SLUG = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


MAX_PLANS = 6
MAX_CONTRACTS = 100  # The most units of the portfolio a client buys of a per-unit plan


class PlanIn(BaseModel):
    stripe_price_id: str = Field(max_length=64, pattern=r"^price_[A-Za-z0-9]+$")
    max_lots: float = Field(gt=0, le=1000)  # Per unit: the biggest lot of a strategy as the Master trades it
    # The price is per unit of the whole portfolio, as its Master trades it: the client chooses how many, and the
    # copy takes the Master's lots that many times
    per_contract: bool = False


class ListingIn(BaseModel):
    title: str = Field(min_length=3, max_length=80, pattern=hosting.ONE_LINE)
    slug: Optional[str] = Field(default=None, min_length=3, max_length=80, pattern=SLUG)
    summary: Optional[str] = Field(default=None, max_length=200, pattern=hosting.ONE_LINE)
    description: Optional[str] = Field(default=None, max_length=5000)
    markets: List[Literal["B3", "Forex", "Cripto", "Índices", "Commodities"]] = Field(default_factory=list, max_length=5)
    price: Optional[float] = Field(default=None, ge=0, le=1_000_000)
    currency: Literal["BRL", "USD"] = "BRL"
    checkout_url: Optional[str] = Field(default=None, max_length=500, pattern=r"^https://[^\s<>\"']+$")
    plans: List["PlanIn"] = Field(default_factory=list, max_length=MAX_PLANS)  # Paid in Stripe when there are any
    default_days: int = Field(default=30, ge=1, le=3650)
    default_max_lots: float = Field(default=1.0, gt=0, le=1000)
    min_capital: Optional[float] = Field(default=None, ge=0, le=1_000_000_000)
    hosting_allowed: bool = True
    show_backtest: bool = False  # The declared backtest from a linked Trademetric Dash portfolio


class BrokerIn(BaseModel):
    """Where the client's MT5 account is: asked when activating the copy, after paying."""
    broker: Optional[BrokerChoice] = None
    broker_other: Optional[str] = Field(default=None, max_length=60, pattern=hosting.ONE_LINE)  # With "other"
    advisor: Optional[str] = Field(default=None, max_length=120, pattern=hosting.ONE_LINE)
    advisor_unknown: Optional[bool] = None


class SubscriptionIn(BrokerIn):
    mt5_login: Optional[int] = Field(default=None, gt=0, le=10**12)  # None: connected on the license afterwards
    plan_id: Optional[int] = None  # Required when the listing has plans
    quantity: int = Field(default=1, ge=1, le=MAX_CONTRACTS)  # Units of a per-unit plan; ignored otherwise
    note: Optional[str] = Field(default=None, max_length=500)
    wants_hosting: bool = False
    risk_ack: bool = False  # Required: the client read that copying can lose money


class LeadIn(BaseModel):
    """The email the checkout asks right after the simulator, before any account."""
    email: str = Field(min_length=3, max_length=255)
    lots: Optional[float] = Field(default=None, gt=0, le=1000)
    wants_hosting: Optional[bool] = None
    step: Optional[str] = Field(default=None, max_length=32, pattern=r"^[a-z_]+$")


def apply_broker(user: models.User, data: BrokerIn):
    """Only what the request brings changes: the checkout and the activation each send their part."""
    if data.broker is not None:
        user.broker = data.broker
        user.broker_other = ((data.broker_other or "").strip() or None) if data.broker == "other" else None
    if data.advisor is not None or data.advisor_unknown is not None:
        user.advisor = (data.advisor or "").strip() or None
        user.advisor_unknown = bool(data.advisor_unknown)


def convert_leads(db: Session, email: str, listing_id: int, now: datetime.datetime):
    """Whoever subscribed or used a code gets no more reminders about that listing."""
    (db.query(models.CheckoutLead)
     .filter(models.CheckoutLead.email == email.strip().lower(), models.CheckoutLead.listing_id == listing_id,
             models.CheckoutLead.converted_at.is_(None))
     .update({models.CheckoutLead.converted_at: now}, synchronize_session=False))


class Decision(BaseModel):
    note: Optional[str] = Field(default=None, max_length=500)
    max_lots: Optional[float] = Field(default=None, gt=0, le=1000)  # Default: the listing's
    days: Optional[int] = Field(default=None, ge=1, le=3650)


# The profile links go only where their icon says
YOUTUBE_URL = r"^https://(www\.|m\.)?(youtube\.com|youtu\.be)/[^\s<>\"']+$"
INSTAGRAM_URL = r"^https://(www\.)?instagram\.com/[^\s<>\"']+$"


EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class SellerIn(BaseModel):
    """Who sells a trader's portfolios (models.User.seller_*)."""
    name: str = Field(min_length=3, max_length=120, pattern=hosting.ONE_LINE)
    document: str = Field(min_length=11, max_length=20)  # CPF or CNPJ, with or without the punctuation
    address: str = Field(min_length=10, max_length=200, pattern=hosting.ONE_LINE)
    email: str = Field(min_length=5, max_length=255, pattern=EMAIL)
    credential: Optional[str] = Field(default=None, max_length=60, pattern=hosting.ONE_LINE)


# APIMEC's public list of credentialed analysts (natural persons): name, certificate number and status, no search.
# The admin checks a trader there before it can publish (Ofício-Circular CVM/SIN 3/2025: the platform must make sure
# every trader copied is credentialed)
CREDENTIAL_LIST = "https://www.apimecbrasil.com.br/autorregulacao/analistas-de-valores-mobiliarios-pessoa-natural/"


class CredentialDecision(BaseModel):
    verified: bool
    note: Optional[str] = Field(default=None, max_length=255, pattern=hosting.ONE_LINE)  # Required to refuse


def credential_verified(user: Optional[models.User]) -> bool:
    return bool(user and user.analyst_credential and user.credential_status == "verified")


def credential_blocker(user: models.User) -> Optional[str]:
    """Why the trader cannot publish yet, in its own words, or None."""
    if not user.analyst_credential:
        return "Informe o seu credenciamento de analista nos dados do vendedor antes de publicar"
    if user.credential_status == "rejected":
        return "Seu credenciamento não foi confirmado: " + (user.credential_note or "fale com o suporte")
    if user.credential_status != "verified":
        return "Seu credenciamento de analista ainda está em conferência pela Trademetric"
    return None


def seller_complete(user: Optional[models.User]) -> bool:
    return bool(user and user.seller_name and user.seller_document and user.seller_address and user.seller_email)


def format_document(digits: str) -> str:
    if len(digits) == 14:
        return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
    return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"


def seller_own(user: models.User) -> Optional[dict]:
    """What the trader typed, for the form."""
    if not any((user.seller_name, user.seller_document, user.seller_address, user.seller_email, user.analyst_credential)):
        return None
    return {"name": user.seller_name, "document": user.seller_document, "address": user.seller_address,
            "email": user.seller_email, "credential": user.analyst_credential, "complete": seller_complete(user),
            "credential_status": user.credential_status, "credential_note": user.credential_note,
            "credential_checked_at": user.credential_checked_at}


def seller_public(user: Optional[models.User]) -> Optional[dict]:
    """The seller as the buyer sees it, only once complete. The credential says whether the platform checked it."""
    if not seller_complete(user):
        return None
    return {"name": user.seller_name, "document": format_document(user.seller_document),
            "document_kind": "CNPJ" if len(user.seller_document) == 14 else "CPF",
            "address": user.seller_address, "email": user.seller_email, "credential": user.analyst_credential,
            "credential_verified": credential_verified(user),
            "credential_checked_at": user.credential_checked_at if credential_verified(user) else None}


class Profile(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=hosting.ONE_LINE)
    bio: Optional[str] = Field(default=None, max_length=2000)
    youtube_url: Optional[str] = Field(default=None, max_length=255, pattern=YOUTUBE_URL)
    instagram_url: Optional[str] = Field(default=None, max_length=255, pattern=INSTAGRAM_URL)


def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:80].strip("-") or "portfolio"


def unique_slug(db: Session, wanted: str, listing_id: Optional[int]) -> str:
    slug, n = wanted, 1
    while True:
        other = db.query(models.Listing.id).filter(models.Listing.slug == slug).first()
        if other is None or other[0] == listing_id:
            return slug
        n += 1
        suffix = f"-{n}"
        slug = wanted[:80 - len(suffix)] + suffix


def apply(listing: models.Listing, data: ListingIn, slug: str, now: datetime.datetime):
    listing.title = data.title.strip()
    listing.slug = slug
    listing.summary = (data.summary or "").strip() or None
    listing.description = (data.description or "").replace("\x00", "").strip() or None
    listing.markets = ",".join(data.markets)
    listing.price = data.price
    listing.currency = data.currency
    listing.checkout_url = data.checkout_url
    listing.default_days = data.default_days
    listing.default_max_lots = data.default_max_lots
    listing.min_capital = data.min_capital
    listing.hosting_allowed = data.hosting_allowed
    listing.show_backtest = data.show_backtest
    listing.updated_at = now


def active_plans(listing: models.Listing) -> List[models.ListingPlan]:
    return [p for p in listing.plans if not p.archived]


def pay_online(listing: models.Listing) -> bool:
    """Paid in Stripe, approved by the payment (payments.enabled, without importing it: it imports this module)."""
    owner = listing.portfolio.owner if listing.portfolio else None
    manager_ready = bool(owner and owner.stripe_secret_key_enc and owner.stripe_webhook_secret_enc)
    return bool(active_plans(listing)) and (manager_ready or bool(os.getenv("STRIPE_SECRET_KEY")))


def quantity_for(plan: Optional[models.ListingPlan], quantity: Optional[int]) -> int:
    """The units a subscription buys: what the client chose of a per-unit plan, one of any other."""
    return max(1, min(int(quantity or 1), MAX_CONTRACTS)) if plan is not None and plan.per_contract else 1


def lots_of(sub: models.Subscription) -> Optional[float]:
    """The lot limit a subscription pays for: per strategy, a guard for the copy that scale_of sizes."""
    return None if sub.plan is None else round(sub.plan.max_lots * (sub.quantity or 1), 4)


def scale_of(sub: models.Subscription) -> float:
    """Times the Master's lots the license copies: the units of the portfolio paid for, 1 with any other plan."""
    return float(sub.quantity or 1) if sub.plan is not None and sub.plan.per_contract else 1.0


def apply_to_license(sub: models.Subscription, lic: models.License, max_lots: Optional[float] = None):
    """What the subscription pays for, on its license: the lot limit and the copy's scale."""
    lic.max_lots = max_lots or lots_of(sub) or lic.max_lots
    lic.copy_scale = scale_of(sub)


def unit_name(quantity: int) -> str:
    return f"{quantity}× o portfólio"


def plan_out(plan: Optional[models.ListingPlan], public: bool = False) -> Optional[dict]:
    if plan is None:
        return None
    out = {"id": plan.id, "name": plan.name, "max_lots": plan.max_lots, "price": plan.price,
           "currency": plan.currency, "days": plan.days, "archived": bool(plan.archived),
           "per_contract": bool(plan.per_contract)}
    return out if public else out | {"stripe_price_id": plan.stripe_price_id}


def listing_out(listing: models.Listing) -> dict:
    """Everything about a listing: what its manager edits, and the public view starts from."""
    return {
        "id": listing.id, "portfolio_id": listing.portfolio_id, "slug": listing.slug, "title": listing.title,
        "summary": listing.summary, "description": listing.description,
        "markets": [m for m in (listing.markets or "").split(",") if m],
        "price": listing.price, "currency": listing.currency or "BRL", "checkout_url": listing.checkout_url,
        "plans": [plan_out(p) for p in active_plans(listing)], "pay_online": pay_online(listing),
        "default_days": listing.default_days, "default_max_lots": listing.default_max_lots,
        "min_capital": listing.min_capital, "hosting_allowed": bool(listing.hosting_allowed),
        "show_backtest": bool(listing.show_backtest), "status": listing.status, "suspended_reason": listing.suspended_reason,
        "published_at": listing.published_at, "updated_at": listing.updated_at,
    }


def manager_profile(listing: models.Listing) -> dict:
    owner = listing.portfolio.owner if listing.portfolio else None
    return {"name": (owner.name if owner else None) or "Trader", "bio": owner.bio if owner else None,
            "youtube_url": owner.youtube_url if owner else None, "instagram_url": owner.instagram_url if owner else None}


# --- Public performance, cached: the catalog must not compute every listing on every visit ---

_cache: Dict[Tuple[str, int, int], Tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def _cached(key: Tuple[str, int, int], compute) -> dict:
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
    value = compute()
    with _cache_lock:
        if len(_cache) > 2000:
            _cache.clear()
        _cache[key] = (time.monotonic() + CACHE_SECONDS, value)
    return value


def public_performance(db: Session, listing: models.Listing, days: int, now: datetime.datetime) -> dict:
    def compute():
        # Which account it copies from is the manager's business, and the trades from before the Mirror are unverified
        out = performance.portfolio(db, listing.portfolio, days, now)
        return {k: v for k, v in out.items() if k not in ("master_login", "before_mirror")}
    return _cached(("performance", listing.id, days), compute)


def public_backtest(db: Session, listing: models.Listing, days: int, now: datetime.datetime) -> dict:
    """The declared backtest and the cone, when the manager chose to show them."""
    def compute():
        if not listing.show_backtest:
            return {"available": False}
        link = db.query(models.DashLink).filter(models.DashLink.portfolio_id == listing.portfolio_id).first()
        return backtest.view(db, listing.portfolio, link, days, now, seed=listing.id)
    return _cached(("backtest", listing.id, days), compute)


def public_followers(db: Session, listing: models.Listing, days: int, now: datetime.datetime) -> dict:
    return _cached(("followers", listing.id, days),
                   lambda: followers.public(followers.portfolio(db, listing.portfolio, days, now)))


def public_simulation(db: Session, listing: models.Listing, days: int, now: datetime.datetime) -> dict:
    """Per-contract track record and dynamic plan steps for the checkout contract simulator."""
    def compute():
        start = performance.since(days, now)
        rows, _, track, _, _ = performance._official(db, listing.portfolio, start)
        plans = sorted(active_plans(listing), key=lambda p: (p.max_lots, p.price, p.id))
        whole = bool(plans) and plans[0].per_contract  # The unit is the portfolio as its Master trades it
        base_lots = plans[0].max_lots if plans else (listing.default_max_lots or 1.0)
        if base_lots <= 0:
            base_lots = 1.0
        if whole:
            # One unit is what the Master's account made, each strategy at its own lots; the capital is the trader's
            # for one unit
            unit_results = [(at, result) for at, result, _, _, _ in rows]
            base_lots = 1.0
        else:
            unit_results = [(at, result / (vol if vol and vol > 0 else base_lots)) for at, result, _, _, vol in rows]
        currency = track["currency"] or listing.currency or "BRL"
        s = performance.stats(unit_results, None, currency)
        if listing.min_capital and listing.min_capital > 0:
            unit_capital = round(listing.min_capital / base_lots, 2)
        elif track["capital"] and track["capital"] > 0:
            unit_capital = round(track["capital"] / base_lots, 2)
        elif s["max_drawdown"] > 0:
            unit_capital = round(max(s["max_drawdown"] * 3.0, 1000.0), 2)
        else:
            unit_capital = 1000.0
        # The most chosen plan, only when enough clients paid for it: the badge must be true
        counts = dict(db.query(models.Subscription.plan_id, func.count(models.Subscription.id))
                      .filter(models.Subscription.listing_id == listing.id, models.Subscription.plan_id.isnot(None),
                              models.Subscription.stripe_subscription_id.isnot(None))
                      .group_by(models.Subscription.plan_id).all()) if plans else {}
        popular = max(counts, key=counts.get) if counts and max(counts.values()) >= POPULAR_MIN else None
        if whole:
            # One step per quantity: the checkout moves through them, and a reminder's link names the lot limit
            p = plans[0]
            steps = [{
                "plan_id": p.id,
                "name": unit_name(q),
                "lots": round(p.max_lots * q, 4),
                "quantity": q,
                "per_contract": True,
                "unit_price": p.price,
                "price": round(p.price * q, 2),
                "currency": p.currency,
                "days": p.days,
                "recommended_capital": round(unit_capital * q, 2),
                "simulated_profit": round(s["net"] * q, 2),
                "max_drawdown": round(s["max_drawdown"] * q, 2),
            } for q in range(1, MAX_CONTRACTS + 1)]
        elif plans:
            steps = [{
                "plan_id": p.id,
                "name": p.name,
                "lots": p.max_lots,
                "price": p.price,
                "currency": p.currency,
                "days": p.days,
                "recommended_capital": round(unit_capital * p.max_lots, 2),
                "simulated_profit": round(s["net"] * p.max_lots, 2),
                "max_drawdown": round(s["max_drawdown"] * p.max_lots, 2),
                "popular": p.id == popular,
            } for p in plans]
        else:
            tiers = sorted({base_lots, 1.0, 2.0, 3.0, 5.0, 10.0})
            steps = [{
                "plan_id": None,
                "name": lots_label_short(lots),
                "lots": lots,
                "price": listing.price,
                "currency": listing.currency or "BRL",
                "days": listing.default_days or 30,
                "recommended_capital": round(unit_capital * lots, 2),
                "simulated_profit": round(s["net"] * lots, 2),
                "max_drawdown": round(s["max_drawdown"] * lots, 2),
            } for lots in tiers]
        return {
            "currency": currency,
            "days": days,
            "trades": s["trades"],
            "win_rate": s["win_rate"],
            "base_lots": base_lots,
            "base_capital": round(unit_capital * base_lots, 2),
            "unit_capital": unit_capital,
            "unit_net": s["net"],
            "unit_max_drawdown": s["max_drawdown"],
            "months": s["months"],
            "steps": steps,
        }
    return _cached(("simulation", listing.id, days), compute)


def lots_label_short(lots: float) -> str:
    return f"{lots:g}".replace(".", ",") + (" contrato" if lots == 1 else " contratos")


def clear_cache():
    with _cache_lock:
        _cache.clear()


def public_assets(db: Session, listing: models.Listing, now: datetime.datetime) -> List[str]:
    """The assets of the catalog card. The catalog compares the result per lot within an asset: a lot of WIN and one
    of WDO are not the same size."""
    start = performance.since(PUBLIC_DAYS, now)
    return _cached(("assets", listing.id, PUBLIC_DAYS), lambda: {"list": performance.assets(db, listing.portfolio, start)})["list"]


def summary(stats: dict) -> dict:
    """What a catalog card shows."""
    curve = stats["curve"]
    step = max(1, len(curve) // CURVE_POINTS)
    points = curve[::step]
    if curve and points[-1] is not curve[-1]:
        points.append(curve[-1])
    return {k: stats[k] for k in ("currency", "trades", "win_rate", "net", "return_pct", "max_drawdown_pct",
                                  "profit_factor", "per_lot")} | {"curve": [p["v"] for p in points]}


def public_listing(db: Session, listing: models.Listing, now: datetime.datetime) -> dict:
    out = {k: v for k, v in listing_out(listing).items()
           if k not in ("portfolio_id", "status", "suspended_reason")}
    out["plans"] = [plan_out(p, public=True) for p in active_plans(listing)]
    out["manager"] = manager_profile(listing)
    out["strategies"] = [s.name for s in listing.portfolio.strategies] if listing.portfolio else []
    out["stats"] = summary(public_performance(db, listing, PUBLIC_DAYS, now))
    out["stats"]["assets"] = public_assets(db, listing, now)
    return out


# --- Subscriptions ---

def subscription_out(s: models.Subscription, for_manager: bool) -> dict:
    out = {
        "id": s.id, "listing": {"id": s.listing_id, "slug": s.listing.slug, "title": s.listing.title,
                                "checkout_url": s.listing.checkout_url, "pay_online": pay_online(s.listing),
                                "price": s.listing.price,
                                "currency": s.listing.currency or "BRL", "default_days": s.listing.default_days},
        "mt5_login": s.mt5_login, "kind": s.kind, "status": s.status, "note": s.note,
        "decision_note": s.decision_note, "license_id": s.license_id, "created_at": s.created_at,
        "decided_at": s.decided_at, "plan": plan_out(s.plan, public=True),
        "quantity": s.quantity or 1, "pending_quantity": s.pending_quantity, "lots": lots_of(s),
        "paid_online": s.stripe_subscription_id is not None, "stripe_status": s.stripe_status,
        "stripe_period_end": s.stripe_period_end, "stripe_cancel_at_period_end": bool(s.stripe_cancel_at_period_end),
        "wants_hosting": bool(s.wants_hosting),
    }
    if for_manager:
        out["client"] = {"name": s.client.name, "email": s.client.email}
    return out


def approve(db: Session, sub: models.Subscription, decision: Decision, now: datetime.datetime) -> models.License:
    """Creates the license for the client's account, or extends the one it has from its current expiry (or from
    now, if already expired). Either way it ends up active and linked to the client."""
    listing = sub.listing
    days = decision.days or listing.default_days or 30
    max_lots = decision.max_lots or lots_of(sub) or listing.default_max_lots or 1.0
    scale = scale_of(sub)
    # Without an account yet the license is always new: the client connects it afterwards (connect_account)
    # A request approved before keeps its license: approving it again never makes a second one
    lic = db.get(models.License, sub.license_id) if sub.license_id is not None else None
    if lic is None and sub.mt5_login is not None:
        lic = (db.query(models.License).filter(models.License.portfolio_id == listing.portfolio_id,
                                               models.License.client_mt5_login == sub.mt5_login).first())
    if lic is None:
        lic = models.License(portfolio_id=listing.portfolio_id, client_mt5_login=sub.mt5_login, max_lots=max_lots,
                             copy_scale=scale, is_active=True, expires_at=now + datetime.timedelta(days=days),
                             client_user_id=sub.client_user_id)
        db.add(lic)
        db.flush()
    else:
        start = lic.expires_at if lic.expires_at and lic.expires_at > now else now
        lic.expires_at = start + datetime.timedelta(days=days)
        lic.is_active, lic.revoked_at = True, None
        lic.max_lots, lic.copy_scale = max_lots, scale
        lic.client_user_id = sub.client_user_id
    sub.status, sub.license_id, sub.decided_at = "approved", lic.id, now
    sub.decision_note = (decision.note or "").strip() or None
    return lic
