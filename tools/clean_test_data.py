"""
Takes the test users and accounts out of the Mirror's database, once, before the launch. What stays is named, never
guessed: every user not in --keep goes, with all that hangs on it. Portfolios of kept traders stay unless left out of
--keep-portfolios; on the ones that stay, only the test clients' licenses and copies go, the track record and the
homologation stay (a test account inside the track record: clear_test_history.py).

    python tools/clean_test_data.py list                                  users and portfolios, read only
    python tools/clean_test_data.py plan --keep 1,2 [--keep-portfolios 3,4]   what would go, read only
    python tools/clean_test_data.py plan --keep 1,2 ... --apply           takes it out, in one transaction
    python tools/clean_test_data.py plan --drop 5,6 [--apply]             the other way: only these users go

--drop-unclaimed also takes the kept portfolios' licenses that were never linked to a client account.

DATABASE_URL picks the database, as for the API. Take a backup first (pg_dump): there is no undo. Run it with the
market closed: a test license that still has a copy open loses it. Stripe is not touched: a subscription still
renewing there keeps charging, so the plan lists them and --apply refuses until they are cancelled in Stripe or
--stripe-checked says they are test-mode leftovers. Hosted terminals of the removed licenses are stopped by their pod
at its next sync. Restart the API and the hub afterwards, so that no cache holds a removed license.
"""
import argparse
import os
import sys
from collections import Counter
from typing import Dict, Iterable, List, Set

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import or_  # noqa: E402

import database  # noqa: E402
import deletion  # noqa: E402
import models  # noqa: E402
import payments  # noqa: E402

M = models


def ids(arg: str) -> Set[int]:
    try:
        return {int(x) for x in arg.split(",") if x.strip()}
    except ValueError:
        sys.exit(f"Not a list of ids: {arg}")


def show_list(db):
    lic_by_client = Counter(c for (c,) in db.query(M.License.client_user_id).filter(M.License.client_user_id.isnot(None)))
    port_by_owner = Counter(o for (o,) in db.query(M.Portfolio.user_id))
    print("USERS  id | role | status | created | email | name | portfolios | licenses")
    for u in db.query(M.User).order_by(M.User.id):
        print(f"  {u.id:>4} | {u.role:<7} | {u.status or '':<8} | {u.created_at:%Y-%m-%d} | {u.email} | {u.name or '-'}"
              f" | {port_by_owner.get(u.id, 0)} | {lic_by_client.get(u.id, 0)}")
    lic_by_port = Counter(p for (p,) in db.query(M.License.portfolio_id).filter(M.License.portfolio_id.isnot(None)))
    listing = {l.portfolio_id: l for l in db.query(M.Listing)}
    print("\nPORTFOLIOS  id | owner | name | listing (status) | licenses | track record | homologation")
    for p in db.query(M.Portfolio).order_by(M.Portfolio.id):
        l = listing.get(p.id)
        track = db.query(M.PortfolioTrade).filter(M.PortfolioTrade.portfolio_id == p.id).count()
        homol = db.query(M.IncubationTrade).filter(M.IncubationTrade.portfolio_id == p.id).count()
        print(f"  {p.id:>4} | {p.user_id} | {p.name} | {f'{l.slug} ({l.status})' if l else '-'}"
              f" | {lic_by_port.get(p.id, 0)} | {track} | {homol}")


class Cleaner:
    """Finds, then deletes children first. Counts per table, for the plan and for the record."""

    def __init__(self, db, keep_users: Set[int], keep_portfolios: Set[int] = None, drop_unclaimed: bool = False):
        self.db = db
        all_users = {u.id: u for u in db.query(M.User)}
        missing = keep_users - set(all_users)
        if missing:
            sys.exit(f"No such users: {sorted(missing)}")
        self.users = {i: u for i, u in all_users.items() if i not in keep_users}
        self.kept_users = {all_users[i] for i in keep_users}
        portfolios = {p.id: p for p in db.query(M.Portfolio)}
        if keep_portfolios is None:  # The kept traders keep all of theirs
            keep_portfolios = {i for i, p in portfolios.items() if p.user_id in keep_users}
        missing = keep_portfolios - set(portfolios)
        if missing:
            sys.exit(f"No such portfolios: {sorted(missing)}")
        orphan = [i for i in keep_portfolios if portfolios[i].user_id not in keep_users]
        if orphan:
            sys.exit(f"Portfolios {orphan} are kept but their trader is not: keep the trader too")
        self.portfolios = {i: p for i, p in portfolios.items() if i not in keep_portfolios}
        self.kept_portfolios = keep_portfolios
        uid, pid = set(self.users), set(self.portfolios)

        strategies = {s.id for s in db.query(M.Strategy).filter(M.Strategy.user_id.in_(uid))} if uid else set()
        self.strategies = strategies
        # Licenses that go besides the removed portfolios' own: a removed client's on a kept portfolio, and the
        # single-strategy ones of removed strategies
        conds = []
        if uid:
            conds.append(M.License.client_user_id.in_(uid))
        if strategies:
            conds.append(M.License.strategy_id.in_(strategies))
        extra = db.query(M.License).filter(or_(*conds)).all() if conds else []
        self.licenses = [l for l in extra if l.portfolio_id not in pid]
        # Unclaimed licenses on kept portfolios (made by the trader, never linked to an account): listed, and gone
        # only with --drop-unclaimed
        self.unclaimed = (db.query(M.License).filter(M.License.portfolio_id.in_(keep_portfolios),
                                                     M.License.client_user_id.is_(None)).all() if keep_portfolios else [])
        if drop_unclaimed:
            self.licenses += self.unclaimed
            self.unclaimed = []
        self.counts: Dict[str, int] = Counter()

    # --- What to check before ---

    def stripe_live(self) -> List[str]:
        uid, pid = set(self.users), set(self.portfolios)
        lic_ids = [l.id for l in self.licenses]
        if pid:
            lic_ids += [i for (i,) in self.db.query(M.License.id).filter(M.License.portfolio_id.in_(pid))]
        listing_ids = [l.id for l in self.db.query(M.Listing).filter(M.Listing.portfolio_id.in_(pid))] if pid else []
        out = []
        conds = []
        if uid:
            conds.append(M.Subscription.client_user_id.in_(uid))
        if listing_ids:
            conds.append(M.Subscription.listing_id.in_(listing_ids))
        if conds:
            for s in self.db.query(M.Subscription).filter(or_(*conds), M.Subscription.stripe_status.in_(payments.RENEWING)):
                out.append(f"subscription {s.id} ({s.stripe_subscription_id}, {s.stripe_status}) of user {s.client_user_id}")
        if lic_ids:
            for t in self.db.query(M.HostedTerminal).filter(M.HostedTerminal.license_id.in_(lic_ids),
                                                             M.HostedTerminal.stripe_status.in_(payments.RENEWING)):
                out.append(f"hosting {t.id} ({t.stripe_subscription_id}, {t.stripe_status}) of license {t.license_id}")
        return out

    # --- Deleting ---

    def _del(self, table: str, query) -> int:
        n = query.delete(synchronize_session=False)
        self.counts[table] += n
        return n

    def _licenses(self, lics: Iterable[M.License]):
        """A license and what its copies left. Executions go only for an account no kept license still copies to."""
        q, db = self.db.query, self.db
        lics = list(lics)
        if not lics:
            return
        lic_ids = [l.id for l in lics]
        self._del("promo_redemptions", q(M.PromoRedemption).filter(M.PromoRedemption.license_id.in_(lic_ids)))
        # A subscription points at its license: those go with it, the others of a removed client go in _users
        self._del("subscriptions", q(M.Subscription).filter(M.Subscription.license_id.in_(lic_ids)))
        self._del("hosted_terminals", q(M.HostedTerminal).filter(M.HostedTerminal.license_id.in_(lic_ids)))
        self._del("account_snapshots", q(M.AccountSnapshot).filter(M.AccountSnapshot.kind == "slave",
                                                                    M.AccountSnapshot.owner_id.in_(lic_ids)))
        for l in lics:
            if l.client_mt5_login is None:
                continue
            still = (q(M.License).filter(M.License.id.notin_(lic_ids), M.License.portfolio_id == l.portfolio_id,
                                         M.License.client_mt5_login == l.client_mt5_login).count())
            if not still:
                self._del("executions", q(M.Execution).filter(
                    M.Execution.portfolio_id == l.portfolio_id if l.portfolio_id is not None else M.Execution.portfolio_id.is_(None),
                    M.Execution.mt5_login == l.client_mt5_login))
        self._del("licenses", q(M.License).filter(M.License.id.in_(lic_ids)))
        db.flush()

    def _portfolios(self):
        q = self.db.query
        for p in list(self.portfolios.values()):
            listing = q(M.Listing).filter(M.Listing.portfolio_id == p.id).first()
            s = deletion.summary(self.db, p)
            if listing is not None:  # deletion.delete leaves the checkout leads, which point at the listing
                self._del("checkout_leads", q(M.CheckoutLead).filter(M.CheckoutLead.listing_id == listing.id))
                self.counts["listings"] += 1
                self.counts["promo_codes"] += s["codes"]
                self.counts["subscriptions"] += s["requests"]
            self.counts["portfolios"] += 1
            self.counts["licenses"] += s["licenses"]
            self.counts["portfolio_trades"] += s["track_record"]
            self.counts["incubation_trades"] += s["homologation"]
            deletion.delete(self.db, p)  # Detaches what this session had loaded

    def _users(self):
        q, db = self.db.query, self.db
        uid = list(self.users)
        if not uid:
            return
        emails = [u.email for u in self.users.values() if u.email]
        self._del("promo_redemptions", q(M.PromoRedemption).filter(M.PromoRedemption.user_id.in_(uid)))
        self._del("subscriptions", q(M.Subscription).filter(M.Subscription.client_user_id.in_(uid)))
        if emails:
            self._del("checkout_leads", q(M.CheckoutLead).filter(M.CheckoutLead.email.in_(emails)))
        self._del("access_logs", q(M.AccessLog).filter(M.AccessLog.user_id.in_(uid)))
        self._del("user_tokens", q(M.UserToken).filter(M.UserToken.user_id.in_(uid)))
        self._del("edu_progress", q(M.EduProgress).filter(M.EduProgress.user_id.in_(uid)))
        # A removed trader's own lessons, with everybody's progress on them
        modules = [m for (m,) in q(M.EduModule.id).filter(M.EduModule.manager_id.in_(uid))]
        if modules:
            lessons = [l for (l,) in q(M.EduLesson.id).filter(M.EduLesson.module_id.in_(modules))]
            if lessons:
                self._del("edu_progress", q(M.EduProgress).filter(M.EduProgress.lesson_id.in_(lessons)))
                self._del("edu_lessons", q(M.EduLesson).filter(M.EduLesson.id.in_(lessons)))
            self._del("edu_modules", q(M.EduModule).filter(M.EduModule.id.in_(modules)))
        self._del("edu_faqs", q(M.EduFaq).filter(M.EduFaq.manager_id.in_(uid)))
        # A removed trader's side of the copy: Master keys, accounts, positions with their signals, deals, balances
        positions = q(M.MasterPosition.id).filter(M.MasterPosition.manager_id.in_(uid))
        self._del("signals", q(M.Signal).filter(M.Signal.master_position_id.in_(positions.scalar_subquery())))
        self._del("portfolio_trades", q(M.PortfolioTrade).filter(M.PortfolioTrade.manager_id.in_(uid)))
        self._del("master_positions", q(M.MasterPosition).filter(M.MasterPosition.manager_id.in_(uid)))
        self._del("master_deals", q(M.MasterDeal).filter(M.MasterDeal.manager_id.in_(uid)))
        self._del("master_accounts", q(M.MasterAccount).filter(M.MasterAccount.manager_id.in_(uid)))
        self._del("master_keys", q(M.MasterKey).filter(M.MasterKey.user_id.in_(uid)))
        self._del("account_snapshots", q(M.AccountSnapshot).filter(M.AccountSnapshot.kind == "master",
                                                                    M.AccountSnapshot.owner_id.in_(uid)))
        if self.strategies:
            db.execute(M.portfolio_items.delete().where(M.portfolio_items.c.strategy_id.in_(self.strategies)))
            self._del("strategies", q(M.Strategy).filter(M.Strategy.id.in_(self.strategies)))
        self._del("users", q(M.User).filter(M.User.id.in_(uid)))

    def run(self):
        self._licenses(self.licenses)
        self._portfolios()
        self._users()
        self.db.flush()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["list", "plan"])
    ap.add_argument("--keep", help="ids of the users that stay (the rest goes)")
    ap.add_argument("--drop", help="ids of the users that go (everybody else stays); instead of --keep")
    ap.add_argument("--keep-portfolios", help="ids of the portfolios that stay; default: every portfolio of a kept user")
    ap.add_argument("--drop-unclaimed", action="store_true", help="also the kept portfolios' licenses never linked to an account")
    ap.add_argument("--apply", action="store_true", help="delete, in one transaction")
    ap.add_argument("--stripe-checked", action="store_true", help="the renewing Stripe items listed are test-mode leftovers")
    args = ap.parse_args()

    print(f"Database: {database.engine.url.render_as_string(hide_password=True)}\n")
    db = database.SessionLocal()
    try:
        if args.mode == "list":
            show_list(db)
            return
        if bool(args.keep) == bool(args.drop):
            sys.exit("Name either --keep (the users that stay) or --drop (the users that go)")
        if args.drop:
            everyone = {i for (i,) in db.query(M.User.id)}
            drop = ids(args.drop)
            if drop - everyone:
                sys.exit(f"No such users: {sorted(drop - everyone)}")
            keep = everyone - drop
        else:
            keep = ids(args.keep)
        c = Cleaner(db, keep, ids(args.keep_portfolios) if args.keep_portfolios else None, args.drop_unclaimed)
        if args.drop:
            print(f"STAY  users: the other {len(c.kept_users)}")
        else:
            print(f"STAY  users: {', '.join(f'{u.id} {u.email} ({u.role})' for u in sorted(c.kept_users, key=lambda u: u.id))}")
        print(f"      portfolios: {sorted(c.kept_portfolios) or '-'}")
        print(f"GO    {len(c.users)} user(s):")
        for u in sorted(c.users.values(), key=lambda u: u.id):
            print(f"        {u.id:>4} {u.role:<7} {u.email}")
        print(f"      {len(c.portfolios)} portfolio(s): " + (", ".join(f"{p.id} {p.name}" for p in c.portfolios.values()) or "-"))
        print(f"      {len(c.licenses)} license(s) on kept portfolios: " + (", ".join(f"{l.id} (login {l.client_mt5_login})" for l in c.licenses) or "-"))
        if c.unclaimed:
            print(f"NOTE  {len(c.unclaimed)} unclaimed license(s) on kept portfolios stay (never linked to an account; --drop-unclaimed takes them): "
                  + ", ".join(f"{l.id} (login {l.client_mt5_login})" for l in c.unclaimed))
        live = c.stripe_live()
        if live:
            print("\nSTRIPE still renewing (cancel in Stripe, or --stripe-checked if test-mode):")
            for line in live:
                print(f"        {line}")

        c.run()  # Inside the transaction, so the counts are exact; rolled back unless --apply
        print("\nRows that go, per table:")
        for table, n in sorted(c.counts.items()):
            if n:
                print(f"  {table:<20} {n}")
        if not args.apply:
            db.rollback()
            print("\nNothing changed. Run again with --apply to delete.")
            return
        if live and not args.stripe_checked:
            db.rollback()
            sys.exit("\nNothing changed: Stripe items are still renewing (see above).")
        db.commit()
        print("\nDeleted. Restart the API and the hub.")
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
