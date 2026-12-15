
import asyncio
import datetime
import json
import logging
import re
import secrets
import time
import urllib.error
import urllib.request
from collections import deque
from contextlib import asynccontextmanager
from typing import Dict, Optional, Tuple
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect, Depends, HTTPException, Header, Query, status
from fastapi.staticfiles import StaticFiles
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError, TimeoutError as PoolTimeoutError
from sqlalchemy.orm import Session
import uvicorn
import os
import threading
import zmq
from pydantic import BaseModel, Field

# Internal Imports
import clients
import dash_bridge
import database
import deletion
import education
import followers
import hosting
import keys
import mailer
import market_pulse
import marketplace
import models
import auth
import backtest
import observability
import payments
import performance
import promos
import simulator
import leads
import funnel
import privacy

observability.setup("api")
logger = logging.getLogger(__name__)

# The signal hub (hub.py) runs as a separate service; the API only relays its events to the dashboard.
# Schema is managed by Alembic: the container migrates in the background at startup (MIGRATE_ON_START=1,
# see SchemaState); elsewhere run `python migrate.py` before starting.
HUB_EVENTS_URL = os.getenv("HUB_EVENTS_URL", "tcp://127.0.0.1:5558")
HUB_HEALTH_URL = os.getenv("HUB_HEALTH_URL", "http://127.0.0.1:8001/health")
HUB_BASE_URL = HUB_HEALTH_URL.rsplit("/health", 1)[0]  # Same internal port: /sessions and /refresh
MAX_MASTER_KEYS = 20  # Active keys per manager
# The compiled EAs the dashboard offers: tools/compile_eas.ps1 -Publish writes them with manifest.json
EA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")
EA_KINDS = ("master", "slave")

# Browser origins allowed to call the API from another host (e.g. the Vite dev server).
# Empty in production: the dashboard is served by this same app.
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]

WS_AUTH_TIMEOUT = 5  # Seconds a dashboard has to send its token after connecting
WS_CLOSE_UNAUTHORIZED = 4401  # The client should log out instead of reconnecting
WS_CLOSE_FORBIDDEN = 4403
WS_CLOSE_TRY_LATER = 1013  # Database unavailable or still migrating

# Failed logins allowed per client IP inside the window, then 429 until it slides
AUTH_MAX_FAILURES = int(os.getenv("AUTH_MAX_FAILURES", "10"))
AUTH_FAILURE_WINDOW_SECONDS = float(os.getenv("AUTH_FAILURE_WINDOW_SECONDS", "600"))


class FailureLimiter:
    """Per-key sliding window of failures. In memory: the API runs as a single replica."""

    def __init__(self, max_failures: int, window: float, clock=time.monotonic):
        self.max_failures = max_failures
        self.window = window
        self.clock = clock
        self.failures: Dict[str, deque] = {}
        self.lock = threading.Lock()

    def _recent(self, key: str, now: float) -> deque:
        q = self.failures.get(key)
        if q is None:
            return deque()
        while q and now - q[0] >= self.window:
            q.popleft()
        if not q:
            del self.failures[key]
        return q

    def blocked(self, key: str) -> bool:
        with self.lock:
            return len(self._recent(key, self.clock())) >= self.max_failures

    def fail(self, key: str):
        with self.lock:
            now = self.clock()
            self._recent(key, now)
            self.failures.setdefault(key, deque()).append(now)
            if len(self.failures) > 100_000:  # Bound memory under a distributed attack
                self.failures.clear()

    def reset(self):
        with self.lock:
            self.failures.clear()


failure_limiter = FailureLimiter(AUTH_MAX_FAILURES, AUTH_FAILURE_WINDOW_SECONDS)

# The database is unreachable or saturated (not a bug): 503 and a log line, instead of a 500 and a traceback
DATABASE_DOWN = (OperationalError, InterfaceError, PoolTimeoutError)


class OutageLog:
    """Logs a failure that repeats for as long as an outage lasts at most once per `every` seconds, with how
    many happened in between. A dashboard reconnecting every few seconds otherwise wrote ~170 MB of
    tracebacks a day while the database was down."""

    def __init__(self, every: float = 60.0, clock=time.monotonic):
        self.every = every
        self.clock = clock
        self.last: Optional[float] = None
        self.folded = 0
        self.lock = threading.Lock()

    def __call__(self, where: str, e: Exception) -> bool:
        with self.lock:
            now = self.clock()
            if self.last is not None and now - self.last < self.every:
                self.folded += 1
                return False
            folded, self.folded, self.last = self.folded, 0, now
        detail = (str(e).strip().splitlines() or [""])[0][:200]
        more = f" ({folded} more since the last report)" if folded else ""
        logger.error(f"Database unavailable in {where}: {type(e).__name__}: {detail}{more}")
        return True


database_outage = OutageLog()


class SchemaState:
    """Whether the database is at the code's migration head. The container migrates in a thread
    (MIGRATE_ON_START=1), so the API comes up and answers /health/live with the database away: running
    migrate.py before uvicorn made a database outage at boot restart the container in a loop. Data routes
    answer 503 until it is done. Without MIGRATE_ON_START (tests, `python server.py`) the schema was
    migrated beforehand."""

    def __init__(self):
        self.state = "ready"  # pending, ready or failed

    @property
    def ready(self) -> bool:
        return self.state == "ready"


schema = SchemaState()
MIGRATE_RETRY_MAX_SECONDS = 30.0


def migrate_in_background(sleep=time.sleep):
    import migrate  # Alembic only loads when this process migrates

    delay = 2.0
    while True:
        try:
            migrate.main(retries=1)
            schema.state = "ready"
            logger.info("Database schema is current: data routes enabled")
            return
        except DATABASE_DOWN as e:  # Unreachable, or lost mid-migration (Postgres rolled it back): try again
            database_outage("migration", e)
            sleep(delay)
            delay = min(delay * 2, MIGRATE_RETRY_MAX_SECONDS)
        except Exception as e:  # A broken migration doesn't fix itself: data routes stay at 503 until a new deploy
            schema.state = "failed"
            logger.exception(f"Migration failed: {e}")
            return


def client_ip(request: Request) -> str:
    # Behind EasyPanel's proxy uvicorn rewrites request.client from X-Forwarded-For (FORWARDED_ALLOW_IPS)
    return request.client.host if request.client else "unknown"


def check_not_limited(scope: str, request: Request):
    if failure_limiter.blocked(f"{scope}:{client_ip(request)}"):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many failed attempts, try again later")

# Accounts with no dashboard access (a TDM_DEV is never locked out by status)
def is_blocked(user: models.User) -> bool:
    return user.status != "active" and user.role != "TDM_DEV"


def open_positions_state(manager_id: Optional[int]) -> Dict[str, dict]:
    """Open Master positions, keyed like the hub's WEB events ("strategyId_login_posId").
    manager_id None = every manager (TDM_DEV)."""
    db = database.SessionLocal()
    try:
        query = (
            db.query(models.MasterPosition, models.Strategy.name)
            .join(models.Strategy, models.Strategy.id == models.MasterPosition.strategy_id)
            .filter(models.MasterPosition.closed_at.is_(None))
        )
        if manager_id is not None:
            query = query.filter(models.MasterPosition.manager_id == manager_id)
        rows = query.all()
        state = {}
        for p, strategy_name in rows:
            key = f"{p.strategy_id}_{p.master_login}_{p.pos_id}"
            state[key] = {
                "key": key,
                "strategy_id": p.strategy_id,
                "strategy_name": strategy_name,
                "ticket": p.pos_id,
                "master_login": p.master_login,
                "symbol": p.symbol,
                "type": p.type,
                "volume": p.volume,
                "price": p.price_open,
                "sl": p.sl,
                "tp": p.tp,
                "magic": p.magic,
                "timestamp": (p.updated_at or p.opened_at).replace(tzinfo=datetime.timezone.utc).timestamp(),
            }
        return state
    finally:
        db.close()


# --- Web dashboard relay ---
class TradeManager:
    def __init__(self):
        # Authenticated dashboards and the manager each one may see (None = all, for TDM_DEV)
        self.web_clients: Dict[WebSocket, Optional[int]] = {}

    async def connect_web(self, websocket: WebSocket, manager_id: Optional[int]):
        self.web_clients[websocket] = manager_id
        logger.info(f"New Web Client connected. Total: {len(self.web_clients)}")
        # Send current state
        trades = await asyncio.to_thread(open_positions_state, manager_id)
        await websocket.send_json({"type": "STATE", "trades": trades})

    def disconnect_web(self, websocket: WebSocket):
        self.web_clients.pop(websocket, None)
        logger.info(f"Web Client disconnected. Total: {len(self.web_clients)}")

    async def broadcast_to_web(self, message: dict):
        if not self.web_clients:
            return

        # Events without an owner (a hub older than this API) only go to TDM_DEV: fail closed
        data = message.get("data") or {}
        owner = data.get("manager_id")
        public = {**message, "data": {k: v for k, v in data.items() if k != "manager_id"}} if data else message

        disconnected = []
        for client, scope in list(self.web_clients.items()):  # Clients may connect while we await a send
            if scope is not None and scope != owner:
                continue
            try:
                await client.send_json(public)
            except Exception as e:
                logger.error(f"Error sending to web client: {e}")
                disconnected.append(client)

        for client in disconnected:
            self.web_clients.pop(client, None)

    def relay_hub_events(self, loop: asyncio.AbstractEventLoop, stop: threading.Event):
        """
        Forward the hub's WEB events to dashboard clients. Runs in a thread with a plain ZMQ socket,
        so it works on any event loop (zmq.asyncio fails on Windows' Proactor loop).
        ZMQ reconnects by itself if the hub restarts.
        """
        sub = zmq.Context.instance().socket(zmq.SUB)
        sub.setsockopt(zmq.LINGER, 0)
        # Swarm's ingress drops idle TCP after ~15 min; keepalive keeps the subscription alive overnight
        sub.setsockopt(zmq.TCP_KEEPALIVE, 1)
        sub.setsockopt(zmq.TCP_KEEPALIVE_IDLE, 60)
        sub.setsockopt(zmq.TCP_KEEPALIVE_INTVL, 15)
        sub.connect(HUB_EVENTS_URL)
        sub.subscribe("WEB ")
        logger.info(f"Relaying hub events from {HUB_EVENTS_URL}")
        try:
            while not stop.is_set():
                if not sub.poll(500):
                    continue
                msg = sub.recv_string()
                try:
                    event = json.loads(msg[4:])
                except ValueError as e:
                    logger.error(f"Invalid hub event: {e}")
                    continue
                asyncio.run_coroutine_threadsafe(self.broadcast_to_web(event), loop)
        finally:
            sub.close()

trade_manager = TradeManager()

# --- FastAPI App ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("MIGRATE_ON_START") == "1":
        schema.state = "pending"
        threading.Thread(target=migrate_in_background, name="migrate", daemon=True).start()
    stop = threading.Event()
    relay = threading.Thread(target=trade_manager.relay_hub_events, args=(asyncio.get_running_loop(), stop),
                             name="hub-relay", daemon=True)
    relay.start()
    if dash_bridge.INTERVAL > 0:
        threading.Thread(target=dash_bridge.run_forever, args=(stop,), name="dash-bridge", daemon=True).start()
    threading.Thread(target=watch_hosting_queue, args=(stop,), name="hosting-queue", daemon=True).start()
    threading.Thread(target=watch_promo_endings, args=(stop,), name="promo-endings", daemon=True).start()
    threading.Thread(target=watch_checkout_leads, args=(stop,), name="checkout-leads", daemon=True).start()
    threading.Thread(target=watch_privacy, args=(stop,), name="privacy", daemon=True).start()
    yield
    stop.set()
    relay.join(2)

app = FastAPI(lifespan=lifespan)


def watch_hosting_queue(stop: threading.Event):
    """Emails the platform's admins about paid hosted terminals no pod took (hosting.queue_alerts)."""
    while not stop.wait(hosting.WATCH_SECONDS):
        if not mailer.enabled() or payments.hosting_price() is None:
            continue
        db = database.SessionLocal()
        try:
            stuck = hosting.queue_alerts(db, datetime.datetime.utcnow())
            if stuck:
                admins = [u.email for u in db.query(models.User).filter(models.User.role == "TDM_DEV")]
                mailer.send_hosting_queue(admins, stuck)
                logger.warning(f"Hosting queue: terminals {[t.id for t in stuck]} paid and waiting for a pod")
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(f"Hosting queue watch failed: {type(e).__name__}: {str(e)[:200]}")
        finally:
            db.close()


def watch_promo_endings(stop: threading.Event):
    """Emails the clients whose free days from a launch code end soon (promos.reminders_due)."""
    while not stop.wait(promos.WATCH_SECONDS):
        if mailer.enabled():
            send_promo_reminders(datetime.datetime.utcnow())


def send_promo_reminders(now: datetime.datetime):
    db = database.SessionLocal()
    try:
        emails = []
        for r, left in promos.reminders_due(db, now):
            listing = r.promo.listing
            # Subscribing in Stripe with this much left charges only at the end (payments.MIN_TRIAL)
            at_end = marketplace.pay_online(listing) and left > payments.MIN_TRIAL
            emails.append((r.user.email, r.user.name, listing.title, r.license_id, r.license.expires_at, left, at_end))
        db.commit()  # Marked before sending: a failed commit sends nothing, and the next round tries again
    except Exception as e:
        db.rollback()
        logger.error(f"Promo reminders failed: {type(e).__name__}: {str(e)[:200]}")
        return
    finally:
        db.close()
    for email in emails:
        mailer.send_promo_ending(*email)
    if emails:
        logger.info(f"Promo reminders: {len(emails)} client(s) told their free days end soon")


def watch_checkout_leads(stop: threading.Event):
    """Emails the visitors who gave the email in the checkout and stopped before subscribing (leads.due)."""
    while not stop.wait(leads.WATCH_SECONDS):
        if mailer.enabled():
            send_lead_emails(datetime.datetime.utcnow())


def send_lead_emails(now: datetime.datetime):
    db = database.SessionLocal()
    try:
        emails = []
        for lead, which in leads.due(db, now):
            sim = marketplace.public_simulation(db, lead.listing, marketplace.SIMULATION_DAYS, now)
            step = next((s for s in sim["steps"] if lead.lots is not None and abs(s["lots"] - lead.lots) < 1e-9), None)
            emails.append((lead, which, step, sim["days"], sim["currency"]))
        db.commit()  # Counted before sending: a failed commit sends nothing, and the next round tries again
        for email in emails:
            mailer.send_checkout_lead(*email)
    except Exception as e:
        db.rollback()
        logger.error(f"Checkout lead emails failed: {type(e).__name__}: {str(e)[:200]}")
        return
    finally:
        db.close()
    if emails:
        logger.info(f"Checkout leads: {len(emails)} email(s) to visitors who stopped halfway")


def watch_privacy(stop: threading.Event):
    """Deletes what is past the time the Privacy Policy gives it (privacy.purge)."""
    while not stop.wait(privacy.WATCH_SECONDS):
        purge_expired_data(datetime.datetime.utcnow())


def purge_expired_data(now: datetime.datetime) -> Optional[dict]:
    db = database.SessionLocal()
    try:
        counts = privacy.purge(db, now)
        db.commit()
    except Exception as e:
        db.rollback()
        logger.error(f"Privacy purge failed: {type(e).__name__}: {str(e)[:200]}")
        return None
    finally:
        db.close()
    if any(counts.values()):
        logger.info(f"Privacy purge: {counts}")
    return counts


async def database_unavailable(request: Request, exc: Exception):
    database_outage(request.url.path, exc)
    return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        content={"detail": "Database unavailable, try again shortly"})

for _error in DATABASE_DOWN:
    app.add_exception_handler(_error, database_unavailable)
if CORS_ORIGINS:
    from fastapi.middleware.cors import CORSMiddleware
    # The token travels in the Authorization header, not in cookies: no credentials needed
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# --- Dependencies ---
# Routes that touch the database are plain `def`: FastAPI runs them in its thread pool. The SQLAlchemy calls
# block, and inside `async def` a slow or unreachable database stalled every request, /health/live included,
# until Docker restarted the API.
def get_session():
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_db(db: Session = Depends(get_session)):
    """The session of a data route: 503 until the schema is current (see SchemaState)."""
    if not schema.ready:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Starting up, try again shortly")
    return db

def user_from_token(token: str, db: Session) -> Optional[models.User]:
    """The account behind a valid, unexpired token, or None."""
    payload = auth.decode_token(token)
    email = payload.get("sub") if payload else None
    if not email:
        return None
    user = db.query(models.User).filter(models.User.email == email).first()
    # A password change ends every session that began before it
    if user is not None and user.password_changed_at is not None and \
            payload.get("auth_time", 0) < int(user.password_changed_at.replace(tzinfo=datetime.timezone.utc).timestamp()):
        return None
    return user

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    user = user_from_token(token, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # A manager frozen after logging in loses access at once, not when the token expires
    if is_blocked(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Account is {user.status}")
    return user

# --- Pydantic Schemas ---
class UserCreate(BaseModel):
    email: str
    password: str
    role: str = "CLIENT" # MANAGER or CLIENT

class Token(BaseModel):
    access_token: str
    token_type: str

class StrategyCreate(BaseModel):
    name: str
    magic_number: int

class PortfolioCreate(BaseModel):
    name: str

# The hub only publishes portfolio topics (P_<id>): to sell one strategy, put it in its own portfolio
class LicenseCreate(BaseModel):
    client_mt5_login: int
    max_lots: float = Field(gt=0)
    portfolio_id: int
    expires_at: Optional[datetime.datetime] = None

# The Slave gets changes within seconds: the API asks the hub to refresh
class LicenseUpdate(BaseModel):
    max_lots: Optional[float] = Field(default=None, gt=0)
    is_active: Optional[bool] = None
    expires_at: Optional[datetime.datetime] = None  # Sent as null: no expiry. Left out: unchanged

class MasterKeyCreate(BaseModel):
    label: str = Field(min_length=1, max_length=64)


def utc_naive(dt: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    """The database keeps naive UTC."""
    if dt is not None and dt.tzinfo is not None:
        dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return dt


def license_out(lic: models.License, key: Optional[str] = None) -> dict:
    """Never the key hash. The plain key only right after it is created, never again."""
    out = {
        "id": lic.id, "portfolio_id": lic.portfolio_id, "strategy_id": lic.strategy_id,
        "client_mt5_login": lic.client_mt5_login, "max_lots": lic.max_lots, "is_active": lic.is_active,
        "created_at": lic.created_at, "expires_at": lic.expires_at, "revoked_at": lic.revoked_at,
        "key_prefix": lic.key_prefix, "has_key": lic.key_hash is not None,
        "client": {"email": lic.client.email, "name": lic.client.name} if lic.client else None,
        "claim_expires_at": lic.claim_expires_at if lic.claim_hash else None,
        "settings": clients.settings_of(lic),
    }
    if key is not None:
        out["license_key"] = key
    return out


def master_key_out(mk: models.MasterKey, key: Optional[str] = None) -> dict:
    out = {"id": mk.id, "label": mk.label, "key_prefix": mk.key_prefix, "created_at": mk.created_at,
           "last_used_at": mk.last_used_at, "revoked_at": mk.revoked_at}
    if key is not None:
        out["key"] = key
    return out


def set_license_key(lic: models.License) -> str:
    key = keys.new_key(keys.LICENSE)
    lic.key_hash, lic.key_prefix = keys.key_hash(key), keys.key_prefix(key)
    return key


def notify_hub():
    """Keys and licenses changed: the hub reloads its directory now instead of within 30 s, so a revoked
    key or license is cut off at once. Best effort; never delays the response."""
    def call():
        try:
            urllib.request.urlopen(f"{HUB_BASE_URL}/refresh", timeout=1).close()
        except Exception as e:
            logger.warning(f"Could not ask the hub to refresh: {e}")
    threading.Thread(target=call, name="hub-refresh", daemon=True).start()


def ea_releases() -> Dict[str, dict]:
    """downloads/manifest.json: version, file, size, SHA-256 and build time of each EA. An entry whose file is
    missing, or that names anything but a file in that folder, is left out."""
    try:
        with open(os.path.join(EA_DIR, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError) as e:
        logger.warning(f"No EA manifest in {EA_DIR}: {e}")
        return {}
    releases = {}
    for kind in EA_KINDS:
        info = manifest.get(kind) if isinstance(manifest, dict) else None
        name = info.get("file") if isinstance(info, dict) else None
        if isinstance(name, str) and os.path.basename(name) == name and os.path.isfile(os.path.join(EA_DIR, name)):
            releases[kind] = {k: info.get(k) for k in ("version", "file", "size", "sha256", "built_at")}
    return releases


def fetch_hub_sessions() -> Optional[list]:
    try:
        with urllib.request.urlopen(f"{HUB_BASE_URL}/sessions", timeout=1) as resp:
            return json.loads(resp.read())["sessions"]
    except Exception as e:
        logger.warning(f"Could not read hub sessions: {e}")
        return None

# --- API Routes ---

def ws_session(token) -> Tuple[Optional[Tuple[int, Optional[int], float]], int]:
    """((user_id, manager scope, token expiry), 0) for a dashboard token, or (None, close code)."""
    if not isinstance(token, str):
        return None, WS_CLOSE_UNAUTHORIZED
    db = database.SessionLocal()
    try:
        user = user_from_token(token, db)
        if user is None:
            return None, WS_CLOSE_UNAUTHORIZED
        # Clients have no link to a manager yet, so there is nothing they may watch
        if is_blocked(user) or user.role not in ("MANAGER", "TDM_DEV"):
            return None, WS_CLOSE_FORBIDDEN
        scope = None if user.role == "TDM_DEV" else user.id
        return (user.id, scope, float(auth.decode_token(token)["exp"])), 0
    finally:
        db.close()

async def receive_auth(websocket: WebSocket, timeout: float) -> Optional[str]:
    """The token of the next {"type": "AUTH", "token": ...} message; None on timeout or anything else."""
    try:
        msg = await asyncio.wait_for(websocket.receive_json(), timeout)
    except (asyncio.TimeoutError, ValueError):
        return None
    return msg.get("token") if isinstance(msg, dict) and msg.get("type") == "AUTH" else None

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    # Browsers can't set headers on a WebSocket, and a token in the URL ends up in proxy logs:
    # the first message carries it instead.
    await websocket.accept()
    try:
        if not schema.ready:
            await websocket.close(code=WS_CLOSE_TRY_LATER)
            return
        session, close_code = await asyncio.to_thread(ws_session, await receive_auth(websocket, WS_AUTH_TIMEOUT))
        if session is None:
            await websocket.close(code=close_code)
            return
        user_id, scope, expires_at = session

        await trade_manager.connect_web(websocket, scope)
        # The connection lives as long as the token; the dashboard re-sends AUTH after each refresh
        while True:
            remaining = expires_at - time.time()
            token = await receive_auth(websocket, remaining) if remaining > 0 else None
            if token is None:
                if remaining > 0:
                    continue  # Keepalive or unknown message: ignore
                await websocket.close(code=WS_CLOSE_UNAUTHORIZED)  # Token expired without a refresh
                return
            renewed, close_code = await asyncio.to_thread(ws_session, token)
            if renewed is None or renewed[0] != user_id:
                await websocket.close(code=close_code or WS_CLOSE_UNAUTHORIZED)
                return
            expires_at = renewed[2]
    except WebSocketDisconnect:
        pass
    except DATABASE_DOWN as e:
        database_outage("/ws", e)
        try:
            await websocket.close(code=WS_CLOSE_TRY_LATER)  # The dashboard retries with backoff
        except RuntimeError:  # Already closed by the client
            pass
    finally:
        trade_manager.disconnect_web(websocket)

def fetch_hub_health() -> dict:
    try:
        with urllib.request.urlopen(HUB_HEALTH_URL, timeout=1) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:  # 503 = hub loop stalled; the body still has the details
        try:
            return json.loads(e.read())
        except Exception:
            return {"status": "error", "message": f"HTTP {e.code}"}
    except Exception as e:
        return {"status": "unreachable", "message": str(e)}

@app.get("/health/live", include_in_schema=False)
async def liveness():
    """Container healthcheck: the process answers. A database outage must not make Docker restart the API
    in a loop (migrate.py would fail on every boot); /health reports it instead."""
    return {"status": "alive"}

@app.get("/health")
@app.get("/api/health")
def health_check(db: Session = Depends(get_session)):
    db_type = "PostgreSQL (Supabase)" if database.IS_POSTGRES else "SQLite (Local)"
    hub = fetch_hub_health()
    try:
        user_count = db.query(models.User).count()
    except Exception as e:
        database_outage("/health", e)
        # Only a dead database makes the API itself unhealthy; hub problems are reported, not fatal.
        # The error stays in the log: it can name the database host and user.
        return JSONResponse(status_code=503, content={"status": "error", "database": "unavailable",
                                                      "schema": schema.state, "hub": hub})
    if not schema.ready:  # Migrating at startup, or the migration failed: data routes answer 503
        return JSONResponse(status_code=503, content={"status": "starting" if schema.state == "pending" else "error",
                                                      "schema": schema.state, "hub": hub})

    return {
        "status": "healthy" if hub.get("status") == "healthy" and not hub.get("warming") else "degraded",
        "version": "v2026.09.15",
        "database_type": db_type,
        "user_count": user_count,
        "schema": schema.state,
        "hub": hub,
    }

@app.post("/token", response_model=Token)
def login_for_access_token(request: Request, form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    check_not_limited("login", request)
    logger.info(f"Login attempt for user: {form_data.username}")
    user = db.query(models.User).filter(func.lower(models.User.email) == form_data.username.strip().lower()).first()

    if not user:
        failure_limiter.fail(f"login:{client_ip(request)}")
        logger.warning(f"Login failed: User {form_data.username} not found")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")

    valid, needs_rehash = auth.verify_password(form_data.password, user.password_hash)
    if not valid:
        failure_limiter.fail(f"login:{client_ip(request)}")
        logger.warning(f"Login failed: Incorrect password for user {form_data.username}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    
    if is_blocked(user):
        logger.warning(f"Login failed: Account {user.email} is {user.status}")
        raise HTTPException(status_code=403, detail=f"Account is {user.status}")

    # sha256_crypt hashes become bcrypt the first time the plain password is available
    if needs_rehash and not auth.validate_password(form_data.password):
        user.password_hash = auth.get_password_hash(form_data.password)
        db.commit()
        logger.info(f"Password hash of {user.email} upgraded to bcrypt")
    
    access_token = auth.create_access_token(data={"sub": user.email, "role": user.role})
    logger.info(f"Login successful for user: {user.email}")
    privacy.log_access(db, user.id, "login", client_ip(request), datetime.datetime.utcnow())
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/token/refresh", response_model=Token)
def refresh_access_token(request: Request, token: str = Depends(oauth2_scheme),
                         current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """A new token for a still-valid one. The session still ends SESSION_MAX_HOURS after the login."""
    auth_time = auth.decode_token(token).get("auth_time")
    privacy.log_access(db, current_user.id, "refresh", client_ip(request), datetime.datetime.utcnow())
    access_token = auth.create_access_token(data={"sub": current_user.email, "role": current_user.role},
                                            session_start=auth_time)
    return {"access_token": access_token, "token_type": "bearer"}

@app.get("/admin/managers")
def list_managers(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    managers = db.query(models.User).filter(models.User.role == "MANAGER").all()
    # Mask passwords
    for m in managers: m.password_hash = "***"
    return managers

@app.post("/admin/managers")
def create_manager(user: UserCreate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    if db.query(models.User).filter(models.User.email == user.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    password_error = auth.validate_password(user.password)
    if password_error:
        raise HTTPException(status_code=400, detail=password_error)
    
    hashed_password = auth.get_password_hash(user.password)
    # Managers created by Dev are active by default, or frozen? Let's say active.
    new_user = models.User(email=user.email, password_hash=hashed_password, role="MANAGER", status="active")
    db.add(new_user)
    db.commit()
    return {"message": "Manager created successfully"}

@app.patch("/admin/managers/{user_id}/status")
def update_manager_status(user_id: int, status: str, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    if status not in ["active", "frozen", "archived"]: raise HTTPException(status_code=400, detail="Invalid status")
    
    manager = db.query(models.User).filter(models.User.id == user_id).first()
    if not manager: raise HTTPException(status_code=404)
    manager.status = status
    db.commit()
    return {"message": f"Manager status updated to {status}"}

@app.post("/strategies")
def create_strategy(strategy: StrategyCreate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    
    # Check if Magic Number already exists for this user
    existing = db.query(models.Strategy).filter(models.Strategy.user_id == current_user.id, models.Strategy.magic_number == strategy.magic_number).first()
    if existing:
        raise HTTPException(status_code=400, detail="Magic Number already exists for this account")

    new_strategy = models.Strategy(user_id=current_user.id, name=strategy.name, magic_number=strategy.magic_number)
    db.add(new_strategy)
    db.commit()
    db.refresh(new_strategy)
    return new_strategy

@app.get("/strategies")
def list_strategies(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    return current_user.strategies

@app.post("/portfolios")
def create_portfolio(portfolio: PortfolioCreate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    new_portfolio = models.Portfolio(user_id=current_user.id, name=portfolio.name)
    db.add(new_portfolio)
    db.commit()
    db.refresh(new_portfolio)
    return new_portfolio

@app.get("/portfolios")
def list_portfolios(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    result = []
    for p in current_user.portfolios:
        factors = performance.lot_factors(db, p.id)
        result.append({
            "id": p.id,
            "name": p.name,
            "strategies": [
                {"id": s.id, "name": s.name, "magic_number": s.magic_number, "lot_factor": factors.get(s.id, 1.0)}
                for s in p.strategies
            ],
            "client_limits": clients.limits_of(p).model_dump(),
            "master_login": p.master_login,
        })
    return result

@app.get("/portfolios/{portfolio_id}/deletion")
def portfolio_deletion(portfolio_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Whether the portfolio can be deleted now (blockers, empty when it can) and what deleting it takes away."""
    portfolio = owned_portfolio(portfolio_id, current_user, db)
    return {"blockers": deletion.blockers(db, portfolio, datetime.datetime.utcnow()),
            "removes": deletion.summary(db, portfolio)}

@app.delete("/portfolios/{portfolio_id}")
def delete_portfolio(portfolio_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The portfolio and all of it, only when no client is left with it (deletion.py)."""
    portfolio = owned_portfolio(portfolio_id, current_user, db)
    blocked = deletion.blockers(db, portfolio, datetime.datetime.utcnow())
    if blocked:
        raise HTTPException(status_code=409, detail="Ainda não dá para excluir: " + " ".join(blocked))
    logger.info(f"Portfolio {portfolio.id} ({portfolio.name}) deleted by manager {current_user.id}: {deletion.summary(db, portfolio)}")
    deletion.delete(db, portfolio)
    db.commit()
    marketplace.clear_cache()
    notify_hub()
    return {"ok": True}

@app.get("/me/manager")
def get_manager_details(current_user: models.User = Depends(get_current_user)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    return {
        "id": current_user.id,
        "email": current_user.email,
        "status": current_user.status
    }

# --- Master keys (SEC-08): one per Master/VPS, shown once, revoked one by one ---

@app.get("/me/master-keys")
def list_master_keys(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    rows = db.query(models.MasterKey).filter(models.MasterKey.user_id == current_user.id).order_by(models.MasterKey.id).all()
    return [master_key_out(mk) for mk in rows]

@app.post("/me/master-keys")
def create_master_key(data: MasterKeyCreate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The key is in this response only: the database keeps its hash."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    active = db.query(models.MasterKey).filter(models.MasterKey.user_id == current_user.id,
                                               models.MasterKey.revoked_at.is_(None)).count()
    if active >= MAX_MASTER_KEYS:
        raise HTTPException(status_code=409, detail=f"Limite de {MAX_MASTER_KEYS} chaves ativas: revogue uma antes")
    key = keys.new_key(keys.MASTER)
    mk = models.MasterKey(user_id=current_user.id, label=data.label.strip(), key_hash=keys.key_hash(key),
                          key_prefix=keys.key_prefix(key))
    db.add(mk)
    db.commit()
    db.refresh(mk)
    logger.info(f"Master key {mk.id} ({mk.key_prefix}) created by manager {current_user.id}")
    notify_hub()
    return master_key_out(mk, key)

@app.delete("/me/master-keys/{key_id}")
def revoke_master_key(key_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The hub drops the Masters connected with it at once."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    mk = db.get(models.MasterKey, key_id)
    if mk is None or mk.user_id != current_user.id: raise HTTPException(status_code=404)
    if mk.revoked_at is None:
        mk.revoked_at = datetime.datetime.utcnow()
        db.commit()
        logger.info(f"Master key {mk.id} ({mk.key_prefix}) revoked by manager {current_user.id}")
        notify_hub()
    db.refresh(mk)
    return master_key_out(mk)

@app.get("/me/connections")
def list_connections(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Masters and Slaves connected to the hub right now."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    latest = {kind: release["version"] for kind, release in ea_releases().items()}  # Flags terminals to update
    sessions = fetch_hub_sessions()
    if sessions is None:
        return {"available": False, "masters": [], "slaves": [], "latest": latest}
    portfolios = {p.id: p.name for p in current_user.portfolios}
    labels = {mk.id: mk.label for mk in db.query(models.MasterKey).filter(models.MasterKey.user_id == current_user.id)}
    masters = [{**s, "key_label": labels.get(s["key_id"])} for s in sessions
               if s["kind"] == "master" and s["manager_id"] == current_user.id]
    slaves = [{**s, "portfolio_name": portfolios[s["portfolio_id"]]} for s in sessions
              if s["kind"] == "slave" and s["portfolio_id"] in portfolios]
    return {"available": True, "masters": masters, "slaves": slaves, "latest": latest}

@app.get("/ea/releases")
def list_ea_releases(current_user: models.User = Depends(get_current_user)):
    """The Master and Slave EAs a manager installs; a client gets the Slave only."""
    kinds = ea_kinds_for(current_user)
    return {kind: release for kind, release in ea_releases().items() if kind in kinds}

def ea_kinds_for(user: models.User) -> Tuple[str, ...]:
    if user.role == "MANAGER": return EA_KINDS
    if user.role == "CLIENT": return ("slave",)
    raise HTTPException(status_code=403)

@app.get("/ea/releases/{kind}")
def download_ea(kind: str, current_user: models.User = Depends(get_current_user)):
    release = ea_releases().get(kind) if kind in ea_kinds_for(current_user) else None
    if release is None: raise HTTPException(status_code=404)
    # no-store: a browser would otherwise hand the cached file to a later request without the token
    return FileResponse(os.path.join(EA_DIR, release["file"]), media_type="application/octet-stream",
                        filename=release["file"], headers={"Cache-Control": "no-store"})

@app.get("/me/copy-issues")
def list_copy_issues(days: int = 7, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Copies the Slaves of this manager's portfolios could not make, or made smaller, in the last `days` days:
    the broker refused the order, there was not enough margin, or the license's lot limit held part of it back
    (the volume is what was left out). Each Slave reports a given failure once. Newest first, at most 200."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolios = {p.id: p.name for p in current_user.portfolios}
    if not portfolios:
        return []
    since = datetime.datetime.utcnow() - datetime.timedelta(days=max(1, min(days, 90)))
    rows = (db.query(models.Execution)
            .filter(models.Execution.portfolio_id.in_(portfolios), models.Execution.created_at >= since,
                    models.Execution.retcode.notin_(models.EXECUTION_DONE))
            .order_by(models.Execution.created_at.desc(), models.Execution.id.desc()).limit(200).all())
    licenses = {(l.portfolio_id, l.client_mt5_login): l.id
                for l in db.query(models.License).filter(models.License.portfolio_id.in_(portfolios))}
    return [{"at": r.created_at, "portfolio_id": r.portfolio_id, "portfolio_name": portfolios[r.portfolio_id],
             "login": r.mt5_login, "license_id": licenses.get((r.portfolio_id, r.mt5_login)), "uid": r.uid,
             "action": r.action, "volume": r.volume, "retcode": r.retcode} for r in rows]

@app.get("/licenses")
def list_licenses(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    # Join nicely to show context
    licenses = db.query(models.License).filter(
        (models.License.strategy_id.in_([s.id for s in current_user.strategies])) | 
        (models.License.portfolio_id.in_([p.id for p in current_user.portfolios]))
    ).all()
    return [license_out(lic) for lic in licenses]

@app.post("/portfolios/{portfolio_id}/add_strategy/{strategy_id}")
def add_strategy_to_portfolio(portfolio_id: int, strategy_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolio = db.query(models.Portfolio).filter(models.Portfolio.id == portfolio_id, models.Portfolio.user_id == current_user.id).first()
    strategy = db.query(models.Strategy).filter(models.Strategy.id == strategy_id, models.Strategy.user_id == current_user.id).first()
    
    if not portfolio or not strategy: raise HTTPException(status_code=404)
    if strategy in portfolio.strategies:
        raise HTTPException(status_code=409, detail="A estratégia já está neste portfólio")
    portfolio.strategies.append(strategy)
    db.commit()
    return {"message": "Strategy added to Portfolio"}

class LotFactorIn(BaseModel):
    lot_factor: float = Field(gt=0, le=100)

@app.put("/portfolios/{portfolio_id}/strategies/{strategy_id}/factor")
def set_strategy_factor(portfolio_id: int, strategy_id: int, data: LotFactorIn,
                        current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """How many times the Master's lots the strategy takes in this portfolio: its clients get the Master's volume
    times it (and times the units they paid for), and the track record counts it so. An open position would change
    size in every client's account at the next SNAP, so it has to close first."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolio = own_portfolio(portfolio_id, current_user, db)
    strategy = next((s for s in portfolio.strategies if s.id == strategy_id), None)
    if not strategy: raise HTTPException(status_code=404)
    factor = round(data.lot_factor, 4)
    if factor == performance.lot_factors(db, portfolio.id).get(strategy.id, 1.0):
        return {"strategy_id": strategy.id, "lot_factor": factor}
    open_positions = db.query(models.MasterPosition).filter(
        models.MasterPosition.strategy_id == strategy.id, models.MasterPosition.closed_at.is_(None)).count()
    if open_positions:
        raise HTTPException(status_code=409, detail=(
            f"{strategy.name} tem {open_positions} {'posição aberta' if open_positions == 1 else 'posições abertas'}. "
            "Mudar o fator agora mudaria o tamanho das cópias abertas dos clientes: espere o fechamento no master."))
    items = models.portfolio_items.c
    db.execute(models.portfolio_items.update().where(items.portfolio_id == portfolio.id, items.strategy_id == strategy.id)
               .values(lot_factor=factor))
    db.commit()
    notify_hub()
    marketplace.clear_cache()
    logger.info(f"Portfolio {portfolio.id}: strategy {strategy.id} at {factor}x the Master's lots, by manager {current_user.id}")
    return {"strategy_id": strategy.id, "lot_factor": factor}

@app.delete("/portfolios/{portfolio_id}/strategies/{strategy_id}")
def remove_strategy_from_portfolio(portfolio_id: int, strategy_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolio = db.query(models.Portfolio).filter(models.Portfolio.id == portfolio_id, models.Portfolio.user_id == current_user.id).first()
    strategy = next((s for s in portfolio.strategies if s.id == strategy_id), None) if portfolio else None
    if not strategy: raise HTTPException(status_code=404)

    # The next SNAP of this portfolio would no longer list these positions, and every Slave would close its copies
    open_positions = db.query(models.MasterPosition).filter(
        models.MasterPosition.strategy_id == strategy.id, models.MasterPosition.closed_at.is_(None)
    ).count()
    if open_positions:
        raise HTTPException(status_code=409, detail=(
            f"{strategy.name} tem {open_positions} {'posição aberta' if open_positions == 1 else 'posições abertas'}. "
            "Remover agora fecharia as cópias dos clientes deste portfólio: espere o fechamento no master."
        ))
    portfolio.strategies.remove(strategy)
    db.commit()
    logger.info(f"Strategy {strategy.id} removed from portfolio {portfolio.id} by manager {current_user.id}")
    return {"message": "Strategy removed from Portfolio"}

@app.post("/licenses")
def create_license(license_data: LicenseCreate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    port = db.query(models.Portfolio).filter(models.Portfolio.id == license_data.portfolio_id, models.Portfolio.user_id == current_user.id).first()
    if not port: raise HTTPException(status_code=404, detail="Portfolio not found")
    existing = db.query(models.License).filter(
        models.License.portfolio_id == port.id, models.License.client_mt5_login == license_data.client_mt5_login
    ).first()
    if existing:
        state = "ativa" if existing.is_active else "revogada: reative-a na lista"
        raise HTTPException(status_code=409, detail=f"A conta {license_data.client_mt5_login} já tem licença neste portfólio ({state})")
    refuse_master_account(db, license_data.client_mt5_login)

    new_license = models.License(
        portfolio_id=license_data.portfolio_id,
        client_mt5_login=license_data.client_mt5_login,
        max_lots=license_data.max_lots,
        expires_at=utc_naive(license_data.expires_at),
    )
    key = set_license_key(new_license)
    db.add(new_license)
    db.commit()
    db.refresh(new_license)
    notify_hub()
    return license_out(new_license, key)

def owned_license(license_id: int, user: models.User, db: Session) -> models.License:
    if user.role != "MANAGER": raise HTTPException(status_code=403)
    lic = db.get(models.License, license_id)
    owner = None
    if lic is not None:
        owner = lic.portfolio.user_id if lic.portfolio else (lic.strategy.user_id if lic.strategy else None)
    if owner != user.id: raise HTTPException(status_code=404)
    return lic

@app.post("/licenses/{license_id}/key")
def regenerate_license_key(license_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """New Slave key for this license; the previous one stops working at once (the hub drops its connection)."""
    lic = owned_license(license_id, current_user, db)
    if lic.portfolio_id is None:
        raise HTTPException(status_code=409, detail="Licenças por estratégia ainda não funcionam no hub")
    key = set_license_key(lic)
    hosted = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic.id).first()
    if hosted is not None:  # The pod gets the new key and restarts the terminal with it
        hosted.license_key_enc = hosting.encrypt(hosting_cipher(), key)
        hosted.config_version += 1
        hosted.updated_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(lic)
    logger.info(f"License {lic.id} got a new key ({lic.key_prefix}) from manager {current_user.id}")
    notify_hub()
    return license_out(lic, key)

@app.patch("/licenses/{license_id}")
def update_license(license_id: int, changes: LicenseUpdate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Edit the lot limit, the expiry, or revoke/reactivate. A revoked or expired Slave stops opening positions
    but keeps managing the ones that were open when it stopped being valid."""
    lic = owned_license(license_id, current_user, db)
    if changes.max_lots is not None:
        lic.max_lots = changes.max_lots
    if changes.is_active is not None and changes.is_active != lic.is_active:
        lic.is_active = changes.is_active
        lic.revoked_at = None if changes.is_active else datetime.datetime.utcnow()
    if "expires_at" in changes.model_fields_set:
        lic.expires_at = utc_naive(changes.expires_at)
    db.commit()
    db.refresh(lic)
    logger.info(f"License {lic.id} updated by manager {current_user.id}: max_lots={lic.max_lots} "
                f"is_active={lic.is_active} expires_at={lic.expires_at}")
    notify_hub()
    return license_out(lic)

# --- Hosted terminals (hosting.py) ---

def hosting_cipher():
    f = hosting.cipher()
    if f is None:
        raise HTTPException(status_code=503, detail="Hospedagem não configurada no servidor (HOSTING_SECRET ausente ou inválido)")
    return f

def pod_from_request(request: Request, db: Session) -> models.HostedPod:
    check_not_limited("pod", request)
    header = request.headers.get("Authorization", "")
    key = header[7:].strip() if header.startswith("Bearer ") else ""
    pod = db.query(models.HostedPod).filter(models.HostedPod.key_hash == keys.key_hash(key),
                                            models.HostedPod.revoked_at.is_(None)).first() if key.startswith(keys.POD) else None
    if pod is None:
        failure_limiter.fail(f"pod:{client_ip(request)}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown or revoked pod key")
    return pod

@app.get("/hosting")
def list_hosting(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The manager's hosted terminals with what their pod last reported, and the broker servers the pods support."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    now = datetime.datetime.utcnow()
    portfolio_ids = [p.id for p in current_user.portfolios]
    terminals = (db.query(models.HostedTerminal).join(models.License)
                 .filter(models.License.portfolio_id.in_(portfolio_ids))
                 .order_by(models.HostedTerminal.id).all()) if portfolio_ids else []
    connected = {s.get("license_id") for s in (fetch_hub_sessions() or []) if s.get("kind") == "slave"} if terminals else set()
    return {"available": hosting.cipher() is not None, "servers": hosting.known_servers(db, now),
            "terminals": [hosting.terminal_out(t, now, t.license_id in connected) for t in terminals]}

@app.put("/licenses/{license_id}/hosting")
def update_hosting(license_id: int, changes: hosting.HostingUpdate, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Hosts this license's Slave in a pod, or changes how it runs: the pod restarts the terminal with the new
    configuration. The first call needs the server and the password, and gives the license a new key, so a Slave
    the client runs on their own machine is disconnected."""
    f = hosting_cipher()
    lic = owned_license(license_id, current_user, db)
    if lic.portfolio_id is None:
        raise HTTPException(status_code=409, detail="Licenças por estratégia ainda não funcionam no hub")
    return save_hosting(lic, changes, f, current_user, db)

def save_hosting(lic: models.License, changes: hosting.HostingUpdate, f, user: models.User, db: Session, exempt: bool = True):
    if changes.enabled or db.query(models.HostedTerminal.id).filter(models.HostedTerminal.license_id == lic.id).first() is None:
        refuse_master_account(db, lic.client_mt5_login)  # Turning off or removing one that slipped through stays possible
    now = datetime.datetime.utcnow()
    try:
        t, created = hosting.upsert(db, lic, changes, f, now, set_license_key, exempt)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    db.commit()
    db.refresh(t)
    logger.info(f"Hosting of license {lic.id} {'created' if created else 'updated'} by {user.role.lower()} {user.id}: "
                f"server={t.server} enabled={t.enabled} exempt={t.exempt} version={t.config_version}")
    notify_hub()  # A new key cuts the previous one off at once; new settings reach the Slave as CFG
    return hosting.terminal_out(t, now)

@app.delete("/licenses/{license_id}/hosting")
def remove_hosting(license_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Stops hosting: the pod closes the terminal and deletes its folder at its next sync. Nobody else has the
    license key the pod used: generate a new one to run the Slave elsewhere."""
    return delete_hosting(owned_license(license_id, current_user, db), current_user, db)

def delete_hosting(lic: models.License, user: models.User, db: Session):
    """The hosting's Stripe subscription, if any, ends with it."""
    t = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic.id).first()
    if t is None: raise HTTPException(status_code=404)
    try:
        payments.end_hosting(t)
    except payments.PaymentError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    db.delete(t)
    db.commit()
    logger.info(f"Hosting of license {lic.id} removed by {user.role.lower()} {user.id}")
    return {"message": "Hospedagem removida"}

# --- Client accounts (clients.py) ---

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Sign-ups per client IP per hour: an open form is the cheapest way to fill the users table
signup_limiter = FailureLimiter(int(os.getenv("SIGNUP_MAX_PER_HOUR", "5")), 3600)
email_check_limiter = FailureLimiter(int(os.getenv("EMAIL_CHECK_MAX_PER_HOUR", "30")), 3600)


class EmailCheckRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)
    name: Optional[str] = Field(default=None, max_length=100, pattern=hosting.ONE_LINE)  # Filled in later
    cpf: Optional[str] = Field(default=None, max_length=20)
    broker: Optional[marketplace.BrokerChoice] = None
    broker_other: Optional[str] = Field(default=None, max_length=60, pattern=hosting.ONE_LINE)
    advisor: Optional[str] = Field(default=None, max_length=120, pattern=hosting.ONE_LINE)
    advisor_unknown: bool = False
    terms_accepted: bool = False  # The sign-up screens show the Terms of Use and the Privacy Policy
    terms_version: Optional[str] = Field(default=None, max_length=16, pattern=r"^\d+(\.\d+)*$")  # The one on screen
    phone: Optional[str] = Field(default=None, max_length=30)  # The WhatsApp, optional (funnel.py)
    whatsapp_opt_in: bool = False  # Its own box: may the Trademetric message that number
    origin: Optional[dict] = None  # The campaign that brought the visitor (lib/origin.ts, funnel.clean_origin)


class ClaimRequest(BaseModel):
    code: str = Field(min_length=4, max_length=40)


class ClientHosting(BaseModel):
    """What a client sets on its own hosted terminal; the Slave settings go through /settings."""
    server: Optional[str] = hosting.HostingUpdate.model_fields["server"]
    password: Optional[str] = hosting.HostingUpdate.model_fields["password"]
    enabled: Optional[bool] = None


@app.post("/auth/email-check")
def check_email(data: EmailCheckRequest, request: Request, db: Session = Depends(get_db)):
    """Tells the checkout wizard whether an email already has an account (ask for password) or is new (create account)."""
    ip = client_ip(request)
    if email_check_limiter.blocked(f"email-check:{ip}"):
        raise HTTPException(status_code=429, detail="Muitas tentativas a partir desta rede. Aguarde alguns minutos.")
    email = data.email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise HTTPException(status_code=422, detail="Email inválido")
    email_check_limiter.fail(f"email-check:{ip}")
    exists = db.query(models.User.id).filter(func.lower(models.User.email) == email).first() is not None
    return {"exists": exists}


@app.post("/register")
def register(data: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Open sign-up for clients, logged in at once. Licenses are linked afterwards with an access code."""
    ip = client_ip(request)
    if signup_limiter.blocked(f"signup:{ip}"):
        raise HTTPException(status_code=429, detail="Muitos cadastros a partir desta rede. Tente de novo mais tarde.")
    email = data.email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise HTTPException(status_code=422, detail="Email inválido")
    if auth.validate_password(data.password):
        raise HTTPException(status_code=422, detail=f"A senha precisa ter de {auth.PASSWORD_MIN_LENGTH} a "
                                                    f"{auth.PASSWORD_MAX_BYTES} caracteres")
    if not data.terms_accepted:
        raise HTTPException(status_code=422, detail="Aceite os Termos de Uso e a Política de Privacidade para criar a conta")
    try:
        cpf = auth.clean_cpf(data.cpf)
        phone = funnel.clean_phone(data.phone)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    signup_limiter.fail(f"signup:{ip}")
    if db.query(models.User).filter(func.lower(models.User.email) == email).first():
        raise HTTPException(status_code=409, detail="Este email já tem conta: entre com ele")
    if cpf is not None and db.query(models.User.id).filter(models.User.cpf == cpf).first():
        raise HTTPException(status_code=409, detail="Este CPF já está cadastrado")
    user = models.User(email=email, name=(data.name or "").strip() or None, password_hash=auth.get_password_hash(data.password),
                       cpf=cpf, role="CLIENT", status="active", terms_accepted_at=datetime.datetime.utcnow(),
                       terms_version=data.terms_version or privacy.TERMS_VERSION, terms_ip=ip[:45], phone=phone,
                       whatsapp_opt_in_at=datetime.datetime.utcnow() if phone and data.whatsapp_opt_in else None,
                       signup_origin=funnel.clean_origin(data.origin))
    marketplace.apply_broker(user, marketplace.BrokerIn(broker=data.broker, broker_other=data.broker_other,
                                                        advisor=data.advisor, advisor_unknown=data.advisor_unknown))
    db.add(user)
    db.commit()
    logger.info(f"Client {user.id} signed up")
    privacy.log_access(db, user.id, "signup", ip, datetime.datetime.utcnow())
    if mailer.enabled():
        token = mailer.issue_token(db, user, "verify", datetime.datetime.utcnow())
        db.commit()
        mailer.send_verification(user, token)
    return {"access_token": auth.create_access_token(data={"sub": user.email, "role": user.role}),
            "token_type": "bearer"}

def client_only(user: models.User):
    if user.role != "CLIENT": raise HTTPException(status_code=403)

def own_license(license_id: int, user: models.User, db: Session) -> models.License:
    client_only(user)
    lic = db.get(models.License, license_id)
    if lic is None or lic.client_user_id != user.id: raise HTTPException(status_code=404)
    return lic

def my_license_view(lic: models.License, db: Session) -> dict:
    terminal = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic.id).first()
    session = next((s for s in (fetch_hub_sessions() or [])
                    if s.get("kind") == "slave" and s.get("license_id") == lic.id), None)
    return clients.license_view(lic, terminal, session, datetime.datetime.utcnow()) | {
        "billing": billing_view(stripe_subscriptions([lic.id], db).get(lic.id))} | license_extras([lic], db)[lic.id]

def license_extras(lics, db: Session) -> Dict[int, dict]:
    """Per license: the free days of a launch code, and its portfolio's listing with the plans a renewal can take."""
    ids = [l.id for l in lics]
    free = promos.of_licenses(db, ids)
    hosted_subs = ({lid for (lid,) in db.query(models.Subscription.license_id).filter(
        models.Subscription.license_id.in_(ids), models.Subscription.wants_hosting.is_(True))}
        if ids else set())
    portfolios = {l.portfolio_id for l in lics if l.portfolio_id is not None}
    listings = {l.portfolio_id: l for l in db.query(models.Listing).filter(
        models.Listing.portfolio_id.in_(portfolios), models.Listing.status == "published")} if portfolios else {}
    out = {}
    for l in lics:
        listing = listings.get(l.portfolio_id)
        plans = marketplace.active_plans(listing) if listing is not None and marketplace.pay_online(listing) else []
        out[l.id] = {"promo": free.get(l.id), "listing_slug": listing.slug if listing else None,
                     "listing_markets": [m for m in (listing.markets or "").split(",") if m] if listing else [],
                     "wants_hosting": l.id in hosted_subs,
                     "renew_plans": [marketplace.plan_out(p, public=True) for p in plans]}
    return out

def stripe_subscriptions(license_ids, db: Session) -> Dict[int, models.Subscription]:
    """The Stripe subscription behind each license, the latest when it had several."""
    if not license_ids: return {}
    rows = (db.query(models.Subscription)
            .filter(models.Subscription.license_id.in_(license_ids), models.Subscription.stripe_subscription_id.isnot(None))
            .order_by(models.Subscription.id).all())
    return {s.license_id: s for s in rows}

def billing_view(sub: Optional[models.Subscription]) -> Optional[dict]:
    """How the license is paid in Stripe, and the plans it can change to."""
    if sub is None: return None
    return {"subscription_id": sub.id, "status": sub.stripe_status, "renewing": sub.stripe_status in payments.RENEWING,
            "cancel_at_period_end": bool(sub.stripe_cancel_at_period_end), "period_end": sub.stripe_period_end,
            "plan": marketplace.plan_out(sub.plan, public=True), "quantity": sub.quantity or 1,
            "pending_quantity": sub.pending_quantity, "lots": marketplace.lots_of(sub),
            "max_quantity": marketplace.MAX_CONTRACTS,
            "plans": [marketplace.plan_out(p, public=True) for p in marketplace.active_plans(sub.listing)]}

class PauseIn(BaseModel):
    paused: bool

@app.get("/me/dashboard")
def get_client_dashboard(days: int = 30, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Overview for the client/subscriber: today, week and month profit, running strategies, cumulative curve, traders."""
    client_only(current_user)
    return clients.client_dashboard(db, current_user, datetime.datetime.utcnow(), days=days)


@app.get("/me/results-widgets")
def get_client_results_widgets(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Top 5 published strategies by monthly profit/lot, today's economic events, and Yahoo Finance global indices."""
    client_only(current_user)
    return market_pulse.results_widgets(db, current_user, datetime.datetime.utcnow())

@app.put("/me/licenses/{license_id}/pause")
def pause_my_license(license_id: int, data: PauseIn, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Soft pause toggle: when paused, stops opening new positions but keeps managing and closing open ones."""
    lic = own_license(license_id, current_user, db)
    now = datetime.datetime.utcnow()
    clients.set_pause(lic, data.paused, now)
    db.commit()
    logger.info(f"License {lic.id}: pause set to {data.paused} by client {current_user.id}")
    notify_hub()
    db.refresh(lic)
    return my_license_view(lic, db)

@app.post("/me/licenses/pause-all")
def pause_all_my_licenses(data: PauseIn, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Master pause toggle: pause or resume all active licenses belonging to this client."""
    client_only(current_user)
    now = datetime.datetime.utcnow()
    lics = db.query(models.License).filter(models.License.client_user_id == current_user.id).all()
    count = 0
    for lic in lics:
        if clients.license_valid(lic, now):
            clients.set_pause(lic, data.paused, now)
            count += 1
    db.commit()
    logger.info(f"Client {current_user.id} set pause={data.paused} for {count} licenses")
    notify_hub()
    return {"paused": data.paused, "count": count}

@app.get("/me/licenses")
def list_my_licenses(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The client's licenses, with how each one is copying right now."""
    client_only(current_user)
    now = datetime.datetime.utcnow()
    lics = db.query(models.License).filter(models.License.client_user_id == current_user.id).order_by(models.License.id).all()
    ids = [l.id for l in lics]
    terminals = {t.license_id: t for t in db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id.in_(ids))} if ids else {}
    sessions = {s.get("license_id"): s for s in (fetch_hub_sessions() or []) if s.get("kind") == "slave"} if ids else {}
    available = hosting.cipher() is not None
    billing = stripe_subscriptions(ids, db)
    extras = license_extras(lics, db)
    room = available and hosting.room(db, now) > 0
    return {"hosting_available": available, "servers": hosting.known_servers(db, now) if available else [],
            "hosting_price": payments.hosting_terms() if available else None, "hosting_room": room,
            "licenses": [clients.license_view(l, terminals.get(l.id), sessions.get(l.id), now)
                         | {"billing": billing_view(billing.get(l.id))} | extras[l.id] for l in lics]}

@app.post("/me/licenses/claim")
def claim_license(data: ClaimRequest, request: Request, current_user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """Links the license behind a manager's access code to this client. The code works once."""
    client_only(current_user)
    check_not_limited("claim", request)
    lic = clients.find_claim(db, data.code, datetime.datetime.utcnow())
    if lic is None:
        failure_limiter.fail(f"claim:{client_ip(request)}")
        raise HTTPException(status_code=404, detail="Código inválido ou vencido. Peça um novo a quem vendeu a licença.")
    lic.client_user_id, lic.claim_hash, lic.claim_expires_at = current_user.id, None, None
    db.commit()
    db.refresh(lic)
    logger.info(f"License {lic.id} claimed by client {current_user.id}")
    return my_license_view(lic, db)

@app.get("/me/licenses/{license_id}/copies")
def list_my_copies(license_id: int, days: int = 30, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    lic = own_license(license_id, current_user, db)
    return clients.copies(db, lic, days, datetime.datetime.utcnow())

@app.get("/me/licenses/{license_id}/issues")
def list_my_issues(license_id: int, days: int = 7, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Copies this license's Slave could not make, or made smaller (same as the manager's /me/copy-issues)."""
    lic = own_license(license_id, current_user, db)
    since = datetime.datetime.utcnow() - datetime.timedelta(days=max(1, min(days, 90)))
    rows = (db.query(models.Execution)
            .filter(models.Execution.portfolio_id == lic.portfolio_id, models.Execution.mt5_login == lic.client_mt5_login,
                    models.Execution.created_at >= since, models.Execution.retcode.notin_(models.EXECUTION_DONE))
            .order_by(models.Execution.created_at.desc(), models.Execution.id.desc()).limit(200).all())
    return [{"at": r.created_at, "uid": r.uid, "action": r.action, "volume": r.volume, "retcode": r.retcode} for r in rows]

@app.put("/me/licenses/{license_id}/settings")
def update_my_settings(license_id: int, data: clients.ClientSettings, current_user: models.User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """The client's Slave settings, inside the limits of the portfolio. The hub sends them to the Slave (CFG)."""
    lic = own_license(license_id, current_user, db)
    error = clients.check_settings(data, clients.limits_of(lic.portfolio))
    if error:
        raise HTTPException(status_code=422, detail=error)
    if clients.apply_settings(lic, data.model_dump()):
        db.commit()
        logger.info(f"License {lic.id}: settings changed by client {current_user.id}")
        notify_hub()
    db.refresh(lic)
    return my_license_view(lic, db)

@app.put("/me/licenses/{license_id}/hosting")
def update_my_hosting(license_id: int, changes: ClientHosting, current_user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    """The client hosts its own license: the manager never sees the broker password. With STRIPE_HOSTING_PRICE_ID
    set, a new terminal only runs once its hosting is paid apart (/hosting/checkout); legacy bundled payments are still linked."""
    f = hosting_cipher()
    lic = own_license(license_id, current_user, db)
    account_required(lic)
    charged = payments.hosting_price() is not None
    new = db.query(models.HostedTerminal.id).filter(models.HostedTerminal.license_id == lic.id).first() is None
    prepaid = payments.bundled_hosting(db, lic.id) if charged and new else None
    if charged and new and prepaid is None:
        no_room(db)  # Already paid for: it waits in the queue instead (watch_hosting_queue)
    out = save_hosting(lic, hosting.HostingUpdate(**changes.model_dump()), f, current_user, db, exempt=not charged)
    if prepaid is not None:
        t = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic.id).one()
        now = datetime.datetime.utcnow()
        if payments.attach_bundled(db, t, prepaid[0], prepaid[1], now):
            db.commit()
            db.refresh(t)
            out = hosting.terminal_out(t, now)
    return out

@app.delete("/me/licenses/{license_id}/hosting")
def remove_my_hosting(license_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return delete_hosting(own_license(license_id, current_user, db), current_user, db)

def no_room(db: Session):
    """Nobody pays for hosting the pods have no room for."""
    if hosting.room(db, datetime.datetime.utcnow()) <= 0:
        raise HTTPException(status_code=409, detail="A nuvem está sem vagas no momento. Use o EA no seu computador "
                                                    "por enquanto e tente de novo mais tarde.")

class RenewalChange(BaseModel):
    renew: bool  # False: ends with the paid period; True: undoes that

def my_terminal(license_id: int, user: models.User, db: Session) -> models.HostedTerminal:
    lic = own_license(license_id, user, db)
    t = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic.id).first()
    if t is None: raise HTTPException(status_code=404, detail="Esta licença não está hospedada")
    return t

@app.post("/me/licenses/{license_id}/hosting/checkout")
def open_hosting_checkout(license_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Stripe's payment page for hosting this license, a subscription apart from the portfolio's. Paid, the pod
    starts the terminal at its next sync."""
    t = my_terminal(license_id, current_user, db)
    if t.exempt: raise HTTPException(status_code=409, detail="A hospedagem desta licença não é cobrada")
    legacy_removed = t.stripe_item_id is not None and t.stripe_cancel_at_period_end
    if t.stripe_status in payments.RENEWING and not legacy_removed: raise HTTPException(status_code=409, detail="A hospedagem desta licença já está paga")
    if payments.link_bundled(db, t, datetime.datetime.utcnow()):  # Paid with the portfolio: back to the license, paid
        db.commit()
        return {"url": f"{mailer.public_url()}/client/licenses/{license_id}?hospedagem=ok"}
    if t.pod_id is None:  # A terminal that ran before keeps its place in its pod
        no_room(db)
    try:
        url = payments.hosting_checkout(t, current_user, datetime.datetime.utcnow())
    except payments.PaymentError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    db.commit()
    return {"url": url}

@app.post("/me/licenses/{license_id}/hosting/renewal")
def set_my_hosting_renewal(license_id: int, data: RenewalChange, current_user: models.User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    """Cancels the hosting's renewal (the terminal runs until the paid period ends, then stops) or resumes it."""
    t = my_terminal(license_id, current_user, db)
    if not payments.enabled() or t.stripe_subscription_id is None or t.stripe_status not in payments.RENEWING:
        raise HTTPException(status_code=409, detail="A hospedagem desta licença não está ativa na Stripe")
    try:
        payments.set_hosting_renewal(db, t, data.renew, datetime.datetime.utcnow())
    except payments.PaymentError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    db.commit()
    logger.info(f"Hosting of license {license_id}: client {current_user.id} set renewal to {data.renew}")
    return my_license_view(t.license, db)

class AccountIn(BaseModel):
    mt5_login: int = Field(gt=0, le=10**12)

@app.put("/me/licenses/{license_id}/account")
def connect_account(license_id: int, data: AccountIn, current_user: models.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    """The MT5 account of a license bought without one. Once set, only the manager changes it."""
    lic = own_license(license_id, current_user, db)
    if lic.client_mt5_login is not None:
        raise HTTPException(status_code=409, detail="Esta licença já tem conta. Para trocar, fale com o trader")
    if mailer.enabled() and current_user.email_verified_at is None:
        raise HTTPException(status_code=403, detail="Confirme seu email antes de conectar a conta: o link está na sua caixa de entrada")
    if db.query(models.License).filter(models.License.portfolio_id == lic.portfolio_id,
                                       models.License.client_mt5_login == data.mt5_login).first():
        raise HTTPException(status_code=409, detail="Esta conta MT5 já tem licença deste portfólio")
    refuse_master_account(db, data.mt5_login)
    lic.client_mt5_login = data.mt5_login
    started = promos.start(db, lic, datetime.datetime.utcnow())  # A launch code's free days count from now
    db.commit()
    logger.info(f"License {lic.id}: client {current_user.id} connected MT5 account {data.mt5_login}"
                + (f", free until {lic.expires_at}" if started else ""))
    notify_hub()
    return my_license_view(lic, db)

def refuse_master_account(db: Session, login: Optional[int]):
    """A Slave on a Master's account would copy the Master's own trades back into it, and the Master would publish
    those copies again (the hub drops such a Slave too: hub_ws.py)."""
    if login is None:
        return
    if (db.query(models.MasterAccount.id).filter(models.MasterAccount.master_login == login).first() is not None
            or db.query(models.Portfolio.id).filter(models.Portfolio.master_login == login).first() is not None):
        raise HTTPException(status_code=409, detail=f"A conta {login} é a conta de um Master: copiar para ela repetiria "
                                                    "as operações do próprio Master. Use outra conta MT5")

def account_required(lic: models.License):
    if lic.client_mt5_login is None:
        raise HTTPException(status_code=409, detail="Conecte a conta MT5 da licença primeiro")

@app.post("/me/licenses/{license_id}/key")
def new_my_key(license_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """A key for the Slave on the client's own computer, shown once; the previous one stops working."""
    lic = own_license(license_id, current_user, db)
    account_required(lic)
    hosted = db.query(models.HostedTerminal).filter(models.HostedTerminal.license_id == lic.id).first()
    if hosted is not None and hosted.license_key_enc:  # Not paid yet: the terminal has no key, the EA keeps copying
        raise HTTPException(status_code=409, detail="Esta licença roda no nosso servidor e a chave fica com ele. "
                                                    "Remova a hospedagem para usar o EA no seu computador.")
    key = set_license_key(lic)
    db.commit()
    logger.info(f"License {lic.id} got a new key ({lic.key_prefix}) from client {current_user.id}")
    notify_hub()
    return {"license_key": key, "key_prefix": lic.key_prefix}

@app.post("/licenses/{license_id}/claim-code")
def create_claim_code(license_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """A one-time code the client types after signing up to get this license; it replaces any earlier code.
    Claiming a license linked to someone else moves it to the new account."""
    lic = owned_license(license_id, current_user, db)
    if lic.portfolio_id is None:
        raise HTTPException(status_code=409, detail="Licenças por estratégia ainda não funcionam no hub")
    code, expires_at = clients.set_claim(lic, datetime.datetime.utcnow())
    db.commit()
    logger.info(f"License {lic.id}: access code created by manager {current_user.id}")
    return {"code": code, "expires_at": expires_at}

@app.delete("/licenses/{license_id}/client")
def unlink_client(license_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The license leaves the client's account (copying goes on: the Slave does not depend on it)."""
    lic = owned_license(license_id, current_user, db)
    lic.client_user_id, lic.claim_hash, lic.claim_expires_at = None, None, None
    db.commit()
    db.refresh(lic)
    logger.info(f"License {lic.id}: client unlinked by manager {current_user.id}")
    return license_out(lic)

@app.put("/licenses/{license_id}/settings")
def update_license_settings(license_id: int, data: hosting.SlaveInputs, current_user: models.User = Depends(get_current_user),
                            db: Session = Depends(get_db)):
    """The manager sets any Slave setting of the license, outside the portfolio's client limits too."""
    lic = owned_license(license_id, current_user, db)
    new = json.dumps(data.model_dump(exclude_none=True), sort_keys=True)
    if new != (lic.settings or "{}"):
        lic.settings = new
        db.commit()
        logger.info(f"License {lic.id}: settings changed by manager {current_user.id}")
        notify_hub()
    db.refresh(lic)
    return license_out(lic)

@app.get("/portfolios/{portfolio_id}/performance")
def portfolio_performance(portfolio_id: int, days: int = 90, current_user: models.User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    """What the portfolio's strategies realized in the period, from the Master's deals (Master 4.01+)."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolio = db.query(models.Portfolio).filter(models.Portfolio.id == portfolio_id,
                                                  models.Portfolio.user_id == current_user.id).first()
    if not portfolio: raise HTTPException(status_code=404)
    return performance.portfolio(db, portfolio, days, datetime.datetime.utcnow())

class DashLinkIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    history_days: int = Field(0, ge=0, le=dash_bridge.HISTORY_MAX_DAYS)

def own_portfolio(portfolio_id: int, current_user: models.User, db: Session) -> models.Portfolio:
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolio = db.query(models.Portfolio).filter(models.Portfolio.id == portfolio_id,
                                                  models.Portfolio.user_id == current_user.id).first()
    if not portfolio: raise HTTPException(status_code=404)
    return portfolio

@app.get("/portfolios/{portfolio_id}/dash")
def get_dash_link(portfolio_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The portfolio's link to a Trademetric Dash portfolio, if any (dash_bridge.py)."""
    portfolio = own_portfolio(portfolio_id, current_user, db)
    link = db.query(models.DashLink).filter(models.DashLink.portfolio_id == portfolio.id).first()
    return {"available": hosting.cipher() is not None, "link": dash_bridge.link_out(link)}

@app.put("/portfolios/{portfolio_id}/dash")
def save_dash_link(portfolio_id: int, data: DashLinkIn, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Links the portfolio to a Dash portfolio by its API token: from now on (or from history_days before), each
    trade the Master closes in one of its strategies goes to the Dash. The Dash checks the token first."""
    portfolio = own_portfolio(portfolio_id, current_user, db)
    token = data.token.strip()
    if not dash_bridge.TOKEN_PATTERN.match(token):
        raise HTTPException(status_code=422, detail="Cole o token de API do portfólio do Dash: ele começa com tc_")
    fernet = hosting.cipher()
    if fernet is None:
        raise HTTPException(status_code=503, detail="O vínculo com o Dash não está disponível neste servidor")
    status_code, _ = dash_bridge.send(token, [])  # Nothing to ingest: the Dash only checks the token and the plan
    if status_code not in (200, 201):
        refused = dash_bridge.refusal(status_code)
        if refused:
            raise HTTPException(status_code=422, detail=refused)
        raise HTTPException(status_code=502, detail="Não foi possível falar com o Dash agora. Tente de novo em alguns minutos.")
    now = datetime.datetime.utcnow()
    link = db.query(models.DashLink).filter(models.DashLink.portfolio_id == portfolio.id).first()
    if link is None:
        link = models.DashLink(portfolio_id=portfolio.id, created_at=now, sent_count=0)
        db.add(link)
    link.token_encrypted = fernet.encrypt(token.encode()).decode()
    link.token_hint = token[-4:]
    link.deal_cursor = 0  # The Dash drops what it already has (external_id): going through again is safe
    link.send_since = now - datetime.timedelta(days=data.history_days)
    link.status, link.last_error = "active", None
    link.backtest_fetched_at = None  # The next round reads this portfolio's backtest
    db.commit()
    db.refresh(link)
    logger.info(f"Portfolio {portfolio.id}: linked to the Dash (history {data.history_days} days)")
    return dash_bridge.link_out(link)

@app.get("/portfolios/{portfolio_id}/backtest")
def portfolio_backtest(portfolio_id: int, days: int = 90, current_user: models.User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """The linked Dash portfolio's backtest and the cone, for the manager, whether or not the listing shows it."""
    portfolio = own_portfolio(portfolio_id, current_user, db)
    link = db.query(models.DashLink).filter(models.DashLink.portfolio_id == portfolio.id).first()
    return backtest.view(db, portfolio, link, days, datetime.datetime.utcnow(), seed=portfolio.id)

@app.delete("/portfolios/{portfolio_id}/dash")
def delete_dash_link(portfolio_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    portfolio = own_portfolio(portfolio_id, current_user, db)
    db.query(models.DashLink).filter(models.DashLink.portfolio_id == portfolio.id).delete()
    db.commit()
    logger.info(f"Portfolio {portfolio.id}: Dash link removed")
    return {"message": "Vínculo removido"}

@app.get("/portfolios/{portfolio_id}/followers")
def portfolio_followers(portfolio_id: int, days: int = 90, current_user: models.User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    """How the portfolio's followers copied it. The manager sees it with any number of followers: he already sees
    each client's copies."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolio = db.query(models.Portfolio).filter(models.Portfolio.id == portfolio_id,
                                                  models.Portfolio.user_id == current_user.id).first()
    if not portfolio: raise HTTPException(status_code=404)
    return followers.portfolio(db, portfolio, days, datetime.datetime.utcnow())

@app.get("/me/licenses/{license_id}/performance")
def my_performance(license_id: int, days: int = 90, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """The client's own result on this license next to what the portfolio realized in the same period."""
    lic = own_license(license_id, current_user, db)
    now = datetime.datetime.utcnow()
    return {"copies": performance.copies(db, lic, days, now),
            "portfolio": performance.portfolio(db, lic.portfolio, days, now) if lic.portfolio else None}

class PortfolioOriginIn(BaseModel):
    master_login: Optional[int] = Field(default=None, ge=1)

@app.get("/me/master-accounts")
def list_master_accounts(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The accounts the manager's Masters ever ran on (V2HELLO), with their currency and latest balance (V2ACC)."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    out = []
    for a in (db.query(models.MasterAccount).filter(models.MasterAccount.manager_id == current_user.id)
              .order_by(models.MasterAccount.last_seen_at.desc())):
        snap = (db.query(models.AccountSnapshot)
                .filter(models.AccountSnapshot.kind == "master", models.AccountSnapshot.owner_id == current_user.id,
                        models.AccountSnapshot.login == a.master_login)
                .order_by(models.AccountSnapshot.hour.desc()).first())
        out.append({"master_login": a.master_login, "trade_mode": a.trade_mode, "server": a.server,
                    "company": a.company, "last_seen_at": a.last_seen_at,
                    "currency": snap.currency if snap else None, "balance": snap.balance if snap else None})
    return out

@app.put("/portfolios/{portfolio_id}/origin")
def update_portfolio_origin(portfolio_id: int, data: PortfolioOriginIn, current_user: models.User = Depends(get_current_user),
                            db: Session = Depends(get_db)):
    """The Master account the portfolio copies from (None: every account). The hub sends its clients only that
    account's positions; what they already got stays in the track record (portfolio_trades). An open position from
    an account left out would vanish from the clients' snapshot and close their copies, so it has to close first."""
    portfolio = own_portfolio(portfolio_id, current_user, db)
    if data.master_login is not None and db.query(models.MasterAccount).filter(
            models.MasterAccount.manager_id == current_user.id,
            models.MasterAccount.master_login == data.master_login).first() is None:
        raise HTTPException(status_code=422, detail="Nenhum Master seu se conectou com essa conta")
    if data.master_login is not None and data.master_login != portfolio.master_login:
        open_elsewhere = (db.query(models.MasterPosition.master_login)
                          .filter(models.MasterPosition.manager_id == current_user.id,
                                  models.MasterPosition.closed_at.is_(None),
                                  models.MasterPosition.master_login != data.master_login,
                                  models.MasterPosition.strategy_id.in_([s.id for s in portfolio.strategies] or [0]))
                          .first())
        if open_elsewhere is not None:
            raise HTTPException(status_code=409, detail=(
                f"A conta {open_elsewhere[0]} tem posições abertas deste portfólio. Trocar agora fecharia as cópias "
                "dos clientes: espere elas fecharem."))
    portfolio.master_login = data.master_login
    db.commit()
    notify_hub()
    marketplace.clear_cache()
    logger.info(f"Portfolio {portfolio.id}: copies from account {data.master_login}")
    return {"master_login": portfolio.master_login}

@app.put("/portfolios/{portfolio_id}/limits")
def update_client_limits(portfolio_id: int, data: clients.ClientLimits, current_user: models.User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    """What clients may set on this portfolio's licenses. Settings already saved keep working until changed."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolio = db.query(models.Portfolio).filter(models.Portfolio.id == portfolio_id,
                                                  models.Portfolio.user_id == current_user.id).first()
    if not portfolio: raise HTTPException(status_code=404)
    portfolio.client_limits = data.model_dump_json()
    db.commit()
    return clients.limits_of(portfolio).model_dump()

# --- Email: confirming the address and resetting the password (mailer.py) ---

class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=200)


@app.post("/email/verify")
def verify_email(data: TokenIn, request: Request, db: Session = Depends(get_db)):
    check_not_limited("token", request)
    now = datetime.datetime.utcnow()
    user = mailer.consume_token(db, "verify", data.token, now)
    if user is None:
        failure_limiter.fail(f"token:{client_ip(request)}")
        raise HTTPException(status_code=400, detail="Link inválido ou vencido. Peça um novo no painel.")
    user.email_verified_at = user.email_verified_at or now
    db.commit()
    return {"message": "Email confirmado"}

@app.post("/email/resend")
def resend_verification(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """A new confirmation link, at most a few per window (it goes to the account's own address)."""
    if current_user.email_verified_at is not None:
        return {"message": "Email já confirmado"}
    if not mailer.enabled():
        raise HTTPException(status_code=503, detail="O envio de emails não está configurado")
    if failure_limiter.blocked(f"resend:{current_user.id}"):
        raise HTTPException(status_code=429, detail="Aguarde alguns minutos para pedir outro link")
    failure_limiter.fail(f"resend:{current_user.id}")
    token = mailer.issue_token(db, current_user, "verify", datetime.datetime.utcnow())
    db.commit()
    # Sent now, not queued: the user is waiting on it, so a failure shows on screen instead of only in the log
    if mailer.send_verification(current_user, token, wait=True):
        raise HTTPException(status_code=502, detail="Não foi possível enviar o link agora. Tente de novo em alguns minutos.")
    return {"message": "Link enviado"}

@app.post("/password/forgot")
def forgot_password(data: ForgotIn, request: Request, db: Session = Depends(get_db)):
    """Sends a reset link if the account exists. The answer is the same either way, so it tells nobody which
    emails have accounts."""
    check_not_limited("forgot", request)
    failure_limiter.fail(f"forgot:{client_ip(request)}")  # Every request counts: each one may send an email
    if not mailer.enabled():
        raise HTTPException(status_code=503, detail="A recuperação de senha por email não está disponível. Fale com o suporte.")
    user = db.query(models.User).filter(func.lower(models.User.email) == data.email.strip().lower()).first()
    if user is not None and not is_blocked(user):
        token = mailer.issue_token(db, user, "reset", datetime.datetime.utcnow())
        db.commit()
        mailer.send_reset(user, token)
    return {"message": "Se houver uma conta com este email, o link chega em instantes"}

@app.post("/password/reset")
def reset_password(data: ResetIn, request: Request, db: Session = Depends(get_db)):
    """A new password from a reset link. It ends every open session of the account."""
    check_not_limited("token", request)
    if auth.validate_password(data.password):
        raise HTTPException(status_code=422, detail=f"A senha precisa ter de {auth.PASSWORD_MIN_LENGTH} a "
                                                    f"{auth.PASSWORD_MAX_BYTES} caracteres")
    now = datetime.datetime.utcnow()
    user = mailer.consume_token(db, "reset", data.token, now)
    if user is None:
        failure_limiter.fail(f"token:{client_ip(request)}")
        raise HTTPException(status_code=400, detail="Link inválido ou vencido. Peça um novo.")
    user.password_hash = auth.get_password_hash(data.password)
    user.password_changed_at = now
    user.email_verified_at = user.email_verified_at or now  # The link reached the address
    db.commit()
    logger.info(f"Password of user {user.id} reset by email link")
    return {"message": "Senha redefinida"}

# --- Marketplace (marketplace.py) ---

@app.get("/me")
def my_account(current_user: models.User = Depends(get_current_user)):
    return {"email": current_user.email, "name": current_user.name, "role": current_user.role, "bio": current_user.bio,
            "youtube_url": current_user.youtube_url, "instagram_url": current_user.instagram_url,
            "cpf": current_user.cpf, "broker": current_user.broker, "broker_other": current_user.broker_other,
            "advisor": current_user.advisor, "advisor_unknown": bool(current_user.advisor_unknown),
            "email_verified": current_user.email_verified_at is not None, "email_enabled": mailer.enabled(),
            "closure_requested_at": current_user.closure_requested_at,
            "phone": current_user.phone, "whatsapp_opt_in": current_user.whatsapp_opt_in_at is not None,
            "funnel_emails": current_user.funnel_stopped_at is None,
            "seller": marketplace.seller_own(current_user) if current_user.role == "MANAGER" else None}

@app.put("/me/profile")
def update_profile(data: marketplace.Profile, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """The name others see (a manager's also in the marketplace, with the bio)."""
    current_user.name = data.name.strip()
    if current_user.role == "MANAGER":
        current_user.bio = (data.bio or "").strip() or None
        current_user.youtube_url = data.youtube_url
        current_user.instagram_url = data.instagram_url
    db.commit()
    marketplace.clear_cache()
    return my_account(current_user)

class ContactIn(BaseModel):
    phone: Optional[str] = Field(default=None, max_length=30)
    whatsapp_opt_in: bool = False
    funnel_emails: bool = True  # The tips and news by email (funnel.py); the account's own emails always go

@app.put("/me/contact")
def update_contact(data: ContactIn, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The client's WhatsApp and what it agrees to receive: the consent is given and taken back here too."""
    client_only(current_user)
    try:
        phone = funnel.clean_phone(data.phone)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    now = datetime.datetime.utcnow()
    current_user.phone = phone
    if not (phone and data.whatsapp_opt_in):
        current_user.whatsapp_opt_in_at = None
    elif current_user.whatsapp_opt_in_at is None:
        current_user.whatsapp_opt_in_at = now
    current_user.funnel_stopped_at = None if data.funnel_emails else (current_user.funnel_stopped_at or now)
    db.commit()
    return my_account(current_user)

# --- Privacy (privacy.py): the holder's own data ---

# Exports per user per day: each one reads the whole history of the account
export_limiter = FailureLimiter(int(os.getenv("EXPORT_MAX_PER_DAY", "10")), 86400)
CLOSURE_DAYS = 15  # The answer the Privacy Policy promises (LGPD, art. 19)

@app.get("/me/export")
def export_my_data(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Everything the Mirror holds about the user, as a file (LGPD, art. 18, II and V)."""
    if export_limiter.blocked(f"export:{current_user.id}"):
        raise HTTPException(status_code=429, detail="Muitos pedidos hoje. Tente de novo amanhã")
    export_limiter.fail(f"export:{current_user.id}")
    data = privacy.export(db, current_user, datetime.datetime.utcnow())
    logger.info(f"User {current_user.id} exported their data")
    return JSONResponse(content=jsonable_encoder(data),
                        headers={"Content-Disposition": 'attachment; filename="meus-dados-trademetric-mirror.json"'})

@app.post("/me/closure-request")
def request_account_closure(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The holder asks to close the account and erase the data. A person does it (subscriptions may need a refund),
    within CLOSURE_DAYS; asking again changes nothing."""
    if current_user.role == "TDM_DEV": raise HTTPException(status_code=403)
    if current_user.closure_requested_at is None:
        current_user.closure_requested_at = datetime.datetime.utcnow()
        db.commit()
        logger.info(f"User {current_user.id} asked to close the account")
        mailer.send_closure_request(current_user, CLOSURE_DAYS)
    return {"closure_requested_at": current_user.closure_requested_at, "days": CLOSURE_DAYS}

@app.delete("/me/closure-request")
def withdraw_account_closure(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.closure_requested_at is not None:
        current_user.closure_requested_at = None
        db.commit()
        logger.info(f"User {current_user.id} withdrew the request to close the account")
    return {"closure_requested_at": None}

@app.get("/admin/closure-requests")
def list_closure_requests(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The accounts waiting to be closed, the oldest first, each with what is in the way."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    users = (db.query(models.User)
             .filter(models.User.closure_requested_at.isnot(None), models.User.closed_at.is_(None))
             .order_by(models.User.closure_requested_at).all())
    return [{"id": u.id, "email": u.email, "name": u.name, "role": u.role,
             "requested_at": u.closure_requested_at,
             "due_at": u.closure_requested_at + datetime.timedelta(days=CLOSURE_DAYS),
             "blockers": privacy.blockers(db, u)} for u in users]

@app.post("/admin/users/{user_id}/close")
def close_account(user_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Closes a client's account (privacy.close): access and credentials go now, the legal records after their time."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    user = db.get(models.User, user_id)
    if user is None: raise HTTPException(status_code=404)
    email, name = user.email, user.name
    try:
        counts = privacy.close(db, user, datetime.datetime.utcnow())
        db.commit()
    except privacy.CloseError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e))
    except payments.PaymentError as e:
        db.rollback()
        raise HTTPException(status_code=e.status, detail=str(e))
    logger.info(f"Account {user_id} closed by admin {current_user.id}: {counts}")
    notify_hub()
    mailer.send_account_closed(email, name)
    return {"closed": True, "removed": counts}

@app.put("/me/broker")
def update_broker(data: marketplace.BrokerIn, current_user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """The client's broker and advisor, asked when activating the copy."""
    client_only(current_user)
    marketplace.apply_broker(current_user, data)
    db.commit()
    return my_account(current_user)

@app.put("/me/seller")
def update_seller(data: marketplace.SellerIn, current_user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """Who sells the trader's portfolios: shown on each portfolio's page and in the checkout."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    try:
        document = auth.clean_document(data.document)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    name, credential = data.name.strip(), (data.credential or "").strip() or None
    # A check holds for one person and one credential: changing who or which sends it back to the admin
    changed = (name, document, credential) != (current_user.seller_name, current_user.seller_document,
                                               current_user.analyst_credential)
    current_user.seller_name = name
    current_user.seller_document = document
    current_user.seller_address = data.address.strip()
    current_user.seller_email = data.email.strip().lower()
    current_user.analyst_credential = credential
    to_check = False
    if credential is None:
        current_user.credential_status = None
    elif changed or current_user.credential_status is None:
        current_user.credential_status, to_check = "pending", True
    if credential is None or to_check:
        current_user.credential_checked_at = current_user.credential_checked_by = current_user.credential_note = None
    db.commit()
    marketplace.clear_cache()
    logger.info(f"Manager {current_user.id} updated the seller details (credential {current_user.credential_status})")
    if to_check:
        admins = [u.email for u in db.query(models.User).filter(models.User.role == "TDM_DEV", models.User.status == "active")]
        mailer.send_credential_to_check(admins, current_user)
    return my_account(current_user)

STRIPE_KEY_RE = re.compile(r"^(sk|rk)_(test|live)_[A-Za-z0-9]+$")
STRIPE_WEBHOOK_RE = re.compile(r"^whsec_[A-Za-z0-9]+$")

class ManagerStripeIn(BaseModel):
    secret_key: Optional[str] = Field(default=None, max_length=255)
    webhook_secret: Optional[str] = Field(default=None, max_length=255)

def manager_stripe_out(user: models.User) -> dict:
    return {
        "configured": payments.manager_configured(user),
        "has_secret_key": bool(user.stripe_secret_key_enc),
        "has_webhook_secret": bool(user.stripe_webhook_secret_enc),
        "key_hint": user.stripe_key_hint,
        "webhook_hint": user.stripe_webhook_hint,
        "webhook_url": f"{mailer.public_url()}/api/stripe/webhook/{user.stripe_webhook_token}" if user.stripe_webhook_token else None,
        "updated_at": user.stripe_updated_at,
        "encryption_ready": hosting.cipher() is not None,
    }

@app.get("/me/stripe")
def get_manager_stripe(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The manager's own Stripe credentials (masked hints) and dedicated webhook URL."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    if not current_user.stripe_webhook_token:
        current_user.stripe_webhook_token = secrets.token_urlsafe(24)
        db.commit()
    return manager_stripe_out(current_user)

@app.put("/me/stripe")
def update_manager_stripe(data: ManagerStripeIn, current_user: models.User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    """Saves the manager's Stripe secret key and/or webhook secret encrypted with HOSTING_SECRET."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    f = hosting.cipher()
    if f is None:
        raise HTTPException(status_code=503, detail="Criptografia não configurada no servidor (HOSTING_SECRET)")
    sk = (data.secret_key or "").strip() or None
    wh = (data.webhook_secret or "").strip() or None
    if sk is None and wh is None and not (current_user.stripe_secret_key_enc or current_user.stripe_webhook_secret_enc):
        raise HTTPException(status_code=422, detail="Informe a chave secreta ou o segredo do webhook da Stripe")
    if sk is not None:
        if not STRIPE_KEY_RE.match(sk):
            raise HTTPException(status_code=422, detail="A chave deve começar com sk_live_, sk_test_, rk_live_ ou rk_test_")
        try:
            payments.verify_api_key(sk)
        except payments.PaymentError as e:
            raise HTTPException(status_code=e.status, detail=str(e))
    if wh is not None and not STRIPE_WEBHOOK_RE.match(wh):
        raise HTTPException(status_code=422, detail="O segredo do webhook deve começar com whsec_")
    if not current_user.stripe_webhook_token:
        current_user.stripe_webhook_token = secrets.token_urlsafe(24)
    if sk is not None:
        current_user.stripe_secret_key_enc = hosting.encrypt(f, sk)
        current_user.stripe_key_hint = payments.mask_secret(sk)
    if wh is not None:
        current_user.stripe_webhook_secret_enc = hosting.encrypt(f, wh)
        current_user.stripe_webhook_hint = payments.mask_secret(wh)
    current_user.stripe_updated_at = datetime.datetime.utcnow()
    db.commit()
    marketplace.clear_cache()
    logger.info(f"Manager {current_user.id} updated Stripe credentials")
    return manager_stripe_out(current_user)

@app.delete("/me/stripe")
def delete_manager_stripe(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Clears the manager's saved Stripe credentials."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    current_user.stripe_secret_key_enc = None
    current_user.stripe_webhook_secret_enc = None
    current_user.stripe_key_hint = None
    current_user.stripe_webhook_hint = None
    current_user.stripe_updated_at = None
    db.commit()
    marketplace.clear_cache()
    logger.info(f"Manager {current_user.id} removed Stripe credentials")
    return manager_stripe_out(current_user)

@app.get("/admin/credentials")
def list_credentials(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The traders' analyst credentials, the ones to check first, with what the admin needs to find them on APIMEC's
    list."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    traders = (db.query(models.User)
               .filter(models.User.role == "MANAGER", models.User.analyst_credential.isnot(None)).all())
    order = {"pending": 0, "rejected": 1, "verified": 2}
    traders.sort(key=lambda u: (order.get(u.credential_status, 0), (u.seller_name or u.email).lower()))
    published = dict(db.query(models.Portfolio.user_id, func.count(models.Listing.id))
                     .join(models.Listing, models.Listing.portfolio_id == models.Portfolio.id)
                     .filter(models.Listing.status == "published").group_by(models.Portfolio.user_id).all())
    return {"list_url": marketplace.CREDENTIAL_LIST, "traders": [{
        "id": u.id, "email": u.email, "public_name": u.name, "seller_name": u.seller_name,
        "document": marketplace.format_document(u.seller_document) if u.seller_document else None,
        "credential": u.analyst_credential, "status": u.credential_status or "pending",
        "checked_at": u.credential_checked_at, "note": u.credential_note, "published": published.get(u.id, 0),
    } for u in traders]}

@app.post("/admin/users/{user_id}/credential")
def decide_credential(user_id: int, data: marketplace.CredentialDecision,
                      current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The admin found the trader on APIMEC's list, or did not. Refusing (or revoking) takes its portfolios out of
    the vitrine, as unpublishing does: licenses already sold keep working."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    user = db.get(models.User, user_id)
    if user is None or user.role != "MANAGER" or not user.analyst_credential:
        raise HTTPException(status_code=404, detail="Trader sem credenciamento informado")
    note = (data.note or "").strip() or None
    if not data.verified and not note:
        raise HTTPException(status_code=422, detail="Diga o motivo: o trader recebe por email")
    now = datetime.datetime.utcnow()
    user.credential_status = "verified" if data.verified else "rejected"
    user.credential_checked_at, user.credential_checked_by, user.credential_note = now, current_user.id, note
    withdrawn = 0
    if not data.verified:
        for listing in (db.query(models.Listing).join(models.Portfolio, models.Listing.portfolio_id == models.Portfolio.id)
                        .filter(models.Portfolio.user_id == user.id, models.Listing.status == "published")):
            listing.status, withdrawn = "draft", withdrawn + 1
    db.commit()
    marketplace.clear_cache()
    logger.info(f"Credential of manager {user.id} {user.credential_status} by admin {current_user.id}"
                f"{f'; {withdrawn} listing(s) withdrawn' if withdrawn else ''}")
    mailer.send_credential_decision(user)
    return {"status": user.credential_status, "checked_at": now, "note": note, "withdrawn": withdrawn}

def published_listing(slug: str, db: Session) -> models.Listing:
    listing = db.query(models.Listing).filter(models.Listing.slug == slug, models.Listing.status == "published").first()
    if listing is None: raise HTTPException(status_code=404, detail="Portfólio não encontrado")
    return listing

@app.get("/api/marketplace")  # /marketplace itself is the dashboard's page
def list_marketplace(db: Session = Depends(get_db)):
    """Published listings with the headline numbers of the last 90 days. Public."""
    now = datetime.datetime.utcnow()
    listings = db.query(models.Listing).filter(models.Listing.status == "published").order_by(models.Listing.published_at).all()
    return [marketplace.public_listing(db, l, now) for l in listings]

@app.get("/api/marketplace/{slug}")
def get_marketplace_listing(slug: str, db: Session = Depends(get_db)):
    """The listing, and what hosting costs when it allows hosting: the client sees the whole price before paying."""
    listing = published_listing(slug, db)
    out = marketplace.public_listing(db, listing, datetime.datetime.utcnow())
    hosts = listing.hosting_allowed and hosting.cipher() is not None
    out["hosting_room"] = hosts and hosting.room(db, datetime.datetime.utcnow()) > 0  # Full: not offered for now
    out["hosting_price"] = payments.hosting_terms() if out["hosting_room"] else None
    out["has_promo"] = promos.has_usable(db, listing, datetime.datetime.utcnow())
    out["seller"] = marketplace.seller_public(listing.portfolio.owner if listing.portfolio else None)
    return out

def public_days(days: int) -> int:
    return min((d for d in (30, 90, 180, 365, 3650) if d >= days), default=3650)  # A few periods, so the cache holds

@app.get("/api/marketplace/{slug}/performance")
def get_marketplace_performance(slug: str, days: int = marketplace.PUBLIC_DAYS, db: Session = Depends(get_db)):
    return marketplace.public_performance(db, published_listing(slug, db), public_days(days), datetime.datetime.utcnow())

@app.get("/api/marketplace/{slug}/backtest")
def get_marketplace_backtest(slug: str, days: int = marketplace.PUBLIC_DAYS, db: Session = Depends(get_db)):
    """The backtest the manager declared on the Trademetric Dash and the live result in its Monte Carlo cone, when
    the manager chose to show it (backtest.py)."""
    return marketplace.public_backtest(db, published_listing(slug, db), public_days(days), datetime.datetime.utcnow())

@app.get("/api/marketplace/{slug}/followers")
def get_marketplace_followers(slug: str, days: int = marketplace.PUBLIC_DAYS, db: Session = Depends(get_db)):
    """How the followers copied the portfolio (followers.py), once there are enough of them to show."""
    return marketplace.public_followers(db, published_listing(slug, db), public_days(days), datetime.datetime.utcnow())

@app.get("/api/marketplace/{slug}/simulation")
def get_marketplace_simulation(slug: str, days: int = marketplace.SIMULATION_DAYS, db: Session = Depends(get_db)):
    """Per-contract track record and dynamic plan steps for the checkout contract simulator."""
    return marketplace.public_simulation(db, published_listing(slug, db), public_days(days), datetime.datetime.utcnow())

# --- The Ambiente de Testes (simulator.py): the client's Conta Simulação ---

@app.get("/api/marketplace/{slug}/replay")
def get_marketplace_replay(slug: str, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The last month of the portfolio's history, trade by trade, for the replay that opens the Ambiente de Testes. Only
    for a registered client who has this portfolio in a Conta Simulação: the trades are not public."""
    client_only(current_user)
    listing = published_listing(slug, db)
    if not simulator.has_portfolio(db, current_user, listing):
        raise HTTPException(status_code=403, detail="Comece o Ambiente de Testes deste portfólio para ver as operações")
    return simulator.replay(db, listing, datetime.datetime.utcnow())

def simulator_call(fn, *args):
    try:
        return fn(*args)
    except simulator.SimulatorError as e:
        raise HTTPException(status_code=e.status, detail=str(e))

@app.post("/api/simulator")
def start_simulation(data: simulator.StartIn, current_user: models.User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    """Begins the client's Conta Simulação on a portfolio: one per portfolio, one running at a time."""
    client_only(current_user)
    try:
        cpf = auth.clean_cpf(data.cpf)
        phone = funnel.clean_phone(data.phone)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    listing = published_listing(data.slug, db)
    now = datetime.datetime.utcnow()
    try:
        sim = simulator.start(db, current_user, listing, data, cpf, phone, now)
        db.commit()
    except simulator.SimulatorError as e:
        db.rollback()
        raise HTTPException(status_code=e.status, detail=str(e))
    except IntegrityError:  # The same client twice at once, or a CPF taken meanwhile
        db.rollback()
        raise HTTPException(status_code=409, detail="Não foi possível começar: tente de novo")
    logger.info(f"Client {current_user.id} began a simulation of listing {listing.id}")
    return simulator.view(db, sim, now)

@app.get("/api/simulator")
def list_simulations(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    client_only(current_user)
    return simulator.mine(db, current_user, datetime.datetime.utcnow())

@app.get("/api/simulator/{simulation_id}")
def get_simulation(simulation_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The simulation as it stands. Reading it is a visit: the streak and the badges that come from looking move."""
    client_only(current_user)
    sim = simulator_call(simulator.own, db, current_user, simulation_id)
    now = datetime.datetime.utcnow()
    out = simulator.view(db, sim, now, visit=True)
    db.commit()
    return out

@app.post("/api/simulator/{simulation_id}/replay-done")
def simulation_replay_done(simulation_id: int, current_user: models.User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    client_only(current_user)
    sim = simulator_call(simulator.own, db, current_user, simulation_id)
    simulator.mark_replay(db, sim, datetime.datetime.utcnow())
    db.commit()
    return {"ok": True}

@app.post("/api/simulator/{simulation_id}/trade-seen")
def simulation_trade_seen(simulation_id: int, data: simulator.TradeSeen, current_user: models.User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    """The client opened a trade's details (the Raio-X badge)."""
    client_only(current_user)
    sim = simulator_call(simulator.own, db, current_user, simulation_id)
    simulator_call(simulator.mark_trade_seen, db, sim, data.trade_id, datetime.datetime.utcnow())
    db.commit()
    return {"ok": True}

# Requests per client per day: each one emails the manager, and cancelling frees the pending slot again
subscribe_limiter = FailureLimiter(int(os.getenv("SUBSCRIBE_MAX_PER_DAY", "20")), 86400)

@app.post("/api/marketplace/{slug}/subscribe")
def subscribe(slug: str, data: marketplace.SubscriptionIn, current_user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    """A client asks for a listing. The manager approves it once paid, or Stripe's payment does when the listing is
    paid online: the client then opens /me/subscriptions/{id}/checkout. The MT5 account is optional: without it, the
    client connects it on the license afterwards, so buying never waits on looking the number up. Nor on the email
    link: that is asked when connecting the account, before anything copies."""
    client_only(current_user)
    listing = published_listing(slug, db)
    if not data.risk_ack:
        raise HTTPException(status_code=422, detail="Confirme que entende os riscos da cópia para continuar")
    now = datetime.datetime.utcnow()
    plan = None
    if marketplace.pay_online(listing):
        plan = next((p for p in marketplace.active_plans(listing) if p.id == data.plan_id), None)
        if plan is None: raise HTTPException(status_code=422, detail="Escolha um dos planos do portfólio")
    marketplace.apply_broker(current_user, data)
    pending = db.query(models.Subscription).filter(models.Subscription.client_user_id == current_user.id,
                                                   models.Subscription.status == "pending")
    same = pending.filter(models.Subscription.listing_id == listing.id,
                          models.Subscription.mt5_login == data.mt5_login).first()
    quantity = marketplace.quantity_for(plan, data.quantity)
    if same is not None and plan is not None:
        same.plan, same.quantity = plan, quantity  # Back from an abandoned Checkout: pay that one, maybe on another plan
        same.wants_hosting = bool(data.wants_hosting)
        same.risk_ack_at = now
        marketplace.convert_leads(db, current_user.email, listing.id, now)
        db.commit()
        return marketplace.subscription_out(same, for_manager=False)
    if same is not None:
        raise HTTPException(status_code=409, detail="Já existe um pedido desta conta esperando resposta")
    if pending.count() >= marketplace.MAX_PENDING_PER_CLIENT:
        raise HTTPException(status_code=429, detail="Você tem pedidos demais esperando resposta")
    existing = None if data.mt5_login is None else db.query(models.License).filter(
        models.License.portfolio_id == listing.portfolio_id, models.License.client_mt5_login == data.mt5_login).first()
    if existing is not None and existing.client_user_id not in (None, current_user.id):
        raise HTTPException(status_code=409, detail="Esta conta MT5 já tem licença deste portfólio em outro cadastro")
    refuse_master_account(db, data.mt5_login)
    if subscribe_limiter.blocked(f"subscribe:{current_user.id}"):
        raise HTTPException(status_code=429, detail="Pedidos demais hoje. Tente de novo amanhã ou fale com o trader")
    subscribe_limiter.fail(f"subscribe:{current_user.id}")
    sub = models.Subscription(listing_id=listing.id, client_user_id=current_user.id, mt5_login=data.mt5_login,
                              kind="renewal" if existing is not None else "new", plan=plan, quantity=quantity,
                              wants_hosting=bool(data.wants_hosting), risk_ack_at=now,
                              note=(data.note or "").strip() or None, created_at=now)
    db.add(sub)
    marketplace.convert_leads(db, current_user.email, listing.id, now)
    db.commit()
    db.refresh(sub)
    logger.info(f"Subscription {sub.id}: client {current_user.id} asked for listing {listing.id}")
    if listing.portfolio and listing.portfolio.owner and not marketplace.pay_online(listing):
        mailer.send_new_subscription(listing.portfolio.owner, sub)
    return marketplace.subscription_out(sub, for_manager=False)

# Emails a network may hand in per hour: each one can get two emails, so it must not become a way to spam others
lead_limiter = FailureLimiter(int(os.getenv("LEADS_MAX_PER_HOUR", "20")), 3600)

@app.post("/api/marketplace/{slug}/lead")
def checkout_lead(slug: str, data: marketplace.LeadIn, request: Request, db: Session = Depends(get_db)):
    """The email the checkout asks right after the simulator. Public: the visitor has no account yet."""
    ip = client_ip(request)
    if lead_limiter.blocked(f"lead:{ip}"):
        raise HTTPException(status_code=429, detail="Muitas tentativas a partir desta rede. Aguarde alguns minutos.")
    email = data.email.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise HTTPException(status_code=422, detail="Email inválido")
    listing = published_listing(slug, db)
    lead_limiter.fail(f"lead:{ip}")
    try:
        leads.record(db, listing, email, data.lots, data.wants_hosting, data.step, datetime.datetime.utcnow())
        db.commit()
    except IntegrityError:  # The same email twice at once: the other request saved it
        db.rollback()
    return {"ok": True}

class LeadStopIn(BaseModel):
    token: str = Field(min_length=10, max_length=64)

@app.post("/leads/stop")
def stop_lead_emails(data: LeadStopIn, request: Request, db: Session = Depends(get_db)):
    """The link at the end of a checkout reminder."""
    check_not_limited("token", request)
    now = datetime.datetime.utcnow()
    if not (funnel.stop(db, data.token, now) or leads.stop(db, data.token, now)):
        failure_limiter.fail(f"token:{client_ip(request)}")
        raise HTTPException(status_code=404, detail="Link inválido")
    db.commit()
    return {"message": "Pronto: você não recebe mais estes emails"}

# --- The sales funnel, for n8n (funnel.py) ---

def funnel_caller(request: Request, x_funnel_key: Optional[str] = Header(default=None)):
    """n8n, with FUNNEL_API_KEY. Without the variable the routes do not exist; a wrong key counts as a failure."""
    if funnel.api_key() is None:
        raise HTTPException(status_code=404)
    check_not_limited("funnel", request)
    if not funnel.key_ok(x_funnel_key):
        failure_limiter.fail(f"funnel:{client_ip(request)}")
        raise HTTPException(status_code=401)

class FunnelEmailIn(BaseModel):
    user_id: int
    subject: str = Field(min_length=1, max_length=150, pattern=hosting.ONE_LINE)
    body: str = Field(min_length=1, max_length=8000)

class FunnelAlertIn(BaseModel):
    subject: str = Field(min_length=1, max_length=150, pattern=hosting.ONE_LINE)
    body: str = Field(min_length=1, max_length=8000)

class FunnelOptoutIn(BaseModel):
    phone: str = Field(min_length=8, max_length=30)

@app.get("/integrations/funnel/users", dependencies=[Depends(funnel_caller)])
def funnel_users(days: int = 30, db: Session = Depends(get_db)):
    """Where each recent client is in the funnel."""
    return {"now": datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
            "users": funnel.snapshot(db, datetime.datetime.utcnow(), days)}

@app.get("/integrations/funnel/simulations/daily", dependencies=[Depends(funnel_caller)])
def funnel_simulations_daily(db: Session = Depends(get_db)):
    """The Ambiente de Testes of clients who agreed to WhatsApp that had trades closed today: the day's closing message."""
    return {"simulations": simulator.daily(db, datetime.datetime.utcnow())}

@app.post("/integrations/funnel/email", dependencies=[Depends(funnel_caller)])
def funnel_email(data: FunnelEmailIn, db: Session = Depends(get_db)):
    """One funnel email, sent by the Mirror with the link that stops them."""
    sent, reason = funnel.send_email(db, data.user_id, data.subject, data.body)
    if sent:
        logger.info(f"Funnel email '{data.subject}' queued to client {data.user_id}")
    return {"sent": sent, "reason": reason}

@app.post("/integrations/funnel/alert", dependencies=[Depends(funnel_caller)])
def funnel_alert(data: FunnelAlertIn, db: Session = Depends(get_db)):
    """An alert to the Trademetric team, e.g. a WhatsApp lead who asked for a person."""
    count = funnel.alert_team(db, data.subject, data.body)
    logger.info(f"Funnel alert '{data.subject}' sent to {count} team account(s)")
    return {"sent": count}

@app.get("/integrations/funnel/contact", dependencies=[Depends(funnel_caller)])
def funnel_contact(phone: str = Query(min_length=8, max_length=30), db: Session = Depends(get_db)):
    """Who is writing on WhatsApp: their Mirror account, if any, for the attendant."""
    return {"account": funnel.contact(db, phone, datetime.datetime.utcnow())}

@app.get("/integrations/funnel/knowledge", dependencies=[Depends(funnel_caller)])
def funnel_knowledge(db: Session = Depends(get_db)):
    """The official FAQ and the portfolios on sale, for the WhatsApp attendant."""
    return funnel.knowledge(db)

@app.post("/integrations/funnel/whatsapp-optout", dependencies=[Depends(funnel_caller)])
def funnel_whatsapp_optout(data: FunnelOptoutIn, db: Session = Depends(get_db)):
    """Whoever answered SAIR on WhatsApp."""
    count = funnel.whatsapp_optout(db, data.phone, datetime.datetime.utcnow())
    db.commit()
    return {"accounts": count}

@app.post("/api/marketplace/{slug}/redeem")
def redeem_promo(slug: str, data: promos.RedeemIn, request: Request, current_user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """A launch code: the portfolio free for its days, once per client. The license comes without an account, and
    the days start when the client connects one (connect_account)."""
    client_only(current_user)
    check_not_limited("promo", request)
    listing = published_listing(slug, db)
    if not data.risk_ack:
        raise HTTPException(status_code=422, detail="Confirme que entende os riscos da cópia para continuar")
    if mailer.enabled() and current_user.email_verified_at is None:  # A throwaway address must not use a campaign up
        raise HTTPException(status_code=403, detail="Confirme seu email para usar o código: o link está na sua caixa de entrada")
    now = datetime.datetime.utcnow()
    try:
        lic = promos.redeem(db, listing, current_user, data.code, now, risk_ack_at=now)
        marketplace.convert_leads(db, current_user.email, listing.id, now)
        db.commit()
    except promos.PromoError as e:
        db.rollback()
        if e.status == 404:
            failure_limiter.fail(f"promo:{client_ip(request)}")
        raise HTTPException(status_code=e.status, detail=str(e))
    except IntegrityError:  # The same client twice at once: the other one got it
        db.rollback()
        raise HTTPException(status_code=409, detail="Você já usou um código deste portfólio")
    db.refresh(lic)
    logger.info(f"License {lic.id}: client {current_user.id} used a launch code of listing {listing.id}")
    return my_license_view(lic, db)

class RenewIn(BaseModel):
    plan_id: Optional[int] = None  # Default: the plan the license had, if it is still sold
    quantity: Optional[int] = Field(default=None, ge=1, le=marketplace.MAX_CONTRACTS)  # Default: the license's units

@app.post("/me/licenses/{license_id}/renew")
def renew_my_license(license_id: int, data: Optional[RenewIn] = None, current_user: models.User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    """A renewal request for the portfolio's listing: approving it, or paying it in Stripe, extends the license."""
    lic = own_license(license_id, current_user, db)
    listing = db.query(models.Listing).filter(models.Listing.portfolio_id == lic.portfolio_id,
                                              models.Listing.status == "published").first()
    if listing is None:
        raise HTTPException(status_code=409, detail="Este portfólio não está à venda no site: renove com quem vendeu a licença")
    account_required(lic)
    paid = stripe_subscriptions([lic.id], db).get(lic.id)
    if paid is not None and paid.stripe_status in payments.RENEWING:
        raise HTTPException(status_code=409, detail="Esta licença já renova sozinha pelo cartão")
    plan_id = data.plan_id if data and data.plan_id else (paid.plan_id if paid else None)
    plans = marketplace.active_plans(listing)
    if plan_id is None and len(plans) == 1:  # A license from a launch code had no plan: the only one there is
        plan_id = plans[0].id
    plan = next((p for p in plans if p.id == plan_id), None)
    quantity = data.quantity if data and data.quantity else None
    if quantity is None and plan is not None and plan.per_contract:  # The units the license copies now
        quantity = max(1, round(lic.copy_scale or 1))
    # The same copy going on, not a new decision to copy: the checkout asked about the risk when it began
    return subscribe(listing.slug, marketplace.SubscriptionIn(mt5_login=lic.client_mt5_login, plan_id=plan_id,
                                                              quantity=min(quantity or 1, marketplace.MAX_CONTRACTS),
                                                              risk_ack=True),
                     current_user, db)

@app.post("/me/subscriptions/{subscription_id}/checkout")
def open_checkout(subscription_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Stripe's payment page for a pending request of a listing paid online. A new one each call: the previous
    Checkout is closed, so one request is never paid twice."""
    client_only(current_user)
    sub = db.get(models.Subscription, subscription_id)
    if sub is None or sub.client_user_id != current_user.id: raise HTTPException(status_code=404)
    if sub.status != "pending": raise HTTPException(status_code=409, detail="Este pedido já foi respondido")
    if sub.listing.status != "published" or not marketplace.pay_online(sub.listing):
        raise HTTPException(status_code=409, detail="Este portfólio não aceita pagamento online. Fale com o trader")
    if sub.plan is None or sub.plan.archived or sub.plan.listing_id != sub.listing_id:
        raise HTTPException(status_code=409, detail="Este plano não é mais vendido. Assine de novo pela página do portfólio")
    try:
        url = payments.checkout(db, sub, datetime.datetime.utcnow())
    except payments.PaymentError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    db.commit()
    return {"url": url}

@app.post("/me/billing/portal")
def open_billing_portal(current_user: models.User = Depends(get_current_user)):
    """Stripe's page where the client changes the card and sees the invoices."""
    client_only(current_user)
    if not payments.enabled(): raise HTTPException(status_code=409, detail="Pagamento online indisponível")
    try:
        return {"url": payments.portal(current_user)}
    except payments.PaymentError as e:
        raise HTTPException(status_code=e.status, detail=str(e))

@app.post("/me/subscriptions/{subscription_id}/portal")
def open_subscription_portal(subscription_id: int, current_user: models.User = Depends(get_current_user),
                             db: Session = Depends(get_db)):
    """Stripe's billing portal for a specific subscription (points to the trader's or platform's Stripe)."""
    client_only(current_user)
    sub = db.get(models.Subscription, subscription_id)
    if sub is None or sub.client_user_id != current_user.id: raise HTTPException(status_code=404)
    if sub.stripe_subscription_id is None or not payments.subscription_enabled(sub, db):
        raise HTTPException(status_code=409, detail="Esta assinatura não está ativa na Stripe")
    try:
        return {"url": payments.subscription_portal(db, sub)}
    except payments.PaymentError as e:
        raise HTTPException(status_code=e.status, detail=str(e))

def paid_subscription(subscription_id: int, user: models.User, db: Session) -> models.Subscription:
    """The client's own subscription paid in Stripe and still alive there."""
    client_only(user)
    sub = db.get(models.Subscription, subscription_id)
    if sub is None or sub.client_user_id != user.id: raise HTTPException(status_code=404)
    if sub.stripe_subscription_id is None or not payments.subscription_enabled(sub, db) or sub.stripe_status not in payments.RENEWING:
        raise HTTPException(status_code=409, detail="Esta assinatura não está ativa na Stripe")
    return sub

class PlanChange(BaseModel):
    plan_id: int
    quantity: Optional[int] = Field(default=None, ge=1, le=marketplace.MAX_CONTRACTS)  # Of a per-unit plan

@app.post("/me/subscriptions/{subscription_id}/plan")
def change_my_plan(subscription_id: int, data: PlanChange, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Another plan of the same listing, or another number of units of a per-unit one. More is charged now,
    prorated, and the license follows once Stripe takes it; fewer units start with the next renewal."""
    sub = paid_subscription(subscription_id, current_user, db)
    plan = next((p for p in marketplace.active_plans(sub.listing) if p.id == data.plan_id), None)
    if plan is None: raise HTTPException(status_code=422, detail="Escolha um dos planos do portfólio")
    quantity = marketplace.quantity_for(plan, data.quantity if data.quantity else
                                        (sub.quantity if plan.id == sub.plan_id else None))
    if plan.id == sub.plan_id and quantity == (sub.pending_quantity or sub.quantity or 1):
        raise HTTPException(status_code=409, detail="Este já é o seu plano")
    if sub.stripe_status == "past_due":
        raise HTTPException(status_code=409, detail="A última cobrança falhou: atualize o cartão em Minhas assinaturas antes de trocar de plano")
    try:
        payments.change_plan(db, sub, plan, quantity, datetime.datetime.utcnow())
    except payments.PaymentError as e:
        db.commit()  # What Stripe did say is kept
        raise HTTPException(status_code=e.status, detail=str(e))
    db.commit()
    logger.info(f"Subscription {sub.id}: client {current_user.id} moved to plan {sub.plan_id} x{quantity}")
    notify_hub()
    return marketplace.subscription_out(sub, for_manager=False)

@app.post("/me/subscriptions/{subscription_id}/renewal")
def set_my_renewal(subscription_id: int, data: RenewalChange, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Cancels the renewal (the license stays valid until the paid period ends) or resumes it."""
    sub = paid_subscription(subscription_id, current_user, db)
    try:
        payments.set_renewal(db, sub, data.renew, datetime.datetime.utcnow())
    except payments.PaymentError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    db.commit()
    logger.info(f"Subscription {sub.id}: client {current_user.id} set renewal to {data.renew}")
    return marketplace.subscription_out(sub, for_manager=False)

async def raw_body(request: Request) -> bytes:
    return await request.body()  # The signature covers the exact bytes Stripe sent

def _finish_webhook_event(sub: Optional[models.Subscription], approved: bool, db: Session):
    db.commit()
    if sub is not None and sub.license_id is not None:
        notify_hub()
    if approved:
        mailer.send_decision(sub)
        if sub.listing.portfolio and sub.listing.portfolio.owner:
            mailer.send_sale(sub.listing.portfolio.owner, sub)

@app.post("/api/stripe/webhook")
def stripe_webhook(request: Request, payload: bytes = Depends(raw_body), db: Session = Depends(get_db)):
    """Stripe's events (payments.handle). An error answers 5xx, and Stripe sends the event again later."""
    if not payments.enabled() or not os.getenv("STRIPE_WEBHOOK_SECRET"):
        raise HTTPException(status_code=503, detail="Stripe not configured")
    try:
        sub, approved = payments.handle(db, payload, request.headers.get("stripe-signature", ""), datetime.datetime.utcnow())
    except payments.stripe.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Bad signature")
    _finish_webhook_event(sub, approved, db)
    return {"ok": True}

@app.post("/api/stripe/webhook/{webhook_token}")
def manager_stripe_webhook(webhook_token: str, request: Request, payload: bytes = Depends(raw_body),
                           db: Session = Depends(get_db)):
    """Stripe events for a manager's own Stripe account, verified with that manager's webhook secret."""
    manager = db.query(models.User).filter(models.User.stripe_webhook_token == webhook_token,
                                           models.User.role == "MANAGER").first()
    if manager is None:
        raise HTTPException(status_code=404)
    if not payments.manager_configured(manager) or hosting.cipher() is None:
        raise HTTPException(status_code=503, detail="Stripe not configured")
    try:
        sk = payments._decrypt(manager.stripe_secret_key_enc)
        wh = payments._decrypt(manager.stripe_webhook_secret_enc)
    except payments.PaymentError as e:
        raise HTTPException(status_code=503, detail=str(e))
    try:
        sub, approved = payments.handle(db, payload, request.headers.get("stripe-signature", ""),
                                        datetime.datetime.utcnow(), webhook_secret=wh,
                                        client=payments._client_for_key(sk), owner_user_id=manager.id)
    except payments.stripe.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Bad signature")
    _finish_webhook_event(sub, approved, db)
    return {"ok": True}

@app.get("/me/subscriptions")
def list_my_subscriptions(status_filter: Optional[str] = None, current_user: models.User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    """A client's own requests, or the requests for a manager's listings."""
    q = db.query(models.Subscription).join(models.Listing)
    if current_user.role == "CLIENT":
        q = q.filter(models.Subscription.client_user_id == current_user.id)
    elif current_user.role == "MANAGER":
        q = q.join(models.Portfolio, models.Portfolio.id == models.Listing.portfolio_id).filter(
            models.Portfolio.user_id == current_user.id)
    else:
        raise HTTPException(status_code=403)
    if status_filter:
        q = q.filter(models.Subscription.status == status_filter)
    rows = q.order_by(models.Subscription.created_at.desc()).limit(500).all()
    return [marketplace.subscription_out(s, for_manager=current_user.role == "MANAGER") for s in rows]

def managed_subscription(subscription_id: int, user: models.User, db: Session) -> models.Subscription:
    if user.role != "MANAGER": raise HTTPException(status_code=403)
    sub = db.get(models.Subscription, subscription_id)
    if sub is None or sub.listing.portfolio is None or sub.listing.portfolio.user_id != user.id:
        raise HTTPException(status_code=404)
    if sub.status != "pending":
        raise HTTPException(status_code=409, detail="Este pedido já foi respondido")
    return sub

@app.post("/subscriptions/{subscription_id}/approve")
def approve_subscription(subscription_id: int, decision: marketplace.Decision,
                         current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Creates the license for the client's account (or extends it), already linked to the client."""
    sub = managed_subscription(subscription_id, current_user, db)
    lic = marketplace.approve(db, sub, decision, datetime.datetime.utcnow())
    payments.expire_checkout(sub, db=db)  # Approved by hand: its Stripe Checkout must not charge it too
    db.commit()
    logger.info(f"Subscription {sub.id} approved by manager {current_user.id}: license {lic.id} until {lic.expires_at}")
    notify_hub()
    mailer.send_decision(sub)
    return marketplace.subscription_out(sub, for_manager=True)

@app.post("/subscriptions/{subscription_id}/reject")
def reject_subscription(subscription_id: int, decision: marketplace.Decision,
                        current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = managed_subscription(subscription_id, current_user, db)
    sub.status, sub.decided_at = "rejected", datetime.datetime.utcnow()
    sub.decision_note = (decision.note or "").strip() or None
    payments.expire_checkout(sub, db=db)
    db.commit()
    mailer.send_decision(sub)
    return marketplace.subscription_out(sub, for_manager=True)

@app.post("/me/subscriptions/{subscription_id}/cancel")
def cancel_my_subscription(subscription_id: int, current_user: models.User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    client_only(current_user)
    sub = db.get(models.Subscription, subscription_id)
    if sub is None or sub.client_user_id != current_user.id: raise HTTPException(status_code=404)
    if sub.status != "pending": raise HTTPException(status_code=409, detail="Este pedido já foi respondido")
    sub.status, sub.decided_at = "cancelled", datetime.datetime.utcnow()
    payments.expire_checkout(sub, db=db)
    db.commit()
    return marketplace.subscription_out(sub, for_manager=False)

def owned_portfolio(portfolio_id: int, user: models.User, db: Session) -> models.Portfolio:
    if user.role != "MANAGER": raise HTTPException(status_code=403)
    portfolio = db.query(models.Portfolio).filter(models.Portfolio.id == portfolio_id, models.Portfolio.user_id == user.id).first()
    if not portfolio: raise HTTPException(status_code=404)
    return portfolio

@app.get("/me/listings")
def list_my_listings(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Every portfolio of the manager, with its listing if it has one."""
    if current_user.role != "MANAGER": raise HTTPException(status_code=403)
    listings = {l.portfolio_id: l for l in db.query(models.Listing).join(models.Portfolio)
                .filter(models.Portfolio.user_id == current_user.id)}
    return [{"portfolio": {"id": p.id, "name": p.name, "strategies": len(p.strategies)},
             "listing": marketplace.listing_out(listings[p.id]) if p.id in listings else None}
            for p in current_user.portfolios]

@app.put("/portfolios/{portfolio_id}/listing")
def save_listing(portfolio_id: int, data: marketplace.ListingIn, current_user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Creates the portfolio's listing as a draft, or edits it (published edits show at once)."""
    portfolio = owned_portfolio(portfolio_id, current_user, db)
    now = datetime.datetime.utcnow()
    listing = db.query(models.Listing).filter(models.Listing.portfolio_id == portfolio.id).first()
    if listing is None:
        listing = models.Listing(portfolio_id=portfolio.id, status="draft")
        db.add(listing)
    slug = marketplace.unique_slug(db, data.slug or marketplace.slugify(data.title), listing.id)
    marketplace.apply(listing, data, slug, now)
    db.flush()
    try:
        payments.save_plans(db, listing, data.plans)  # The plans' price, currency and period come from Stripe
    except payments.PaymentError as e:
        db.rollback()
        raise HTTPException(status_code=e.status, detail=str(e))
    db.commit()
    db.refresh(listing)
    marketplace.clear_cache()
    return marketplace.listing_out(listing)

@app.post("/portfolios/{portfolio_id}/listing/publish")
def publish_listing(portfolio_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    portfolio = owned_portfolio(portfolio_id, current_user, db)
    listing = db.query(models.Listing).filter(models.Listing.portfolio_id == portfolio.id).first()
    if listing is None: raise HTTPException(status_code=404, detail="Crie o anúncio antes de publicar")
    if listing.status == "suspended":
        raise HTTPException(status_code=409, detail="Anúncio suspenso pela administração: " + (listing.suspended_reason or "fale com o suporte"))
    if not portfolio.strategies:
        raise HTTPException(status_code=409, detail="Vincule ao menos uma estratégia ao portfólio antes de publicar")
    if not current_user.name:
        raise HTTPException(status_code=409, detail="Preencha seu nome público no perfil antes de publicar")
    if not marketplace.seller_complete(current_user):  # The buyer has to see who sells (Decreto 7.962/2013)
        raise HTTPException(status_code=409, detail="Preencha os dados do vendedor na Vitrine antes de publicar")
    blocker = marketplace.credential_blocker(current_user)  # Only credentialed traders are copied (Ofício 3/2025)
    if blocker:
        raise HTTPException(status_code=409, detail=blocker)
    listing.status = "published"
    listing.published_at = listing.published_at or datetime.datetime.utcnow()
    db.commit()
    marketplace.clear_cache()
    logger.info(f"Listing {listing.id} published by manager {current_user.id}")
    return marketplace.listing_out(listing)

@app.post("/portfolios/{portfolio_id}/listing/unpublish")
def unpublish_listing(portfolio_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Leaves the marketplace; licenses already sold keep working."""
    portfolio = owned_portfolio(portfolio_id, current_user, db)
    listing = db.query(models.Listing).filter(models.Listing.portfolio_id == portfolio.id).first()
    if listing is None: raise HTTPException(status_code=404)
    if listing.status == "published":
        listing.status = "draft"
        db.commit()
        marketplace.clear_cache()
    return marketplace.listing_out(listing)

# --- Launch codes (promos.py) ---

def owned_listing(portfolio_id: int, user: models.User, db: Session) -> models.Listing:
    portfolio = owned_portfolio(portfolio_id, user, db)
    listing = db.query(models.Listing).filter(models.Listing.portfolio_id == portfolio.id).first()
    if listing is None: raise HTTPException(status_code=404, detail="Crie o anúncio do portfólio antes")
    return listing

def owned_promo(portfolio_id: int, promo_id: int, user: models.User, db: Session) -> models.PromoCode:
    listing = owned_listing(portfolio_id, user, db)
    promo = db.get(models.PromoCode, promo_id)
    if promo is None or promo.listing_id != listing.id: raise HTTPException(status_code=404)
    return promo

@app.get("/portfolios/{portfolio_id}/listing/promos")
def list_promos(portfolio_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The listing's launch codes, with how many clients used, connected and subscribed with each."""
    return promos.codes_view(db, owned_listing(portfolio_id, current_user, db), datetime.datetime.utcnow())

@app.post("/portfolios/{portfolio_id}/listing/promos")
def create_promo(portfolio_id: int, data: promos.PromoIn, current_user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """A new code, typed by the manager or generated. A draft listing may have them: they work once it is published."""
    listing = owned_listing(portfolio_id, current_user, db)
    now = datetime.datetime.utcnow()
    try:
        promo = promos.create(db, listing, data, now)
        db.commit()
    except promos.PromoError as e:
        db.rollback()
        raise HTTPException(status_code=e.status, detail=str(e))
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Este código já existe neste portfólio")
    logger.info(f"Listing {listing.id}: launch code {promo.id} created by manager {current_user.id} ({promo.free_days} days)")
    return promos.promo_out(promo, now)

@app.put("/portfolios/{portfolio_id}/listing/promos/{promo_id}")
def update_promo(portfolio_id: int, promo_id: int, data: promos.PromoUpdate,
                 current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Everything but the code itself. The days change only for those who use it from now on."""
    promo = owned_promo(portfolio_id, promo_id, current_user, db)
    try:
        promos.apply(promo, data)
    except promos.PromoError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    db.commit()
    now = datetime.datetime.utcnow()
    return next(p for p in promos.codes_view(db, promo.listing, now) if p["id"] == promo.id)

@app.delete("/portfolios/{portfolio_id}/listing/promos/{promo_id}")
def delete_promo(portfolio_id: int, promo_id: int, current_user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Only a code nobody used: the free days given keep pointing at theirs, so a used one is turned off instead."""
    promo = owned_promo(portfolio_id, promo_id, current_user, db)
    if promo.uses:
        raise HTTPException(status_code=409, detail="Este código já foi usado: desative em vez de excluir")
    db.delete(promo)
    db.commit()
    return {"ok": True}

class Suspension(BaseModel):
    reason: str = Field(min_length=3, max_length=255, pattern=hosting.ONE_LINE)

class EmailTestIn(BaseModel):
    to: str = Field(min_length=3, max_length=255)


@app.post("/admin/email-test")
def email_test(data: EmailTestIn, current_user: models.User = Depends(get_current_user)):
    """One message now, outside the queue, with what the SMTP server answered (mailer.test)."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    to = data.to.strip().lower()
    if not EMAIL_PATTERN.match(to):
        raise HTTPException(status_code=422, detail="Email inválido")
    return mailer.test(to)

@app.get("/admin/listings")
def admin_list_listings(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    return [{**marketplace.listing_out(l), "manager": l.portfolio.owner.email if l.portfolio and l.portfolio.owner else None}
            for l in db.query(models.Listing).order_by(models.Listing.id)]

@app.get("/admin/simulations")
def admin_simulations(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The Ambiente de Testes across the platform: the funnel from start to purchase, per portfolio and the latest."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    return simulator.metrics(db, datetime.datetime.utcnow())

@app.post("/admin/listings/{listing_id}/suspend")
def admin_suspend_listing(listing_id: int, data: Suspension, current_user: models.User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    """Takes a listing out of the marketplace; its manager cannot publish it again. Licenses keep working."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    listing = db.get(models.Listing, listing_id)
    if listing is None: raise HTTPException(status_code=404)
    listing.status, listing.suspended_reason = "suspended", data.reason.strip()
    db.commit()
    marketplace.clear_cache()
    logger.info(f"Listing {listing.id} suspended by {current_user.id}: {listing.suspended_reason}")
    return marketplace.listing_out(listing)

@app.post("/admin/listings/{listing_id}/restore")
def admin_restore_listing(listing_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Back to draft: its manager decides when to publish again."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    listing = db.get(models.Listing, listing_id)
    if listing is None: raise HTTPException(status_code=404)
    if listing.status == "suspended":
        listing.status, listing.suspended_reason = "draft", None
        db.commit()
    return marketplace.listing_out(listing)

# --- Hosting across the platform (TDM_DEV) ---

@app.get("/admin/hosting")
def admin_list_hosting(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Every hosted terminal, whose it is and how it is paid, and the pods running them."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    now = datetime.datetime.utcnow()
    terminals = db.query(models.HostedTerminal).order_by(models.HostedTerminal.id).all()
    connected = {s.get("license_id") for s in (fetch_hub_sessions() or []) if s.get("kind") == "slave"} if terminals else set()
    pods = db.query(models.HostedPod).filter(models.HostedPod.revoked_at.is_(None)).order_by(models.HostedPod.id).all()
    return {"available": hosting.cipher() is not None, "charged": payments.hosting_price() is not None,
            "price": payments.hosting_terms(), "pods": [hosting.pod_out(p, terminals, now) for p in pods],
            "terminals": [admin_terminal_out(t, now, t.license_id in connected) for t in terminals]}

def admin_terminal_out(t: models.HostedTerminal, now: datetime.datetime, connected: bool = False) -> dict:
    lic = t.license
    client, portfolio = lic.client, lic.portfolio
    return hosting.terminal_out(t, now, connected) | {
        "id": t.id, "mt5_login": lic.client_mt5_login,
        "client": {"id": client.id, "email": client.email, "name": client.name} if client else None,
        "portfolio": portfolio.name if portfolio else None, "manager": clients.manager_name(portfolio)}

class ExemptIn(BaseModel):
    exempt: bool

@app.put("/admin/hosting/{terminal_id}/exempt")
def admin_set_hosting_exempt(terminal_id: int, data: ExemptIn, current_user: models.User = Depends(get_current_user),
                             db: Session = Depends(get_db)):
    """Exempts a terminal from paying, or makes it pay: without a paid subscription it stops at the pod's next sync."""
    if current_user.role != "TDM_DEV": raise HTTPException(status_code=403)
    t = db.get(models.HostedTerminal, terminal_id)
    if t is None: raise HTTPException(status_code=404)
    now = datetime.datetime.utcnow()
    if hosting.set_exempt(t, data.exempt, now):
        db.commit()
        logger.info(f"Hosted terminal {t.id} (license {t.license_id}): exempt={data.exempt} by admin {current_user.id}")
    return admin_terminal_out(t, now)

@app.post("/pods/sync")
def pod_sync(report: hosting.PodSync, request: Request, db: Session = Depends(get_db)):
    """A hosting pod (pod_agent.py) reports its terminals and gets the ones it runs, credentials included."""
    f = hosting_cipher()
    pod = pod_from_request(request, db)
    keyed = []

    def make_key(lic: models.License) -> str:  # A paid terminal runs for the first time: the license's key moves to it
        keyed.append(lic.id)
        return set_license_key(lic)

    out = hosting.sync(db, pod, report, f, datetime.datetime.utcnow(), make_key)
    db.commit()
    if keyed:
        logger.info(f"Pod {pod.name}: licenses {keyed} got a new key for their first hosted run")
        notify_hub()  # The Slave the client ran on its own machine is cut off
    return JSONResponse(out, headers={"Cache-Control": "no-store"})

# --- Educational area (education.py) ---

def edu_owner(user: models.User) -> Optional[int]:
    """Whose content the user edits: a manager its own; a TDM_DEV Trademetric's (manager_id NULL)."""
    if user.role == "MANAGER": return user.id
    if user.role == "TDM_DEV": return None
    raise HTTPException(status_code=403)

def own_module(module_id: int, user: models.User, db: Session) -> models.EduModule:
    owner = edu_owner(user)
    module = db.get(models.EduModule, module_id)
    if module is None or module.manager_id != owner: raise HTTPException(status_code=404)
    return module

def own_lesson(lesson_id: int, user: models.User, db: Session) -> models.EduLesson:
    owner = edu_owner(user)
    lesson = db.get(models.EduLesson, lesson_id)
    if lesson is None or lesson.module.manager_id != owner: raise HTTPException(status_code=404)
    return lesson

def own_faq(faq_id: int, user: models.User, db: Session) -> models.EduFaq:
    owner = edu_owner(user)
    faq = db.get(models.EduFaq, faq_id)
    if faq is None or faq.manager_id != owner: raise HTTPException(status_code=404)
    return faq

def lesson_has_content(data: education.LessonIn):
    if not data.video_url and not (data.body or "").strip():
        raise HTTPException(status_code=422, detail="A aula precisa de um vídeo ou de um texto")

@app.get("/education/manage")
def manage_education(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The modules, lessons (with how many clients finished each) and FAQ the user edits, drafts included."""
    return education.manage_view(db, edu_owner(current_user))

@app.post("/education/modules")
def create_edu_module(data: education.ModuleIn, current_user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    owner = edu_owner(current_user)
    mine = models.EduModule.manager_id == owner
    if db.query(models.EduModule).filter(mine).count() >= education.MAX_MODULES:
        raise HTTPException(status_code=409, detail=f"Até {education.MAX_MODULES} módulos")
    now = datetime.datetime.utcnow()
    module = models.EduModule(manager_id=owner, created_at=now,
                              position=education.next_position(db, models.EduModule.position, mine))
    education.apply_module(module, data, now)
    db.add(module)
    db.commit()
    return education.module_out(module, {})

@app.put("/education/modules/order")
def order_edu_modules(data: education.Order, current_user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    modules = db.query(models.EduModule).filter(models.EduModule.manager_id == edu_owner(current_user)).all()
    if not education.reorder(modules, data.ids):
        raise HTTPException(status_code=422, detail="A ordem precisa ter cada módulo uma vez")
    db.commit()
    return {"ok": True}

@app.put("/education/modules/{module_id}")
def update_edu_module(module_id: int, data: education.ModuleIn, current_user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    module = own_module(module_id, current_user, db)
    education.apply_module(module, data, datetime.datetime.utcnow())
    db.commit()
    done_by = education.done_by(db, [l.id for l in module.lessons])
    return education.module_out(module, done_by)

@app.delete("/education/modules/{module_id}")
def delete_edu_module(module_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """With its lessons and what the clients had finished of them."""
    module = own_module(module_id, current_user, db)
    lesson_ids = [l.id for l in module.lessons]
    if lesson_ids:
        db.query(models.EduProgress).filter(models.EduProgress.lesson_id.in_(lesson_ids)).delete(synchronize_session=False)
    db.delete(module)
    db.commit()
    return {"ok": True}

@app.post("/education/modules/{module_id}/lessons")
def create_edu_lesson(module_id: int, data: education.LessonIn, current_user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    module = own_module(module_id, current_user, db)
    if len(module.lessons) >= education.MAX_LESSONS_PER_MODULE:
        raise HTTPException(status_code=409, detail=f"Até {education.MAX_LESSONS_PER_MODULE} aulas por módulo")
    lesson_has_content(data)
    now = datetime.datetime.utcnow()
    lesson = models.EduLesson(module_id=module.id, created_at=now,
                              position=education.next_position(db, models.EduLesson.position, models.EduLesson.module_id == module.id))
    education.apply_lesson(lesson, data, now)
    db.add(lesson)
    db.commit()
    return education.lesson_out(lesson, done_by=0)

@app.put("/education/modules/{module_id}/lessons/order")
def order_edu_lessons(module_id: int, data: education.Order, current_user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    module = own_module(module_id, current_user, db)
    if not education.reorder(module.lessons, data.ids):
        raise HTTPException(status_code=422, detail="A ordem precisa ter cada aula uma vez")
    db.commit()
    return {"ok": True}

@app.put("/education/lessons/{lesson_id}")
def update_edu_lesson(lesson_id: int, data: education.LessonIn, current_user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    lesson = own_lesson(lesson_id, current_user, db)
    lesson_has_content(data)
    education.apply_lesson(lesson, data, datetime.datetime.utcnow())
    db.commit()
    return education.lesson_out(lesson, done_by=education.done_by(db, [lesson.id]).get(lesson.id, 0))

@app.delete("/education/lessons/{lesson_id}")
def delete_edu_lesson(lesson_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = own_lesson(lesson_id, current_user, db)
    db.query(models.EduProgress).filter(models.EduProgress.lesson_id == lesson.id).delete(synchronize_session=False)
    db.delete(lesson)
    db.commit()
    return {"ok": True}

@app.post("/education/faqs")
def create_edu_faq(data: education.FaqIn, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    owner = edu_owner(current_user)
    mine = models.EduFaq.manager_id == owner
    if db.query(models.EduFaq).filter(mine).count() >= education.MAX_FAQS:
        raise HTTPException(status_code=409, detail=f"Até {education.MAX_FAQS} perguntas")
    now = datetime.datetime.utcnow()
    faq = models.EduFaq(manager_id=owner, created_at=now,
                        position=education.next_position(db, models.EduFaq.position, mine))
    education.apply_faq(faq, data, now)
    db.add(faq)
    db.commit()
    return education.faq_out(faq, manage=True)

@app.put("/education/faqs/order")
def order_edu_faqs(data: education.Order, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    faqs = db.query(models.EduFaq).filter(models.EduFaq.manager_id == edu_owner(current_user)).all()
    if not education.reorder(faqs, data.ids):
        raise HTTPException(status_code=422, detail="A ordem precisa ter cada pergunta uma vez")
    db.commit()
    return {"ok": True}

@app.put("/education/faqs/{faq_id}")
def update_edu_faq(faq_id: int, data: education.FaqIn, current_user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    faq = own_faq(faq_id, current_user, db)
    education.apply_faq(faq, data, datetime.datetime.utcnow())
    db.commit()
    return education.faq_out(faq, manage=True)

@app.delete("/education/faqs/{faq_id}")
def delete_edu_faq(faq_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(own_faq(faq_id, current_user, db))
    db.commit()
    return {"ok": True}

@app.get("/me/education")
def my_education(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The published lessons and FAQ the client may see, with the lessons it finished."""
    client_only(current_user)
    return education.client_view(db, current_user)

@app.put("/me/education/lessons/{lesson_id}/progress")
def set_my_lesson_progress(lesson_id: int, data: education.ProgressIn, current_user: models.User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    client_only(current_user)
    lesson = education.visible_lesson(db, current_user, lesson_id)
    if lesson is None: raise HTTPException(status_code=404)
    education.set_progress(db, current_user, lesson, data.completed, datetime.datetime.utcnow())
    db.commit()
    return {"lesson_id": lesson.id, "completed": data.completed}

# Serve static files (Frontend)
FRONTEND_DIST = "frontend/dist"
if not os.path.exists(FRONTEND_DIST):
    logger.warning("frontend/dist not found.")
    if not os.path.exists("frontend"): os.makedirs("frontend")
else:
    app.mount("/assets", StaticFiles(directory=f"{FRONTEND_DIST}/assets"), name="assets")

    # SPA catch-all: serve index.html for any unknown path
    # This handles page refreshes on React Router routes (e.g. /manager/portfolios)
    # A file of frontend/public (Vite copies it to the root of dist, e.g. the marketplace video) is served as itself,
    # with Range for the video; only inside dist
    dist_root = os.path.realpath(FRONTEND_DIST)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path:
            path = os.path.realpath(os.path.join(dist_root, full_path))
            if path.startswith(dist_root + os.sep) and os.path.isfile(path):
                return FileResponse(path)
        index = f"{FRONTEND_DIST}/index.html"
        if os.path.exists(index):
            return FileResponse(index)
        raise HTTPException(status_code=404, detail="Frontend not found")

# --- Main Entry Point (local dev; the container runs `python migrate.py && uvicorn server:app`) ---
async def main():
    config = uvicorn.Config(app=app, host="0.0.0.0", port=8000, log_level="info")
    server = uvicorn.Server(config)
    await server.serve()

if __name__ == "__main__":
    import migrate
    migrate.main()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass