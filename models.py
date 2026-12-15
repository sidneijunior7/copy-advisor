
from sqlalchemy import Column, Integer, BigInteger, String, Float, Boolean, ForeignKey, DateTime, Date, Table, Text, Index, UniqueConstraint
from sqlalchemy.orm import relationship
from database import Base
import datetime

# SQLite only autoincrements INTEGER PRIMARY KEY, so BigInteger PKs fall back to Integer there
BigIntPK = BigInteger().with_variant(Integer, "sqlite")

# Many-to-Many relationship between Portfolios and Strategies
portfolio_items = Table(
    'portfolio_items',
    Base.metadata,
    Column('portfolio_id', Integer, ForeignKey('portfolios.id'), primary_key=True),
    Column('strategy_id', Integer, ForeignKey('strategies.id'), primary_key=True),
    # Times the Master's lots this strategy takes in the portfolio: the hub sends its clients the Master's volume
    # times it, and the track record counts it so. One Master account at 1 lot makes portfolios of 1, 3 or 4 lots
    Column('lot_factor', Float, nullable=False, default=1.0),
)

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True)
    password_hash = Column(String(255))
    role = Column(String(50), default="CLIENT") # MANAGER, CLIENT, TDM_DEV
    status = Column(String(20), default="active") # active, frozen, archived
    name = Column(String(100), nullable=True) # Shown to the other side: a client's manager, a manager's clients
    bio = Column(Text, nullable=True) # A manager's public profile in the marketplace
    youtube_url = Column(String(255), nullable=True) # Links on that profile, only to these two networks
    instagram_url = Column(String(255), nullable=True)
    email_verified_at = Column(DateTime, nullable=True)
    password_changed_at = Column(DateTime, nullable=True) # Sessions that began before it are over
    stripe_customer_id = Column(String(64), nullable=True) # The client's customer in Stripe (payments.py)
    cpf = Column(String(11), unique=True, index=True, nullable=True) # Digits only, collected during checkout
    broker = Column(String(32), nullable=True) # Broker the client copies on (XP, Clear, Rico, Genial, other, none)
    broker_other = Column(String(60), nullable=True) # Its name when the client picked "other"
    advisor = Column(String(120), nullable=True) # Investment advisor/office name when the client has one
    advisor_unknown = Column(Boolean, nullable=False, default=False) # True when the client picked "Não sei"
    terms_accepted_at = Column(DateTime, nullable=True) # Sign-up showed the Terms of Use and the Privacy Policy
    terms_version = Column(String(16), nullable=True) # Which version of those texts was on screen
    terms_ip = Column(String(45), nullable=True) # Where the acceptance came from: with the date and the version, its proof
    closure_requested_at = Column(DateTime, nullable=True) # The holder asked to close the account and erase the data
    closed_at = Column(DateTime, nullable=True) # Closed (privacy.close): no login, credentials gone
    # A closed account's email, name and CPF, kept apart for the legal period (privacy.KEEP_CLOSED) so that the
    # unique email and CPF are free for a new sign-up; dropped by privacy.purge
    closed_identity = Column(Text, nullable=True)
    # A trader is the seller of its portfolios: who sells, as e-commerce law asks every seller to show (Decreto
    # 7.962/2013, art. 2º). Shown on the portfolio's page and in the checkout; a portfolio is published only with them
    seller_name = Column(String(120), nullable=True) # Full name, or the company's legal name
    seller_document = Column(String(14), nullable=True) # CPF (11 digits) or CNPJ (14), digits only
    seller_address = Column(String(200), nullable=True)
    seller_email = Column(String(255), nullable=True) # Public contact for the buyers
    analyst_credential = Column(String(60), nullable=True) # As the trader typed it (e.g. CNPI 1234)
    # The platform's check of that credential against APIMEC's public list (marketplace.CREDENTIAL_LIST): pending,
    # verified or rejected. Changing the name, the document or the credential sends it back to pending
    credential_status = Column(String(16), nullable=True)
    credential_checked_at = Column(DateTime, nullable=True)
    credential_checked_by = Column(Integer, nullable=True) # The admin who checked it
    credential_note = Column(String(255), nullable=True) # Why it was refused, or what was seen when checked
    # The sales funnel (funnel.py): a WhatsApp given at sign-up (digits, with the country code), the consent to be
    # messaged there, and the stop of the funnel's emails (the link at their end)
    phone = Column(String(16), nullable=True)
    whatsapp_opt_in_at = Column(DateTime, nullable=True)
    funnel_stopped_at = Column(DateTime, nullable=True)
    signup_origin = Column(Text, nullable=True)  # JSON: the campaign that brought the client to the sign-up (funnel.clean_origin)
    # Manager's own Stripe credentials (payments.py), encrypted with HOSTING_SECRET so each trader receives directly
    stripe_secret_key_enc = Column(Text, nullable=True)
    stripe_webhook_secret_enc = Column(Text, nullable=True)
    stripe_webhook_token = Column(String(64), unique=True, nullable=True)
    stripe_key_hint = Column(String(32), nullable=True)
    stripe_webhook_hint = Column(String(32), nullable=True)
    stripe_updated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    strategies = relationship("Strategy", back_populates="owner")
    portfolios = relationship("Portfolio", back_populates="owner")

class Strategy(Base):
    __tablename__ = "strategies"
    __table_args__ = (UniqueConstraint("user_id", "magic_number", name="uq_strategies_user_magic"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String(100))
    magic_number = Column(BigInteger) # Magic number used in MT5 (ulong in MQL5)
    is_active = Column(Boolean, default=True)

    owner = relationship("User", back_populates="strategies")
    portfolios = relationship("Portfolio", secondary=portfolio_items, back_populates="strategies")
    licenses = relationship("License", back_populates="strategy")

class Portfolio(Base):
    __tablename__ = "portfolios"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String(100))
    client_limits = Column(Text) # JSON (clients.ClientLimits): what a client may set on its own licenses
    # The Master account the portfolio copies from: the hub sends its clients only that account's positions. NULL =
    # every account of the manager, test accounts running the same magic numbers included.
    master_login = Column(BigInteger, nullable=True)
    # The created_at of the last Dash live tracking trade taken into the homologation (IncubationTrade): the Dash
    # sends only what it recorded from there on. Kept on the portfolio, not on the link, so a new link does not bring
    # an older history in.
    incubation_cursor = Column(String(40), nullable=True)

    owner = relationship("User", back_populates="portfolios")
    strategies = relationship("Strategy", secondary=portfolio_items, back_populates="portfolios")
    licenses = relationship("License", back_populates="portfolio")

class License(Base):
    __tablename__ = "licenses"

    id = Column(Integer, primary_key=True, index=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=True) # Access to whole Portfolio
    strategy_id = Column(Integer, ForeignKey("strategies.id"), nullable=True) # OR Access to single Strategy

    client_mt5_login = Column(BigInteger) # The MT5 login allowed
    max_lots = Column(Float, default=1.0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    # Slave key of this license alone (keys.py): only its hash is stored. NULL until the manager generates one.
    key_hash = Column(String(64), unique=True, index=True, nullable=True)
    key_prefix = Column(String(16), nullable=True)
    expires_at = Column(DateTime, nullable=True) # UTC; NULL = no expiry. Expired = revoked for the hub
    revoked_at = Column(DateTime, nullable=True) # UTC, set when is_active goes false: positions opened after it are never sent
    is_paused = Column(Boolean, default=False, nullable=False) # Paused by client: manage-only, no new positions opened
    paused_at = Column(DateTime, nullable=True) # UTC when client paused copy
    # The client account it belongs to, linked with a one-time access code (clients.py)
    client_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    claim_hash = Column(String(64), nullable=True, unique=True, index=True) # Pending access code, hashed; cleared once used
    claim_expires_at = Column(DateTime, nullable=True)
    settings = Column(Text) # JSON (hosting.SlaveInputs): how this license's Slave copies
    # Times the Master's lots the copy takes: the units of a per-unit plan paid for (the hub multiplies the factor)
    copy_scale = Column(Float, nullable=False, default=1.0)

    portfolio = relationship("Portfolio", back_populates="licenses")
    strategy = relationship("Strategy", back_populates="licenses")
    client = relationship("User", foreign_keys=[client_user_id])

class MasterKey(Base):
    """Key a Master EA authenticates with. A manager can hold several (one per Master/VPS) and revoke each."""
    __tablename__ = "master_keys"
    __table_args__ = (UniqueConstraint("key_hash", name="uq_master_keys_key_hash"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    label = Column(String(64), nullable=False)
    key_hash = Column(String(64), nullable=False)
    key_prefix = Column(String(16), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True) # Updated by the hub at most hourly
    revoked_at = Column(DateTime, nullable=True)

# --- Marketplace (marketplace.py) ---

class Listing(Base):
    """A portfolio offered in the public marketplace. Only its manager edits it; a TDM_DEV can suspend it."""
    __tablename__ = "listings"
    __table_args__ = (UniqueConstraint("portfolio_id", name="uq_listings_portfolio"),
                      UniqueConstraint("slug", name="uq_listings_slug"))

    id = Column(Integer, primary_key=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False)
    slug = Column(String(80), nullable=False) # Its address: /marketplace/<slug>
    title = Column(String(80), nullable=False)
    summary = Column(String(200))
    description = Column(Text) # Plain text, shown as written
    markets = Column(String(100)) # Comma-separated (marketplace.MARKETS)
    price = Column(Float) # Per period of default_days, in currency
    currency = Column(String(3), default="BRL")
    checkout_url = Column(String(500)) # Where the client pays outside, approved by hand; not used with plans
    default_days = Column(Integer, default=30) # Validity an approved subscription grants
    default_max_lots = Column(Float, default=1.0)
    min_capital = Column(Float)
    hosting_allowed = Column(Boolean, default=True)
    show_backtest = Column(Boolean, nullable=False, default=False) # The Dash backtest next to the live result
    status = Column(String(16), nullable=False, default="draft") # draft, published, suspended
    suspended_reason = Column(String(255))
    published_at = Column(DateTime)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)

    portfolio = relationship("Portfolio")
    plans = relationship("ListingPlan", order_by="ListingPlan.position", back_populates="listing")

class ListingPlan(Base):
    """A plan paid in Stripe (payments.py): a recurring price and the lot limit it buys. Price, currency and period
    are copied from Stripe when saved. Archived instead of deleted: subscriptions keep pointing at it. A plan per
    unit is a price for the whole portfolio as its Master trades it, max_lots being the biggest lot of a strategy in
    it: the client buys a quantity of units (Subscription.quantity), and the copy takes the Master's lots times it."""
    __tablename__ = "listing_plans"
    __table_args__ = (UniqueConstraint("stripe_price_id", name="uq_listing_plans_stripe_price"),)

    id = Column(Integer, primary_key=True)
    listing_id = Column(Integer, ForeignKey("listings.id"), nullable=False, index=True)
    stripe_price_id = Column(String(64), nullable=False)
    name = Column(String(80), nullable=False) # The price's nickname in Stripe, or the lots
    max_lots = Column(Float, nullable=False)
    price = Column(Float, nullable=False)
    currency = Column(String(3), nullable=False)
    days = Column(Integer, nullable=False)
    position = Column(Integer, nullable=False, default=0)
    archived = Column(Boolean, nullable=False, default=False)
    per_contract = Column(Boolean, nullable=False, default=False)

    listing = relationship("Listing", back_populates="plans")

class Subscription(Base):
    """A client asking for a listing (or to renew its license). Approving creates or extends the license."""
    __tablename__ = "subscriptions"
    __table_args__ = (Index("ix_subscriptions_listing_status", "listing_id", "status"),
                      Index("ix_subscriptions_stripe_subscription", "stripe_subscription_id"))

    id = Column(Integer, primary_key=True)
    listing_id = Column(Integer, ForeignKey("listings.id"), nullable=False)
    client_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    mt5_login = Column(BigInteger, nullable=True) # NULL: the client connects the account after paying
    kind = Column(String(16), nullable=False, default="new") # new, renewal
    status = Column(String(16), nullable=False, default="pending") # pending, approved, rejected, cancelled
    note = Column(String(500)) # From the client
    decision_note = Column(String(500)) # From the manager
    license_id = Column(Integer, ForeignKey("licenses.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    decided_at = Column(DateTime)
    plan_id = Column(Integer, ForeignKey("listing_plans.id", name="fk_subscriptions_plan"), nullable=True)
    stripe_session_id = Column(String(255)) # The last Checkout opened for it
    stripe_subscription_id = Column(String(64)) # Once paid: Stripe renews it and each payment extends the license
    stripe_status = Column(String(32)) # active, trialing, past_due, canceled...
    stripe_period_end = Column(DateTime) # The paid period's end, as Stripe last said
    stripe_cancel_at_period_end = Column(Boolean, nullable=False, default=False) # Cancelled: ends with the period
    wants_hosting = Column(Boolean, nullable=False, default=False) # Chosen in the checkout wizard: cloud hosting
    risk_ack_at = Column(DateTime, nullable=True) # The client confirmed it understands the risk of copying
    quantity = Column(Integer, nullable=False, default=1) # Units of a per-contract plan; 1 otherwise
    # A smaller quantity already set in Stripe, charged from the next renewal: the license keeps quantity until then
    pending_quantity = Column(Integer, nullable=True)
    stripe_customer_id = Column(String(64), nullable=True)  # Client's cus_... on the Stripe account that owns this sub
    stripe_owner_user_id = Column(Integer, nullable=True)  # NULL: platform's Stripe; manager user.id: manager's Stripe

    listing = relationship("Listing")
    plan = relationship("ListingPlan")
    client = relationship("User")
    license = relationship("License")

class CheckoutLead(Base):
    """An email given in the checkout before an account: the simulation goes to it if the visitor stops halfway, and
    one reminder after (server.watch_checkout_leads). Nothing goes once it subscribes or asks to stop."""
    __tablename__ = "checkout_leads"
    __table_args__ = (UniqueConstraint("email", "listing_id", name="uq_checkout_leads_email_listing"),)

    id = Column(Integer, primary_key=True)
    email = Column(String(255), nullable=False, index=True)
    listing_id = Column(Integer, ForeignKey("listings.id"), nullable=False)
    lots = Column(Float, nullable=True) # The contracts chosen in the simulator
    wants_hosting = Column(Boolean, nullable=True)
    step = Column(String(32), nullable=True) # The last checkout step the visitor reached
    token = Column(String(64), nullable=False, unique=True) # In the emails' links: stop sending
    reminders = Column(Integer, nullable=False, default=0) # Emails sent (server.LEAD_REMINDERS)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow) # Last seen in the checkout
    converted_at = Column(DateTime, nullable=True) # Subscribed or used a code
    stopped_at = Column(DateTime, nullable=True) # Asked for no more emails

    listing = relationship("Listing")

class AccessLog(Base):
    """When an account was used and from which address: the access records an application provider must keep for six
    months (Marco Civil da Internet, art. 15), under restricted access. Deleted after privacy.ACCESS_LOG_DAYS."""
    __tablename__ = "access_logs"

    id = Column(BigIntPK, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    event = Column(String(16), nullable=False) # signup, login, refresh
    ip = Column(String(45), nullable=False)
    created_at = Column(DateTime, nullable=False, index=True)

class PromoCode(Base):
    """A launch campaign's code: whoever has it gets the listing's portfolio free for some days, once (promos.py)."""
    __tablename__ = "promo_codes"
    __table_args__ = (UniqueConstraint("listing_id", "code", name="uq_promo_codes_listing_code"),)

    id = Column(Integer, primary_key=True)
    listing_id = Column(Integer, ForeignKey("listings.id"), nullable=False, index=True)
    code = Column(String(24), nullable=False) # Letters and digits in upper case: what the client types, dashes and case aside
    label = Column(String(80)) # The campaign's name, for the manager
    free_days = Column(Integer, nullable=False) # Counted from when the client connects the MT5 account
    max_uses = Column(Integer) # NULL: no limit
    uses = Column(Integer, nullable=False, default=0)
    valid_until = Column(DateTime) # UTC; NULL: until the manager turns it off
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    listing = relationship("Listing")

class PromoRedemption(Base):
    """The free days a client got with a code: one per client and portfolio, ever. They start when the MT5 account is
    connected (started_at); until then the license has no account, so it copies nothing."""
    __tablename__ = "promo_redemptions"
    __table_args__ = (UniqueConstraint("portfolio_id", "user_id", name="uq_promo_redemptions_portfolio_user"),
                      UniqueConstraint("license_id", name="uq_promo_redemptions_license"))

    id = Column(Integer, primary_key=True)
    promo_code_id = Column(Integer, ForeignKey("promo_codes.id"), nullable=False, index=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    license_id = Column(Integer, ForeignKey("licenses.id"), nullable=False)
    free_days = Column(Integer, nullable=False) # As the code said when used: editing the code changes only the next ones
    started_at = Column(DateTime) # UTC, when the account was connected; NULL: not yet
    reminders = Column(Integer, nullable=False, default=0) # Emails sent about the end (promos.REMIND_BEFORE)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    promo = relationship("PromoCode")
    license = relationship("License")
    user = relationship("User")

class Simulation(Base):
    """A client's Conta Simulação (simulator.py): fictional money on the portfolio's real trades, for a month. It keeps
    only the setup and the progress: the trades come from the portfolio's track record, so nothing is copied."""
    __tablename__ = "simulations"
    __table_args__ = (UniqueConstraint("user_id", "listing_id", name="uq_simulations_user_listing"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    listing_id = Column(Integer, ForeignKey("listings.id"), nullable=False, index=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False, index=True) # The listing's, frozen
    capital = Column(Float, nullable=False)
    currency = Column(String(3), nullable=False)
    quantity = Column(Integer, nullable=False) # Units of the portfolio
    dd_guess_pct = Column(Float, nullable=True) # The client's guess of the worst fall, in percent of the capital
    dd_real_pct = Column(Float, nullable=True) # What the track record's worst fall was at that capital, when shown
    started_at = Column(DateTime, nullable=False)
    ends_at = Column(DateTime, nullable=False)
    replay_done_at = Column(DateTime, nullable=True)
    streak = Column(Integer, nullable=False, default=0) # Consecutive trading days (Mon-Fri) with a visit
    best_streak = Column(Integer, nullable=False, default=0)
    last_visit_day = Column(Date, nullable=True) # In Brasília time
    details_seen = Column(Text, nullable=True) # JSON: the trades whose details were opened
    converted_subscription_id = Column(Integer, ForeignKey("subscriptions.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)

    listing = relationship("Listing")
    badges = relationship("SimulationBadge", back_populates="simulation")

class SimulationBadge(Base):
    __tablename__ = "simulation_badges"
    __table_args__ = (UniqueConstraint("simulation_id", "code", name="uq_simulation_badges_code"),)

    id = Column(Integer, primary_key=True)
    simulation_id = Column(Integer, ForeignKey("simulations.id"), nullable=False, index=True)
    code = Column(String(32), nullable=False)
    earned_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)

    simulation = relationship("Simulation", back_populates="badges")

class UserToken(Base):
    """One-time links sent by email: verify the address, reset the password. Only the hash is stored."""
    __tablename__ = "user_tokens"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_user_tokens_hash"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(16), nullable=False) # verify, reset
    token_hash = Column(String(64), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

# --- Education (education.py): video tutorials and FAQ, Trademetric's own about the Mirror and each manager's about its product ---

class EduModule(Base):
    """A group of lessons in order, e.g. "Primeiros passos". Only its manager edits it; any TDM_DEV edits Trademetric's."""
    __tablename__ = "edu_modules"

    id = Column(Integer, primary_key=True)
    manager_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True) # NULL: Trademetric's own, for every client
    title = Column(String(120), nullable=False)
    description = Column(String(500))
    cover_url = Column(String(500)) # An https image, wide: the module's banner on the client's page
    audience = Column(String(16), nullable=False, default="clients") # clients: only the manager's; everyone: every user
    published = Column(Boolean, nullable=False, default=False)
    position = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)

    manager = relationship("User")
    lessons = relationship("EduLesson", order_by="EduLesson.position", back_populates="module", cascade="all, delete-orphan")

class EduLesson(Base):
    """A lesson: a video by link (education.video) and the text under it, both optional, not both empty."""
    __tablename__ = "edu_lessons"

    id = Column(Integer, primary_key=True)
    module_id = Column(Integer, ForeignKey("edu_modules.id"), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    summary = Column(String(300))
    video_url = Column(String(500)) # As the manager pasted it; the player address is worked out from it
    thumbnail_url = Column(String(500)) # An https image, 16:9; without it, a YouTube video's own thumbnail
    body = Column(Text) # Plain text, shown as written
    minutes = Column(Integer) # How long it takes, as the manager says
    published = Column(Boolean, nullable=False, default=False)
    position = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)

    module = relationship("EduModule", back_populates="lessons")

class EduFaq(Base):
    __tablename__ = "edu_faqs"

    id = Column(Integer, primary_key=True)
    manager_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True) # NULL: Trademetric's own, for every client
    question = Column(String(300), nullable=False)
    answer = Column(Text, nullable=False) # Plain text, shown as written
    audience = Column(String(16), nullable=False, default="clients")
    published = Column(Boolean, nullable=False, default=False)
    position = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)

    manager = relationship("User")

class EduProgress(Base):
    """A lesson a user marked as done."""
    __tablename__ = "edu_progress"
    __table_args__ = (UniqueConstraint("user_id", "lesson_id", name="uq_edu_progress_identity"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    lesson_id = Column(Integer, ForeignKey("edu_lessons.id"), nullable=False, index=True)
    completed_at = Column(DateTime, default=datetime.datetime.utcnow)

# --- Hosted terminals (hosting.py): the client's MT5 runs in one of our pods instead of on the client's machine ---

class HostedPod(Base):
    """A container running hosted terminals (pod_agent.py). It authenticates with its own key (pod_...)."""
    __tablename__ = "hosted_pods"
    __table_args__ = (UniqueConstraint("key_hash", name="uq_hosted_pods_key_hash"),)

    id = Column(Integer, primary_key=True)
    name = Column(String(64), nullable=False)
    key_hash = Column(String(64), nullable=False)
    key_prefix = Column(String(16), nullable=False)
    capacity = Column(Integer, nullable=False, default=0) # Terminals it can run, from its last sync
    info = Column(Text) # JSON from its last sync: agent version, memory, broker servers it knows
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    last_seen_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)

class DashLink(Base):
    """A portfolio whose Master trades go to a Trademetric Dash portfolio (dash_bridge.py)."""
    __tablename__ = "dash_links"

    id = Column(Integer, primary_key=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False, unique=True)
    token_encrypted = Column(Text, nullable=False) # The Dash portfolio's API token, Fernet with HOSTING_SECRET
    token_hint = Column(String(8)) # Its last characters, to tell tokens apart on the screen
    deal_cursor = Column(BigInteger, nullable=False, default=0) # The last master_deals.id gone through
    send_since = Column(DateTime, nullable=False) # Deals closed before this are not sent
    status = Column(String(16), nullable=False, default="active") # active | error (the Dash refused the token)
    last_error = Column(String(300))
    last_attempt_at = Column(DateTime)
    last_sent_at = Column(DateTime)
    sent_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    backtest = Column(Text) # JSON: the Dash portfolio's declared backtest (backtest.py), refreshed every few hours
    backtest_fetched_at = Column(DateTime)
    backtest_error = Column(String(300))

    portfolio = relationship("Portfolio")

class HostedTerminal(Base):
    """A license whose Slave runs in a pod. The broker password and the license key are stored encrypted, not
    hashed: the pod has to hand them to MT5."""
    __tablename__ = "hosted_terminals"
    __table_args__ = (UniqueConstraint("license_id", name="uq_hosted_terminals_license_id"),)

    id = Column(Integer, primary_key=True)
    license_id = Column(Integer, ForeignKey("licenses.id"), nullable=False)
    server = Column(String(64), nullable=False) # Broker server, as in the MT5 login dialog
    password_enc = Column(Text, nullable=False)
    license_key_enc = Column(Text, nullable=False)
    inputs = Column(Text) # JSON of Slave inputs (hosting.SlaveInputs)
    enabled = Column(Boolean, nullable=False, default=True)
    config_version = Column(Integer, nullable=False, default=1) # Bumped on every change: the pod restarts the terminal
    pod_id = Column(Integer, ForeignKey("hosted_pods.id"), nullable=True, index=True) # Kept while disabled: the copy mapping lives in that pod
    status = Column(String(32), nullable=False, default="pending") # As the pod last reported it
    status_detail = Column(String(255))
    status_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)
    # Hosting paid in Stripe, a subscription of its own (payments.py); an exempt terminal runs without one
    exempt = Column(Boolean, nullable=False, default=False)
    stripe_session_id = Column(String(255)) # The last Checkout opened for it
    stripe_subscription_id = Column(String(64), index=True)
    # Paid with the portfolio: the hosting is this item of the portfolio's subscription (stripe_subscription_id)
    stripe_item_id = Column(String(64))
    stripe_status = Column(String(32)) # active, trialing, past_due, canceled...
    stripe_period_end = Column(DateTime) # The paid period's end, as Stripe last said
    stripe_cancel_at_period_end = Column(Boolean, nullable=False, default=False)
    queue_alerted_at = Column(DateTime) # The admins were told it waits for a pod (hosting.queue_alerts)

    license = relationship("License")
    pod = relationship("HostedPod")

# --- Signal history (written by hub.py) ---

class MasterPosition(Base):
    """Last known state of a position on a Master account. closed_at is set once and never cleared."""
    __tablename__ = "master_positions"
    __table_args__ = (
        UniqueConstraint("manager_id", "master_login", "pos_id", name="uq_master_positions_identity"),
        Index("ix_master_positions_strategy_open", "strategy_id", "closed_at"),
    )

    id = Column(BigIntPK, primary_key=True)
    manager_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    strategy_id = Column(Integer, ForeignKey("strategies.id"), nullable=False) # Frozen at creation
    master_login = Column(BigInteger, nullable=False)
    pos_id = Column(BigInteger, nullable=False) # POSITION_IDENTIFIER on the Master
    symbol = Column(String(64), nullable=False)
    type = Column(Integer, nullable=False) # 0 = buy, 1 = sell
    volume = Column(Float, nullable=False)
    price_open = Column(Float)
    sl = Column(Float)
    tp = Column(Float)
    magic = Column(BigInteger)
    opened_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)
    closed_at = Column(DateTime, nullable=True)

class PortfolioTrade(Base):
    """A Master position the hub sent to a portfolio's clients, recorded the first time it went. It is the portfolio's
    track record (performance.py): later changes to the portfolio's strategies or account do not take it back."""
    __tablename__ = "portfolio_trades"
    __table_args__ = (UniqueConstraint("portfolio_id", "master_login", "pos_id", name="uq_portfolio_trades_identity"),)

    id = Column(BigIntPK, primary_key=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False, index=True)
    manager_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    master_login = Column(BigInteger, nullable=False)
    pos_id = Column(BigInteger, nullable=False)
    strategy_id = Column(Integer, ForeignKey("strategies.id"), nullable=False) # The strategy it went for
    sent_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)

class IncubationTrade(Base):
    """A trade of the Dash portfolio's live tracking, taken into the portfolio's homologation (dash_bridge.py): the
    live trades of the manager's account before its clients got any. Frozen when it arrives: taking a strategy out on
    the Dash, or changing the origin account, does not take it back."""
    __tablename__ = "incubation_trades"
    __table_args__ = (UniqueConstraint("portfolio_id", "dash_id", name="uq_incubation_trades_identity"),)

    id = Column(BigIntPK, primary_key=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False, index=True)
    dash_id = Column(String(64), nullable=False) # real_time_trades.id on the Dash
    strategy = Column(String(64)) # The Dash's strategy_id: the magic number the EA sent, or the strategy's UUID
    account_login = Column(String(20)) # The MT5 account, when the Dash knows it
    traded_at = Column(DateTime, nullable=False)
    recorded_at = Column(DateTime) # When the Dash recorded it
    pnl = Column(Float, nullable=False) # Net of fees
    lots = Column(Float)
    verified = Column(Boolean, nullable=False, default=False) # From OnTick, not the manager's own EA
    received_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)

class MasterAccount(Base):
    """Trading account a Master EA runs on, as reported by its V2HELLO."""
    __tablename__ = "master_accounts"
    __table_args__ = (UniqueConstraint("manager_id", "master_login", name="uq_master_accounts_identity"),)

    id = Column(Integer, primary_key=True)
    manager_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    master_login = Column(BigInteger, nullable=False)
    trade_mode = Column(String(16), nullable=False) # demo, contest, real, unknown (ACCOUNT_TRADE_MODE)
    server = Column(String(64))
    company = Column(String(128))
    first_seen_at = Column(DateTime, default=datetime.datetime.utcnow)
    last_seen_at = Column(DateTime, default=datetime.datetime.utcnow)

class Signal(Base):
    """Every state change the hub accepted and published."""
    __tablename__ = "signals"

    id = Column(BigIntPK, primary_key=True)
    master_position_id = Column(BigInteger, ForeignKey("master_positions.id"), nullable=False, index=True)
    reason = Column(String(16), nullable=False) # OPEN, ADD, PARTIAL, CLOSE, REVERSE, MODIFY, SYNC
    type = Column(Integer)
    volume = Column(Float)
    price_open = Column(Float)
    sl = Column(Float)
    tp = Column(Float)
    raw = Column(Text)
    received_at = Column(DateTime, default=datetime.datetime.utcnow, index=True)

# MT5 TRADE_RETCODE_PLACED, DONE and DONE_PARTIAL: the order went through. Anything else in executions.retcode
# is a copy the Slave could not make, or made smaller: the broker's refusal, NO_MONEY (10019) from the Slave's
# own margin check, or LIMIT_VOLUME (10034) for the volume the license's lot limit held back.
EXECUTION_DONE = (10008, 10009, 10010)
# A done execution with one of these is part of a copy's result (followers.py): kept past HUB_RETENTION_DAYS
COPY_ACTIONS = ("OPEN", "ADD", "REVERSE", "PARTIAL", "CLOSE", "CLOSE_EXT")


class Execution(Base):
    """Execution reports sent by Slave EAs."""
    __tablename__ = "executions"
    __table_args__ = (Index("ix_executions_portfolio_created", "portfolio_id", "created_at"),)

    id = Column(BigIntPK, primary_key=True)
    uid = Column(String(64), nullable=False, index=True) # <master_login>_<pos_id>
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=True)
    mt5_login = Column(BigInteger, nullable=False)
    action = Column(String(16), nullable=False)
    position_id = Column(BigInteger)
    volume = Column(Float)
    price = Column(Float)
    retcode = Column(Integer)
    seq = Column(BigInteger)
    latency_ms = Column(Integer, nullable=True) # Hub publishing the state -> this report; None when unmatched
    profit = Column(Float, nullable=True) # Of a close, in the account's currency, swap and commission included (Slave 4.04+)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, index=True)

class MasterDeal(Base):
    """A deal on a Master account (V2DEAL, Master 4.01+): what each position realized, and deposits and withdrawals.
    Kept past HUB_RETENTION_DAYS: it is the performance history."""
    __tablename__ = "master_deals"
    __table_args__ = (
        UniqueConstraint("manager_id", "master_login", "deal_id", name="uq_master_deals_identity"),
        Index("ix_master_deals_position", "manager_id", "master_login", "pos_id"),
        Index("ix_master_deals_time", "manager_id", "time"),
    )

    id = Column(BigIntPK, primary_key=True)
    manager_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    master_login = Column(BigInteger, nullable=False)
    deal_id = Column(BigInteger, nullable=False) # DEAL_TICKET
    pos_id = Column(BigInteger, nullable=False) # POSITION_IDENTIFIER; 0 for deposits and withdrawals
    entry = Column(Integer, nullable=False) # DEAL_ENTRY: 0 in, 1 out, 2 in/out (reversal), 3 out by
    type = Column(Integer, nullable=False) # DEAL_TYPE: 0 buy, 1 sell, 2 balance, 3 credit, ...
    symbol = Column(String(64))
    magic = Column(BigInteger)
    volume = Column(Float)
    price = Column(Float)
    profit = Column(Float) # Account currency
    swap = Column(Float)
    commission = Column(Float)
    time = Column(DateTime, nullable=False) # UTC
    received_at = Column(DateTime, default=datetime.datetime.utcnow)

class AccountSnapshot(Base):
    """Balance and equity of a Master (V2ACC) or Slave (ACC) account, the last one of each hour."""
    __tablename__ = "account_snapshots"
    __table_args__ = (
        UniqueConstraint("kind", "owner_id", "login", "hour", name="uq_account_snapshots_hour"),
        Index("ix_account_snapshots_series", "kind", "owner_id", "hour"),
    )

    id = Column(BigIntPK, primary_key=True)
    kind = Column(String(8), nullable=False) # master: owner_id is the manager; slave: owner_id is the license
    owner_id = Column(Integer, nullable=False)
    login = Column(BigInteger, nullable=False)
    hour = Column(DateTime, nullable=False) # UTC, truncated to the hour
    balance = Column(Float)
    equity = Column(Float)
    currency = Column(String(8))
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)
