"""
The Ambiente de Testes: a client's Conta Simulação follows a portfolio's real trades with fictional money for a month,
without subscribing.

- Nothing is copied. A simulation keeps its setup (capital, units, the guess of the worst fall) and its progress
  (visits, badges); the result is computed when read, from the positions the hub sent to the portfolio's clients
  (portfolio_trades), times the strategy factors, times the units. The Dash homologation is never part of it: it is
  history, not what the simulation would have got.
- A trade counts when it was sent after the simulation began: the Slave would not have entered one already open.
  Open positions show no result (it would need a live quote).
- One simulation per client and portfolio, ever, and one active at a time.
- Badges reward how the client behaves (looking at the risk, coming back after a loss), never the profit, and lead to
  nothing free: the platform gives no days away yet.
- The books of a portfolio (its trades since a few days ago) are read once a minute and shared by every simulation of
  it, so the number of clients does not multiply the queries.
"""
import datetime
import json
import math
import os
import threading
import time
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import marketplace
import models
import performance

SIM_DAYS = 30
MAX_ACTIVE = 5  # Simulations running at once for one client, each in a different portfolio
BRASILIA = datetime.timedelta(hours=-3)  # Brazil has no daylight saving time now
BOOK_SECONDS = 60
BOOK_DAYS = SIM_DAYS + 5  # What the shared book holds: a simulation started inside it reads from memory
TRADE_LIST = 100  # Closed trades listed on the panel
CURVE_POINTS = 200
STREAK_MISSION = 5
STEADY_PREGOES = 2  # Back within this many trading days after the first losing day
GUESS_TOLERANCE = 3.0  # Percentage points of the guess of the worst fall that count as on the mark
XRAY_TRADES = 3
REPLAY_DAYS = 30
MAX_CAPITAL = 1_000_000_000

DISCLAIMER = ("Simulação com dinheiro fictício e operações reais do portfólio. Antes de custos (corretagem, "
              "emolumentos e slippage). Resultados passados não garantem resultados futuros.")

BADGES = {
    "first_trade": ("Primeira operação", "Você viu o robô operar pela primeira vez."),
    "steady_hand": ("Mão firme", "Teve um dia negativo e você continuou. É isso que separa quem fica de quem desiste."),
    "bullseye": ("Na mosca", "Seu palpite de risco ficou a 3 pontos do real."),
    "xray": ("Raio-X", "Você abriu os detalhes de 3 operações."),
    "streak_5": ("5 pregões", "5 pregões seguidos acompanhando."),
    "streak_10": ("10 pregões", "10 pregões seguidos acompanhando."),
    "graduate": ("Formado", "Você completou os 30 dias do Ambiente de Testes."),
}
LEVELS = {"observer": "Observador", "apprentice": "Aprendiz", "ready": "Pronto para copiar"}


class SimulatorError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


class StartIn(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    capital: float = Field(gt=0, le=MAX_CAPITAL)
    quantity: int = Field(ge=1, le=marketplace.MAX_CONTRACTS)
    dd_guess_pct: Optional[float] = Field(default=None, ge=0, le=100)
    cpf: Optional[str] = Field(default=None, max_length=20)  # Asked only when the account has none
    phone: Optional[str] = Field(default=None, max_length=30)  # Same, for the WhatsApp
    whatsapp_opt_in: bool = False


class TradeSeen(BaseModel):
    trade_id: int


def _utc_naive(dt: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    if dt is not None and dt.tzinfo is not None:
        dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return dt


def local_day(at: datetime.datetime) -> datetime.date:
    """The day in Brasília, where the market and the client are."""
    return (at + BRASILIA).date()


def is_pregao(day: datetime.date) -> bool:
    """A trading day: Monday to Friday. Holidays are not known here, so they count as days too."""
    return day.weekday() < 5


def previous_pregao(day: datetime.date) -> datetime.date:
    day -= datetime.timedelta(days=1)
    while not is_pregao(day):
        day -= datetime.timedelta(days=1)
    return day


def pregoes_between(after: datetime.date, until: datetime.date) -> int:
    """The trading days in (after, until]."""
    days, day = 0, after
    while day < until:
        day += datetime.timedelta(days=1)
        days += is_pregao(day)
    return days


def risk_lesson_id() -> Optional[int]:
    """The official lesson on risk management, once there is one (SIM_RISK_LESSON_ID): until then there is no such
    mission."""
    raw = os.getenv("SIM_RISK_LESSON_ID", "").strip()
    return int(raw) if raw.isdigit() else None


# --- The portfolio's book: its trades, as one unit of the portfolio makes them ---

class Trade:
    __slots__ = ("id", "symbol", "side", "lots", "opened_at", "closed_at", "result")

    def __init__(self, id, symbol, side, lots, opened_at, closed_at, result):
        self.id, self.symbol, self.side, self.lots = id, symbol, side, lots
        self.opened_at, self.closed_at, self.result = opened_at, closed_at, result


_books: Dict[int, Tuple[float, datetime.datetime, List[Trade]]] = {}
_books_lock = threading.Lock()


def clear_cache():
    with _books_lock:
        _books.clear()


def _build_book(db: Session, p: models.Portfolio, start: datetime.datetime) -> List[Trade]:
    """The positions sent to the portfolio's clients since start: closed ones with their result, the others open. Each
    strategy at its factor in the portfolio, so it is one unit of the portfolio as its Master trades it."""
    rows = (db.query(models.PortfolioTrade, models.MasterPosition)
            .join(models.MasterPosition, (models.MasterPosition.manager_id == models.PortfolioTrade.manager_id)
                  & (models.MasterPosition.master_login == models.PortfolioTrade.master_login)
                  & (models.MasterPosition.pos_id == models.PortfolioTrade.pos_id))
            .filter(models.PortfolioTrade.portfolio_id == p.id, models.PortfolioTrade.sent_at >= start)
            .order_by(models.PortfolioTrade.sent_at).all())
    closing = {(t.master_login, t.pos_id) for t, pos in rows if pos.closed_at is not None}
    deals = performance._deals_of(db, p.user_id, closing)
    factors = performance.lot_factors(db, p.id)
    out = []
    for trade, pos in rows:
        factor = factors.get(trade.strategy_id, 1.0)
        closed = performance._closed(deals[(trade.master_login, trade.pos_id)]) \
            if (trade.master_login, trade.pos_id) in deals else None
        # Closed on the Master but its exit deal not here yet: still open for the simulation until it arrives
        out.append(Trade(
            trade.id, pos.symbol, "buy" if pos.type == 0 else "sell",
            (closed[3] if closed else pos.volume) * factor, trade.sent_at,
            closed[0] if closed else None, closed[1] * factor if closed else None))
    return out


def book(db: Session, p: models.Portfolio, start: datetime.datetime, now: datetime.datetime) -> List[Trade]:
    """The portfolio's trades sent since start. Within the last BOOK_DAYS it is the shared book, read once a minute."""
    floor = (now - datetime.timedelta(days=BOOK_DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)
    if start < floor:
        return _build_book(db, p, start)  # An old simulation read again: its own read, not worth keeping
    with _books_lock:
        hit = _books.get(p.id)
        if hit and hit[0] > time.monotonic() and hit[1] <= floor:
            trades = hit[2]
        else:
            trades = None
    if trades is None:
        trades = _build_book(db, p, floor)
        with _books_lock:
            if len(_books) > 500:
                _books.clear()
            _books[p.id] = (time.monotonic() + BOOK_SECONDS, floor, trades)
    return [t for t in trades if t.opened_at >= start]


# --- Starting ---

def usable_plan(listing: models.Listing) -> Optional[models.ListingPlan]:
    """The per-unit plan the simulation is sized by: the Ambiente de Testes exists for portfolios sold by the unit."""
    plans = sorted(marketplace.active_plans(listing), key=lambda p: (p.max_lots, p.price, p.id))
    return plans[0] if plans and plans[0].per_contract else None


def active_count(db: Session, user: models.User, now: datetime.datetime) -> int:
    return (db.query(models.Simulation)
            .filter(models.Simulation.user_id == user.id, models.Simulation.ends_at > now).count())


def start(db: Session, user: models.User, listing: models.Listing, data: StartIn, cpf: Optional[str],
          phone: Optional[str], now: datetime.datetime) -> models.Simulation:
    """Begins the client's simulation of a published portfolio. cpf and phone are the cleaned ones, needed only when
    the account lacks them; the caller commits."""
    if listing.status != "published" or listing.portfolio is None:
        raise SimulatorError("Portfólio não encontrado", 404)
    if usable_plan(listing) is None:
        raise SimulatorError("Este portfólio ainda não tem Ambiente de Testes", 422)
    if user.cpf is None:
        if cpf is None:
            raise SimulatorError("Informe seu CPF: ele garante um Ambiente de Testes por pessoa", 422)
        if db.query(models.User.id).filter(models.User.cpf == cpf, models.User.id != user.id).first():
            raise SimulatorError("Este CPF já está cadastrado em outra conta")
    if user.phone is None and phone is None:
        raise SimulatorError("Informe seu WhatsApp: é por ele que avisamos quando o robô operar", 422)
    already = (db.query(models.Simulation)
               .filter(models.Simulation.user_id == user.id, models.Simulation.listing_id == listing.id).first())
    if already is not None:
        raise SimulatorError("Você já usou o Ambiente de Testes deste portfólio")
    if active_count(db, user, now) >= MAX_ACTIVE:
        raise SimulatorError(f"Você já tem {MAX_ACTIVE} Ambientes de Testes em andamento: espere um terminar para começar outro")
    if cpf is not None and user.cpf is None:
        user.cpf = cpf
    if phone is not None:
        user.phone = phone
    if user.phone and data.whatsapp_opt_in and user.whatsapp_opt_in_at is None:
        user.whatsapp_opt_in_at = now

    sim_info = marketplace.public_simulation(db, listing, 365, now)
    real = round(sim_info["unit_max_drawdown"] * data.quantity / data.capital * 100, 2)
    sim = models.Simulation(
        user_id=user.id, listing_id=listing.id, portfolio_id=listing.portfolio_id, capital=data.capital,
        currency=sim_info["currency"], quantity=data.quantity, dd_guess_pct=data.dd_guess_pct,
        dd_real_pct=real if data.dd_guess_pct is not None else None,
        started_at=now, ends_at=now + datetime.timedelta(days=SIM_DAYS), streak=0, best_streak=0,
        created_at=now, updated_at=now)
    db.add(sim)
    db.flush()
    if data.dd_guess_pct is not None and abs(data.dd_guess_pct - real) <= GUESS_TOLERANCE:
        award(db, sim, "bullseye", now)
    return sim


def award(db: Session, sim: models.Simulation, code: str, now: datetime.datetime) -> bool:
    if any(b.code == code for b in sim.badges):
        return False
    badge = models.SimulationBadge(simulation_id=sim.id, code=code, earned_at=now)
    db.add(badge)
    sim.badges.append(badge)
    return True


# --- Reading ---

def _fee(db: Session, sim: models.Simulation) -> Optional[dict]:
    """What the portfolio would have cost over the simulated period, at the plan's price for these units."""
    listing = sim.listing
    plan = usable_plan(listing) if listing is not None else None
    if plan is None or not plan.days:
        return None
    amount = round(plan.price * sim.quantity * SIM_DAYS / plan.days, 2)
    return {"amount": amount, "currency": plan.currency, "same_currency": plan.currency == sim.currency}


def _daily(closed: List[Trade], quantity: int) -> Dict[datetime.date, float]:
    days: Dict[datetime.date, float] = {}
    for t in closed:
        day = local_day(t.closed_at)
        days[day] = days.get(day, 0.0) + t.result * quantity
    return days


def first_negative_day(daily: Dict[datetime.date, float], today: datetime.date) -> Optional[datetime.date]:
    """The first day before today that closed with a loss."""
    return min((d for d, v in daily.items() if v < 0 and d < today), default=None)


def thin(points: List[dict]) -> List[dict]:
    step = max(1, len(points) // CURVE_POINTS)
    out = points[::step]
    if points and out[-1] is not points[-1]:
        out.append(points[-1])
    return out


def touch(db: Session, sim: models.Simulation, now: datetime.datetime):
    """A visit while the simulation runs: the streak of trading days with one."""
    day = local_day(now)
    if sim.last_visit_day == day or not is_pregao(day):
        return  # Weekends neither add to the streak nor break it
    sim.streak = (sim.streak or 0) + 1 if sim.last_visit_day == previous_pregao(day) else 1
    sim.best_streak = max(sim.best_streak or 0, sim.streak)
    sim.last_visit_day = day
    sim.updated_at = now


def missions_of(db: Session, sim: models.Simulation, badges: set, finished: bool, had_loss_day: bool) -> List[dict]:
    out = [
        {"code": "thermometer", "title": "Responder o termômetro de risco", "done": sim.dd_guess_pct is not None,
         "na": False},
        {"code": "replay", "title": "Assistir ao replay até o fim", "done": sim.replay_done_at is not None, "na": False},
    ]
    lesson = risk_lesson_id()
    if lesson is not None and db.get(models.EduLesson, lesson) is not None:
        done = (db.query(models.EduProgress.id)
                .filter(models.EduProgress.user_id == sim.user_id, models.EduProgress.lesson_id == lesson).first())
        out.append({"code": "lesson", "title": "Fazer a aula de gestão de risco", "done": done is not None, "na": False,
                    "lesson_id": lesson})
    out.append({"code": "streak", "title": f"Acompanhar {STREAK_MISSION} pregões seguidos",
                "done": (sim.best_streak or 0) >= STREAK_MISSION, "na": False})
    # Nothing to get through when the portfolio never lost a day in the month: the mission is not asked then
    out.append({"code": "steady", "title": "Passar pelo primeiro dia negativo", "done": "steady_hand" in badges,
                "na": finished and not had_loss_day and "steady_hand" not in badges})
    return out


def level_of(missions: List[dict]) -> str:
    asked = [m for m in missions if not m["na"]]
    done = sum(m["done"] for m in asked)
    if asked and done == len(asked):
        return "ready"
    return "apprentice" if done >= 2 else "observer"


def _trade_out(t: Trade, quantity: int, now: datetime.datetime) -> dict:
    end = t.closed_at or now
    return {"id": t.id, "asset": performance.asset_of(t.symbol), "side": t.side, "lots": round(t.lots * quantity, 4),
            "opened_at": t.opened_at, "closed_at": t.closed_at, "seconds": max(0, int((end - t.opened_at).total_seconds())),
            "result": round(t.result * quantity, 2) if t.result is not None else None}


def view(db: Session, sim: models.Simulation, now: datetime.datetime, visit: bool = False) -> dict:
    """The simulation as the client sees it. With visit the read counts as a visit: the streak and the badges that come
    from looking move; the caller commits."""
    finished = now >= sim.ends_at
    as_of = min(now, sim.ends_at)
    q = sim.quantity
    items = [t for t in book(db, sim.listing.portfolio, sim.started_at, now) if t.opened_at < sim.ends_at]
    closed = [t for t in items if t.closed_at is not None and t.closed_at <= as_of]
    closed_ids = {t.id for t in closed}
    opened = [t for t in items if t.id not in closed_ids]
    s = performance.stats([(t.closed_at, t.result * q) for t in closed], sim.capital, sim.currency)
    daily = _daily(closed, q)
    today = local_day(as_of)
    negative = first_negative_day(daily, today)

    if visit and not finished:
        touch(db, sim, now)
        if items:
            award(db, sim, "first_trade", now)
        if negative is not None and local_day(now) > negative \
                and pregoes_between(negative, local_day(now)) <= STEADY_PREGOES:
            award(db, sim, "steady_hand", now)
        seen = json.loads(sim.details_seen or "[]")
        if len(seen) >= XRAY_TRADES:
            award(db, sim, "xray", now)
        if sim.best_streak >= 5:
            award(db, sim, "streak_5", now)
        if sim.best_streak >= 10:
            award(db, sim, "streak_10", now)
    badges = {b.code for b in sim.badges}
    missions = missions_of(db, sim, badges, finished, negative is not None or any(v < 0 for v in daily.values()))
    if finished and all(m["done"] or m["na"] for m in missions):
        award(db, sim, "graduate", now)
        badges = {b.code for b in sim.badges}
    if sim.converted_subscription_id is None:
        sub = (db.query(models.Subscription)
               .filter(models.Subscription.client_user_id == sim.user_id, models.Subscription.listing_id == sim.listing_id,
                       models.Subscription.status.in_(("pending", "approved")),
                       models.Subscription.created_at >= sim.started_at).first())
        if sub is not None:
            sim.converted_subscription_id = sub.id

    net = s["net"]
    curve = [{"t": sim.started_at, "v": round(sim.capital, 2)}] + [
        {"t": p["t"], "v": round(sim.capital + p["v"], 2)} for p in s["curve"]]
    fee = _fee(db, sim)
    after_fee = round(net - fee["amount"], 2) if fee and fee["same_currency"] else None
    return {
        "id": sim.id, "status": "finished" if finished else "active", "disclaimer": DISCLAIMER,
        "listing": {"id": sim.listing_id, "slug": sim.listing.slug, "title": sim.listing.title},
        "capital": sim.capital, "currency": sim.currency, "quantity": q,
        "started_at": sim.started_at, "ends_at": sim.ends_at, "days": SIM_DAYS,
        "day": min(SIM_DAYS, max(1, (local_day(as_of) - local_day(sim.started_at)).days + 1)),
        "days_left": 0 if finished else math.ceil((sim.ends_at - now).total_seconds() / 86400),
        "balance": round(sim.capital + net, 2), "net": net, "return_pct": s["return_pct"],
        "trades": s["trades"], "wins": s["wins"], "losses": s["losses"], "win_rate": s["win_rate"],
        "max_drawdown": s["max_drawdown"], "max_drawdown_pct": s["max_drawdown_pct"],
        "best": s["best"], "worst": s["worst"], "curve": thin(curve),
        "open": [_trade_out(t, q, now) for t in reversed(opened)],
        "closed": [_trade_out(t, q, now) for t in sorted(closed, key=lambda t: t.closed_at, reverse=True)[:TRADE_LIST]],
        "daily": [{"day": d.isoformat(), "net": round(v, 2)} for d, v in sorted(daily.items())],
        "thermometer": {"guess_pct": sim.dd_guess_pct, "real_pct": sim.dd_real_pct},
        "streak": sim.streak or 0, "best_streak": sim.best_streak or 0, "replay_done": sim.replay_done_at is not None,
        "missions": missions, "missions_done": sum(m["done"] for m in missions if not m["na"]),
        "missions_total": sum(1 for m in missions if not m["na"]),
        "level": level_of(missions), "level_name": LEVELS[level_of(missions)],
        "badges": [{"code": b.code, "name": BADGES[b.code][0], "text": BADGES[b.code][1], "earned_at": b.earned_at}
                   for b in sorted(sim.badges, key=lambda b: b.earned_at) if b.code in BADGES],
        "fee": fee, "net_after_fee": after_fee,
        "converted": sim.converted_subscription_id is not None,
        "checkout": {"capital": sim.capital, "quantity": q},
    }


def mine(db: Session, user: models.User, now: datetime.datetime) -> List[dict]:
    """The client's simulations in short, the active one first."""
    sims = (db.query(models.Simulation).filter(models.Simulation.user_id == user.id)
            .order_by(models.Simulation.id.desc()).all())
    sims.sort(key=lambda s: s.ends_at <= now)
    return [{"id": s.id, "status": "finished" if now >= s.ends_at else "active", "started_at": s.started_at,
             "ends_at": s.ends_at, "capital": s.capital, "currency": s.currency, "quantity": s.quantity,
             "listing": {"slug": s.listing.slug, "title": s.listing.title}} for s in sims]


def has_portfolio(db: Session, user: models.User, listing: models.Listing) -> bool:
    """Whether the client has this portfolio in a Conta Simulação, running or finished. The trades are shown only to
    who does."""
    return (db.query(models.Simulation.id)
            .filter(models.Simulation.user_id == user.id, models.Simulation.listing_id == listing.id).first()) is not None


def own(db: Session, user: models.User, sim_id: int) -> models.Simulation:
    sim = db.get(models.Simulation, sim_id)
    if sim is None or sim.user_id != user.id:
        raise SimulatorError("Ambiente de Testes não encontrado", 404)
    return sim


def mark_replay(db: Session, sim: models.Simulation, now: datetime.datetime):
    if sim.replay_done_at is None:
        sim.replay_done_at, sim.updated_at = now, now


def mark_trade_seen(db: Session, sim: models.Simulation, trade_id: int, now: datetime.datetime):
    """The client opened a trade's details: the Raio-X badge counts them (the trade has to be one of the simulation's)."""
    if now >= sim.ends_at:
        return
    items = book(db, sim.listing.portfolio, sim.started_at, now)
    if not any(t.id == trade_id and t.opened_at < sim.ends_at for t in items):
        raise SimulatorError("Operação não encontrada", 404)
    seen = json.loads(sim.details_seen or "[]")
    if trade_id not in seen:
        seen.append(trade_id)
        sim.details_seen, sim.updated_at = json.dumps(seen[-200:]), now
    if len(seen) >= XRAY_TRADES:
        award(db, sim, "xray", now)


# --- The replay: the last month of the official history, played before the simulation begins ---

def replay(db: Session, listing: models.Listing, now: datetime.datetime) -> dict:
    """The portfolio's trades of the last REPLAY_DAYS (older if it made none), by unit, for the replay on screen. It
    is history from the track record, not the simulation."""
    def compute():
        days = REPLAY_DAYS
        rows, _ = performance.portfolio_results(db, listing.portfolio, performance.since(days, now))
        if not rows:
            days = 90
            rows, _ = performance.portfolio_results(db, listing.portfolio, performance.since(days, now))
        rows.sort(key=lambda r: r[0])
        s = performance.stats(rows)
        return {"days": days, "currency": marketplace.public_simulation(db, listing, 365, now)["currency"],
                "trades": [{"t": at, "result": round(r, 2)} for at, r in rows],
                "net": s["net"], "max_drawdown": s["max_drawdown"]}
    return marketplace._cached(("replay", listing.id, REPLAY_DAYS), compute)


# --- For the funnel (funnel.py) ---

def funnel_state(db: Session, user_ids: List[int], now: datetime.datetime) -> Dict[int, dict]:
    """Where each client is in the Ambiente de Testes: its latest simulation, in short."""
    out: Dict[int, dict] = {}
    if not user_ids:
        return out
    sims = (db.query(models.Simulation).filter(models.Simulation.user_id.in_(user_ids))
            .order_by(models.Simulation.id).all())
    for sim in sims:  # The latest one wins
        finished = now >= sim.ends_at
        badges = {b.code for b in sim.badges}
        missions = missions_of(db, sim, badges, finished, True)
        asked = [m for m in missions if not m["na"]]
        out[sim.user_id] = {
            "status": "finished" if finished else "active", "listing": sim.listing.title,
            "day": min(SIM_DAYS, max(1, (local_day(min(now, sim.ends_at)) - local_day(sim.started_at)).days + 1)),
            "days": SIM_DAYS, "missions_done": sum(m["done"] for m in asked), "missions_total": len(asked),
            "level": level_of(missions), "steady_hand": "steady_hand" in badges,
            "converted": sim.converted_subscription_id is not None}
    return out


def daily(db: Session, now: datetime.datetime) -> List[dict]:
    """The active simulations of clients who agreed to WhatsApp, with what closed today (Brasília): the day's closing
    message. Only those with at least one trade closed today."""
    today = local_day(now)
    out = []
    sims = (db.query(models.Simulation).join(models.User, models.User.id == models.Simulation.user_id)
            .filter(models.Simulation.ends_at > now, models.User.whatsapp_opt_in_at.isnot(None),
                    models.User.phone.isnot(None), models.User.closed_at.is_(None)).all())
    for sim in sims:
        v = view(db, sim, now)
        todays = [t for t in v["closed"] if local_day(t["closed_at"]) == today]
        if not todays:
            continue
        user = db.get(models.User, sim.user_id)
        out.append({"simulation_id": sim.id, "user_id": user.id, "first_name": (user.name or "").split()[0] if (user.name or "").split() else None,
                    "phone": user.phone, "portfolio": sim.listing.title, "trades": len(todays),
                    "net": round(sum(t["result"] for t in todays), 2), "balance": v["balance"],
                    "currency": sim.currency})
    return out


# --- For the admin (server.py /admin/simulations) ---

def _rate(part: int, whole: int) -> Optional[float]:
    return round(part / whole * 100, 1) if whole else None


def metrics(db: Session, now: datetime.datetime) -> dict:
    """The platform's view of the Ambiente de Testes: how many start, how far they go, and who buys afterwards. It reads
    the simulations' own columns, so it is cheap and does not rebuild any account. Money is never summed: the
    simulations are in different currencies."""
    sims = db.query(models.Simulation).order_by(models.Simulation.id).all()
    subs: Dict[tuple, List[datetime.datetime]] = {}
    if sims:
        for user_id, listing_id, created in (db.query(models.Subscription.client_user_id, models.Subscription.listing_id,
                                                      models.Subscription.created_at)
                                             .filter(models.Subscription.client_user_id.in_({s.user_id for s in sims}),
                                                     models.Subscription.status.in_(("pending", "approved"))).all()):
            subs.setdefault((user_id, listing_id), []).append(created)

    def converted(sim: models.Simulation) -> bool:
        return sim.converted_subscription_id is not None or any(c >= sim.started_at for c in subs.get((sim.user_id, sim.listing_id), []))

    finished = [s for s in sims if now >= s.ends_at]
    won = [s for s in sims if converted(s)]
    steps = [("started", "Começaram", sims),
             ("replay", "Viram o replay", [s for s in sims if s.replay_done_at is not None]),
             ("xray", "Abriram o detalhe de uma operação", [s for s in sims if json.loads(s.details_seen or "[]")]),
             ("returned", "Voltaram em outro pregão", [s for s in sims if s.best_streak >= 2]),
             ("finished", "Chegaram aos 30 dias", finished),
             ("converted", "Assinaram o portfólio", won)]
    funnel = [{"code": code, "label": label, "count": len(rows), "pct": _rate(len(rows), len(sims))} for code, label, rows in steps]

    badge_counts: Dict[str, int] = {}
    if sims:
        for code, in db.query(models.SimulationBadge.code).filter(
                models.SimulationBadge.simulation_id.in_([s.id for s in sims])).all():
            badge_counts[code] = badge_counts.get(code, 0) + 1
    badges = [{"code": code, "label": info[0], "count": badge_counts.get(code, 0)} for code, info in BADGES.items()]

    guessed = [s for s in sims if s.dd_guess_pct is not None and s.dd_real_pct is not None]
    users = {s.user_id for s in sims}
    opted = (db.query(models.User.id).filter(models.User.id.in_(users), models.User.whatsapp_opt_in_at.isnot(None)).count()
             if users else 0)

    by_listing: Dict[int, List[models.Simulation]] = {}
    for sim in sims:
        by_listing.setdefault(sim.listing_id, []).append(sim)
    portfolios = []
    for rows in by_listing.values():
        portfolios.append({
            "listing_id": rows[0].listing_id, "title": rows[0].listing.title, "started": len(rows),
            "active": sum(now < s.ends_at for s in rows), "finished": sum(now >= s.ends_at for s in rows),
            "converted": sum(converted(s) for s in rows),
            "conversion_pct": _rate(sum(converted(s) for s in rows), len(rows)),
            "avg_best_streak": round(sum(s.best_streak for s in rows) / len(rows), 1)})
    portfolios.sort(key=lambda p: (-p["started"], p["title"]))

    recent = []
    for sim in sorted(sims, key=lambda s: s.id, reverse=True)[:30]:
        user = db.get(models.User, sim.user_id)
        recent.append({
            "id": sim.id, "started_at": sim.started_at, "ends_at": sim.ends_at,
            "status": "finished" if now >= sim.ends_at else "active",
            "day": min(SIM_DAYS, max(1, (local_day(min(now, sim.ends_at)) - local_day(sim.started_at)).days + 1)),
            "listing": sim.listing.title, "quantity": sim.quantity, "capital": sim.capital, "currency": sim.currency,
            "best_streak": sim.best_streak, "replay_done": sim.replay_done_at is not None, "converted": converted(sim),
            "client": {"id": user.id, "email": user.email, "name": user.name} if user else None})
    return {
        "totals": {"started": len(sims), "active": len(sims) - len(finished), "finished": len(finished),
                   "converted": len(won), "clients": len(users),
                   "started_7d": sum(s.started_at >= now - datetime.timedelta(days=7) for s in sims),
                   "started_30d": sum(s.started_at >= now - datetime.timedelta(days=30) for s in sims),
                   "conversion_pct": _rate(len(won), len(sims)),
                   "finished_conversion_pct": _rate(sum(converted(s) for s in finished), len(finished))},
        "funnel": funnel, "badges": badges, "days": SIM_DAYS,
        "thermometer": {"answered": len(guessed),
                        "avg_guess_pct": round(sum(s.dd_guess_pct for s in guessed) / len(guessed), 1) if guessed else None,
                        "avg_real_pct": round(sum(s.dd_real_pct for s in guessed) / len(guessed), 1) if guessed else None,
                        "avg_error_pp": round(sum(abs(s.dd_guess_pct - s.dd_real_pct) for s in guessed) / len(guessed), 1) if guessed else None},
        "whatsapp": {"clients": len(users), "opted_in": opted},
        "portfolios": portfolios, "recent": recent}
