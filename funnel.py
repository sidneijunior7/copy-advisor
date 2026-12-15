"""
The sales funnel, run by n8n. The Mirror is the source of truth and the sender of the emails; n8n holds the rules
and the texts. Every half hour n8n reads where each recent client is (snapshot) and decides what goes out: an
email through the Mirror (send_email), which adds the link that stops them, or a WhatsApp template through Meta,
only to who gave the number and agreed to it at sign-up.

The checkout's own reminders to visitors who stopped halfway stay in leads.py: the funnel does not repeat them.

n8n reaches /integrations/funnel/* with FUNNEL_API_KEY in the X-Funnel-Key header; without that variable the
routes do not exist (404).
"""
import datetime
import json
import hashlib
import hmac
import os
import re
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

import auth
import mailer
import models
import simulator

MAX_DAYS = 90  # The widest look back n8n may ask for
PHONE_MAX = 16


def api_key() -> Optional[str]:
    return os.getenv("FUNNEL_API_KEY") or None


def key_ok(given: Optional[str]) -> bool:
    key = api_key()
    return bool(key) and bool(given) and hmac.compare_digest(given.encode(), key.encode())


# --- The phone ---

def clean_phone(raw: Optional[str]) -> Optional[str]:
    """Digits with the country code, as WhatsApp wants them; a Brazilian number may come without the 55. None for
    empty; ValueError for what cannot be a phone."""
    if raw is None or not raw.strip():
        return None
    international = raw.strip().startswith("+")
    digits = re.sub(r"\D", "", raw)
    if not international and len(digits) in (10, 11):  # DDD + number, as Brazilians write it
        digits = "55" + digits
    if digits.startswith("55") and len(digits) not in (12, 13):
        raise ValueError("Informe o WhatsApp com DDD, por exemplo (11) 91234-5678")
    if not 10 <= len(digits) <= 15:
        raise ValueError("Informe o WhatsApp com DDD, por exemplo (11) 91234-5678")
    return digits


# --- Where the client came from ---

ORIGIN_FIELDS = {"source": 100, "medium": 100, "campaign": 150, "content": 150, "term": 100, "fbclid": 255,
                 "ad_id": 40, "landing": 200, "referrer": 120, "seen_at": 40}


def clean_origin(raw) -> Optional[str]:
    """The campaign the sign-up page saw (lib/origin.ts), as JSON for users.signup_origin: only the known fields,
    one line each, cut to their size. None when there is nothing."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for name, size in ORIGIN_FIELDS.items():
        value = raw.get(name)
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            value = " ".join(str(value).split())[:size]
            if value:
                out[name] = value
    return json.dumps(out, ensure_ascii=False) if out else None


def origin_of(user) -> Optional[dict]:
    try:
        return json.loads(user.signup_origin) if user.signup_origin else None
    except ValueError:
        return None


def phone_variants(digits: str) -> List[str]:
    """A Brazilian mobile with and without the ninth digit: Meta's wa_id often comes without it."""
    out = [digits]
    if digits.startswith("55") and len(digits) == 13 and digits[4] == "9":
        out.append(digits[:4] + digits[5:])
    elif digits.startswith("55") and len(digits) == 12:
        out.append(digits[:4] + "9" + digits[4:])
    return out


def whatsapp_optout(db: Session, raw_phone: str, now: datetime.datetime) -> int:
    """Whoever answered SAIR: no more WhatsApp for that number. How many accounts had it; the caller commits."""
    try:
        digits = clean_phone(raw_phone)
    except ValueError:
        return 0
    if digits is None:
        return 0
    users = db.query(models.User).filter(models.User.phone.in_(phone_variants(digits)),
                                         models.User.whatsapp_opt_in_at.isnot(None)).all()
    for u in users:
        u.whatsapp_opt_in_at = None
    return len(users)


# --- The link that stops the funnel's emails ---

def _signature(user_id: int) -> str:
    return hmac.new(auth.SECRET_KEY.encode(), f"funnel-stop:{user_id}".encode(), hashlib.sha256).hexdigest()[:32]


def stop_token(user: models.User) -> str:
    return f"f{user.id}.{_signature(user.id)}"


def stop(db: Session, token: str, now: datetime.datetime) -> bool:
    """The link at the end of a funnel email; False when it is not one. The caller commits."""
    m = re.fullmatch(r"f(\d{1,10})\.([0-9a-f]{32})", token or "")
    if not m or not hmac.compare_digest(m.group(2), _signature(int(m.group(1)))):
        return False
    user = db.get(models.User, int(m.group(1)))
    if user is None:
        return False
    if user.funnel_stopped_at is None:
        user.funnel_stopped_at = now
    return True


def send_email(db: Session, user_id: int, subject: str, body: str) -> Tuple[bool, str]:
    """One funnel email to one client, with the stop link at the end. (sent, why not)."""
    user = db.get(models.User, user_id)
    if user is None or user.role != "CLIENT" or user.closed_at is not None or user.status != "active":
        return False, "no_user"
    if user.funnel_stopped_at is not None:
        return False, "stopped"
    if not mailer.enabled():
        return False, "email_off"
    footer = ("\n\n--\nVocê recebe este email porque criou uma conta no Trademetric Mirror.\n"
              f"Para não receber mais estes emails: {mailer.public_url()}/parar-emails?token={stop_token(user)}\n")
    mailer.send(user.email, subject, body.rstrip() + footer)
    return True, "queued"


def alert_team(db: Session, subject: str, body: str) -> int:
    """An alert from the automations (a WhatsApp lead asking for a person) to the Trademetric team: every active
    TDM_DEV account. How many were emailed."""
    if not mailer.enabled():
        return 0
    team = db.query(models.User).filter(models.User.role == "TDM_DEV", models.User.status == "active",
                                        models.User.closed_at.is_(None)).all()
    for user in team:
        mailer.send(user.email, subject, body.rstrip() + "\n")
    return len(team)


# --- Where each client is ---

def _utc(t: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    """Naive UTC, whatever the column gave: some production columns are timestamptz and come with a zone."""
    if t is not None and t.tzinfo is not None:
        t = t.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return t


def _iso(t: Optional[datetime.datetime]) -> Optional[str]:
    t = _utc(t)
    return t.replace(microsecond=0).isoformat() + "Z" if t else None


def snapshot(db: Session, now: datetime.datetime, days: int = 30) -> List[dict]:
    """The clients who signed up in the last `days`, and the older ones whose copy ended or is set to end in that
    time: what n8n needs to pick each one's next message. The phone only goes with the consent to use it."""
    days = max(1, min(int(days), MAX_DAYS))
    since = now - datetime.timedelta(days=days)
    clients = models.User.role == "CLIENT"
    open_account = models.User.closed_at.is_(None)

    recent = {r[0] for r in db.query(models.User.id).filter(clients, open_account, models.User.created_at >= since)}
    ended = {r[0] for r in db.query(models.License.client_user_id).filter(
        models.License.client_user_id.isnot(None),
        ((models.License.revoked_at >= since) | ((models.License.expires_at >= since) & (models.License.expires_at <= now))))}
    cancelling = {r[0] for r in db.query(models.Subscription.client_user_id).filter(
        models.Subscription.status == "approved", models.Subscription.stripe_cancel_at_period_end.is_(True))}
    ids = recent | ended | cancelling
    if not ids:
        return []
    users = db.query(models.User).filter(models.User.id.in_(ids), clients, open_account).all()
    return describe(db, users, now)


def describe(db: Session, users: List[models.User], now: datetime.datetime) -> List[dict]:
    """Where each of these clients is in the funnel."""
    if not users:
        return []
    ids = [u.id for u in users]

    official = [r[0] for r in db.query(models.EduLesson.id).join(models.EduModule, models.EduModule.id == models.EduLesson.module_id)
                .filter(models.EduModule.manager_id.is_(None), models.EduModule.published.is_(True),
                        models.EduLesson.published.is_(True))]
    done: Dict[int, int] = dict(db.query(models.EduProgress.user_id, func.count(models.EduProgress.id))
                                .filter(models.EduProgress.user_id.in_(ids), models.EduProgress.lesson_id.in_(official or [-1]))
                                .group_by(models.EduProgress.user_id).all())

    licenses: Dict[int, List[models.License]] = defaultdict(list)
    for lic in db.query(models.License).filter(models.License.client_user_id.in_(ids)):
        licenses[lic.client_user_id].append(lic)
    subs: Dict[int, List[models.Subscription]] = defaultdict(list)
    for s in db.query(models.Subscription).filter(models.Subscription.client_user_id.in_(ids)):
        subs[s.client_user_id].append(s)
    emails = {u.email: u.id for u in users}
    checkouts: Dict[int, models.CheckoutLead] = {}
    for lead in (db.query(models.CheckoutLead).filter(models.CheckoutLead.email.in_(list(emails)))
                 .order_by(models.CheckoutLead.updated_at)):
        checkouts[emails[lead.email]] = lead  # The latest one wins

    sims = simulator.funnel_state(db, ids, now)
    out = []
    for u in users:
        lics = licenses.get(u.id, [])
        active = [l for l in lics if l.is_active and (l.expires_at is None or _utc(l.expires_at) > now)]
        ended_at = [_utc(t) for l in lics if l not in active for t in (l.revoked_at or l.expires_at,) if t]
        stage = "subscriber" if active else ("churned" if lics else "lead")

        # The checkout: begun (the simulator's email, or a Stripe page opened) and not paid. The latest one names
        # the portfolio
        tries = [(_utc(s.created_at), s.listing) for s in subs.get(u.id, []) if s.status == "pending" and s.created_at]
        lead = checkouts.get(u.id)
        if lead is not None and lead.converted_at is None and lead.updated_at:
            tries.append((_utc(lead.updated_at), lead.listing))
        started_at, listing = max(tries, key=lambda t: t[0]) if tries else (None, None)
        out.append({
            "id": u.id,
            "name": u.name,
            "first_name": (u.name or "").split()[0] if u.name and u.name.split() else None,
            "email": u.email,
            "email_verified": u.email_verified_at is not None,
            "emails_stopped": u.funnel_stopped_at is not None,
            "whatsapp_opt_in": u.whatsapp_opt_in_at is not None and bool(u.phone),
            "phone": u.phone if u.whatsapp_opt_in_at is not None else None,
            "created_at": _iso(u.created_at),
            "stage": stage,
            "lessons_done": done.get(u.id, 0),
            "lessons_total": len(official),
            "checkout_started_at": _iso(started_at) if stage == "lead" else None,
            "checkout_listing": {"title": listing.title, "slug": listing.slug} if listing is not None and stage == "lead" else None,
            "subscribed_at": _iso(min(_utc(l.created_at) for l in lics if l.created_at)) if any(l.created_at for l in lics) else None,
            "pending_connection": any(l.client_mt5_login is None for l in active),
            "cancel_scheduled": any(s.status == "approved" and s.stripe_cancel_at_period_end for s in subs.get(u.id, [])),
            "churned_at": _iso(max(ended_at)) if stage == "churned" and ended_at else None,
            "origin": origin_of(u),
            "simulation": sims.get(u.id),  # The Ambiente de Testes: None when the client never began one
        })
    return out


# --- For the WhatsApp attendant: who is writing, and what the Mirror says about itself ---

CONTACT_FIELDS = ("first_name", "stage", "email_verified", "lessons_done", "lessons_total", "checkout_listing",
                  "subscribed_at", "pending_connection", "cancel_scheduled", "churned_at", "created_at", "simulation")


def contact(db: Session, raw_phone: str, now: datetime.datetime) -> Optional[dict]:
    """The Mirror account of whoever wrote from this number (they wrote to us, so no consent is needed to look):
    only what helps the attendant help them, never the email nor the CPF. None when no account has that number."""
    try:
        digits = clean_phone(raw_phone)
    except ValueError:
        return None
    if digits is None:
        return None
    users = (db.query(models.User).filter(models.User.phone.in_(phone_variants(digits)), models.User.role == "CLIENT",
                                          models.User.closed_at.is_(None)).order_by(models.User.created_at.desc()).all())
    if not users:
        return None
    found = describe(db, users[:1], now)[0]
    return {k: found[k] for k in CONTACT_FIELDS}


def knowledge(db: Session) -> dict:
    """The Trademetric's own published FAQ and lessons, and the portfolios on sale (name and address only: the attendant points,
    it does not recommend), for the WhatsApp attendant to answer from."""
    faqs = (db.query(models.EduFaq).filter(models.EduFaq.manager_id.is_(None), models.EduFaq.published.is_(True))
            .order_by(models.EduFaq.position, models.EduFaq.id).all())
    listings = (db.query(models.Listing).filter(models.Listing.status == "published")
                .order_by(models.Listing.title).all())
    lessons = (db.query(models.EduLesson).join(models.EduModule, models.EduModule.id == models.EduLesson.module_id)
               .filter(models.EduModule.manager_id.is_(None), models.EduModule.published.is_(True),
                       models.EduLesson.published.is_(True))
               .order_by(models.EduModule.position, models.EduModule.id, models.EduLesson.position, models.EduLesson.id).all())
    base = mailer.public_url()
    return {"faq": [{"question": f.question, "answer": f.answer} for f in faqs],
            "lessons": [{"title": l.title, "summary": l.summary, "url": f"{base}/client/education/{l.id}"} for l in lessons],
            "portfolios": [{"title": l.title, "url": f"{base}/marketplace/{l.slug}"} for l in listings]}
