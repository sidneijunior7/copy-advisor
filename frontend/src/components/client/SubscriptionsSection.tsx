import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AlertCircle, ArrowRight, ChevronDown, ChevronRight, Cloud, CreditCard, Monitor, Server, Store } from 'lucide-react';
import api, { type ClientLicense, type MyLicenses } from '../../api';
import { BillingBody } from './BillingCard';
import { HostingBillingBody } from './HostingBilling';
import MySubscriptions, { EmailReminder } from './MySubscriptions';
import EmptyState from '../EmptyState';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { copyState, needsSetup, validityLabel } from '../../lib/clientLicense';
import { formatMoney, hostingPriceLabel } from '../../lib/money';
import { openBillingPortal } from '../../lib/stripe';
import { billingFocusFrom } from '../../lib/billingLinks';
import { formatDate, parseUtc } from '../../lib/utils';

const licenseName = (l: ClientLicense) => l.portfolio.name ?? `Portfólio #${l.portfolio.id}`;

const isPortfolioActive = (l: ClientLicense) =>
    Boolean(l.billing && l.billing.renewing && !l.billing.cancel_at_period_end);

const isHostingActive = (l: ClientLicense) =>
    Boolean(l.hosting && !l.hosting.billing.exempt && l.hosting.billing.renewing && !l.hosting.billing.cancel_at_period_end);

const isPortfolioCancelled = (l: ClientLicense) =>
    Boolean(l.billing && (!l.billing.renewing || l.billing.cancel_at_period_end));

const isHostingCancelled = (l: ClientLicense) =>
    Boolean(l.hosting && !l.hosting.billing.exempt && (!l.hosting.billing.renewing || l.hosting.billing.cancel_at_period_end));

export default function SubscriptionsSection() {
    const [data, setData] = useState<MyLicenses | null>(null);
    const [failed, setFailed] = useState(false);
    const [reload, setReload] = useState(0);
    const refresh = () => setReload(n => n + 1);
    const [params] = useSearchParams();
    const [target] = useState(() => billingFocusFrom(params));
    const focusedSubId = Number(params.get('assinatura')) || target?.subscription || null;

    useEffect(() => {
        api.get<MyLicenses>('/me/licenses')
            .then(res => { setData(res.data); setFailed(false); })
            .catch(e => { console.error(e); setFailed(true); });
    }, [reload]);

    const licenses = data?.licenses ?? [];
    const billingLicenses = licenses.filter(l => l.billing || (l.hosting && !l.hosting.billing.exempt));
    const otherLicenses = licenses.filter(l => !l.billing && !(l.hosting && !l.hosting.billing.exempt));
    const hasPortal = billingLicenses.some(l => l.billing || l.hosting?.billing.status);

    const activeItems = billingLicenses.filter(l => isPortfolioActive(l) || isHostingActive(l));
    const cancelledItems = billingLicenses.filter(l => isPortfolioCancelled(l) || isHostingCancelled(l));
    const cancelledCount = cancelledItems.reduce(
        (acc, l) => acc + (isPortfolioCancelled(l) ? 1 : 0) + (isHostingCancelled(l) ? 1 : 0),
        0,
    );
    const openCancelled = Boolean(
        focusedSubId && cancelledItems.some(l => isPortfolioCancelled(l) && l.billing?.subscription_id === focusedSubId),
    );

    let activeCount = 0;
    const totalsByCurrency: Record<string, number> = {};
    let earliestChargeMs: number | null = null;
    let earliestChargeRaw: string | null = null;

    const considerDate = (iso: string | null | undefined) => {
        if (!iso) return;
        const ms = parseUtc(iso).getTime();
        if (Number.isNaN(ms)) return;
        if (earliestChargeMs === null || ms < earliestChargeMs) {
            earliestChargeMs = ms;
            earliestChargeRaw = iso;
        }
    };

    for (const l of activeItems) {
        if (isPortfolioActive(l) && l.billing) {
            activeCount += 1;
            considerDate(l.billing.period_end);
            if (l.billing.plan) {
                const amount = l.billing.plan.price * (l.billing.plan.per_contract ? l.billing.quantity : 1);
                const monthly = l.billing.plan.days > 0 ? amount * (30 / l.billing.plan.days) : amount;
                totalsByCurrency[l.billing.plan.currency] = (totalsByCurrency[l.billing.plan.currency] ?? 0) + monthly;
            }
        }
        if (isHostingActive(l) && l.hosting) {
            activeCount += 1;
            considerDate(l.hosting.billing.period_end);
            if (data?.hosting_price) {
                const hp = data.hosting_price;
                const monthly = hp.days > 0 ? hp.price * (30 / hp.days) : hp.price;
                totalsByCurrency[hp.currency] = (totalsByCurrency[hp.currency] ?? 0) + monthly;
            }
        }
    }

    const formattedTotals = Object.entries(totalsByCurrency).map(([cur, val]) => formatMoney(val, cur));

    return (
        <div className="space-y-6">
            <EmailReminder />

            {data === null ? (
                <div className="space-y-4">
                    <div className="h-24 animate-pulse rounded-2xl border border-border/60 bg-card" />
                    <div className="h-40 animate-pulse rounded-2xl border border-border/60 bg-card" />
                    {failed && (
                        <p className="text-sm text-muted-foreground">Não foi possível carregar suas assinaturas.</p>
                    )}
                </div>
            ) : billingLicenses.length === 0 && otherLicenses.length === 0 ? (
                <div className="rounded-2xl border border-border/80 bg-card">
                    <EmptyState
                        icon={<Store />}
                        title="Nenhuma assinatura ativa"
                        description="Quando você assinar um portfólio ou ativar um acesso grátis, gerencie seus planos e cobranças por aqui."
                        action={<Link to="/marketplace"><Button><Store /> Explorar portfólios</Button></Link>}
                    />
                </div>
            ) : (
                <>
                    {/* Monthly Summary Strip */}
                    {billingLicenses.length > 0 && (
                        <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border/80 bg-card p-5">
                            <div className="space-y-1">
                                <p className="text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground">
                                    Estimativa mensal
                                </p>
                                <p className="font-spartan text-2xl font-bold tracking-tight tabular-nums sm:text-3xl">
                                    {formattedTotals.length > 0 ? `${formattedTotals.join(' + ')} / mês` : 'Nenhuma renovação ativa'}
                                </p>
                                <p className="text-xs text-muted-foreground">
                                    {activeCount} {activeCount === 1 ? 'assinatura ativa' : 'assinaturas ativas'}
                                    {earliestChargeRaw && ` · próxima cobrança em ${formatDate(earliestChargeRaw)}`}
                                </p>
                            </div>
                            {hasPortal && (
                                <Button variant="outline" onClick={openBillingPortal}>
                                    <CreditCard /> Cartão e faturas
                                </Button>
                            )}
                        </section>
                    )}

                    {/* Pending checkout / manager approval requests (only when pending exists) */}
                    <MySubscriptions />

                    {/* Active Subscriptions Only */}
                    {activeItems.length > 0 ? (
                        <div className="space-y-4">
                            {activeItems.map(l => {
                                const portfolioActive = isPortfolioActive(l);
                                const hostingActive = isHostingActive(l);
                                const canOfferHosting = !l.hosting
                                    && data.hosting_available
                                    && data.hosting_room
                                    && data.hosting_price
                                    && l.valid
                                    && l.mt5_login != null
                                    && !needsSetup(l);

                                // Case B: Portfolio was cancelled, only Hosting remains active
                                if (!portfolioActive && hostingActive && l.hosting) {
                                    return (
                                        <section
                                            key={l.id}
                                            className="overflow-hidden rounded-2xl border border-border/80 bg-card"
                                        >
                                            <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border/60 px-5 py-4">
                                                <div className="min-w-0">
                                                    <h2 className="truncate text-base font-semibold tracking-tight text-foreground">
                                                        Hospedagem na nuvem · Conta MT5 {l.mt5_login ?? '—'}
                                                    </h2>
                                                    <p className="text-xs text-muted-foreground">
                                                        Vinculada a {licenseName(l)}
                                                    </p>
                                                </div>
                                                <Link
                                                    to={`/client/licenses/${l.id}`}
                                                    className="inline-flex shrink-0 items-center gap-0.5 text-xs font-medium text-primary hover:underline"
                                                >
                                                    Ver cópia <ChevronRight className="size-3.5" />
                                                </Link>
                                            </header>

                                            <div className="space-y-4 p-5">
                                                <div className="flex items-start gap-2 rounded-xl border border-warning/35 bg-warning/5 p-3 text-xs text-muted-foreground">
                                                    <AlertCircle className="mt-0.5 size-4 shrink-0 text-warning" />
                                                    <span>
                                                        A assinatura de <strong className="text-foreground">{licenseName(l)}</strong> foi cancelada, mas esta hospedagem continua ativa separadamente. Cancele abaixo se não for mais usar este servidor.
                                                    </span>
                                                </div>
                                                <HostingBillingBody
                                                    licenseId={l.id}
                                                    billing={l.hosting.billing}
                                                    price={data.hosting_price}
                                                    onChanged={refresh}
                                                    compact
                                                    hidePortalButton
                                                />
                                            </div>
                                        </section>
                                    );
                                }

                                // Case A: Active portfolio (with optional active/exempt/local hosting)
                                const cardTotals: Record<string, number> = {};
                                if (l.billing?.plan) {
                                    const amt = l.billing.plan.price * (l.billing.plan.per_contract ? l.billing.quantity : 1);
                                    const m = l.billing.plan.days > 0 ? amt * (30 / l.billing.plan.days) : amt;
                                    cardTotals[l.billing.plan.currency] = (cardTotals[l.billing.plan.currency] ?? 0) + m;
                                }
                                if (hostingActive && data.hosting_price) {
                                    const hp = data.hosting_price;
                                    const m = hp.days > 0 ? hp.price * (30 / hp.days) : hp.price;
                                    cardTotals[hp.currency] = (cardTotals[hp.currency] ?? 0) + m;
                                }
                                const cardKeys = Object.keys(cardTotals);
                                const cardMonthly = cardKeys.length === 1
                                    ? `${formatMoney(cardTotals[cardKeys[0]], cardKeys[0])}/mês`
                                    : null;

                                return (
                                    <section
                                        key={l.id}
                                        className="overflow-hidden rounded-2xl border border-border/80 bg-card"
                                    >
                                        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border/60 px-5 py-4">
                                            <div className="min-w-0">
                                                <h2 className="truncate text-base font-semibold tracking-tight text-foreground">
                                                    {licenseName(l)}
                                                </h2>
                                                <p className="text-xs text-muted-foreground">
                                                    {[l.manager && `por ${l.manager}`, l.mt5_login != null && `Conta MT5 ${l.mt5_login}`]
                                                        .filter(Boolean)
                                                        .join(' · ') || 'Conta ainda não conectada'}
                                                </p>
                                            </div>

                                            <div className="flex shrink-0 items-center gap-3">
                                                {cardMonthly && (
                                                    <span className="font-mono text-xs font-semibold text-foreground tabular-nums">
                                                        {cardMonthly}
                                                    </span>
                                                )}
                                                <Link
                                                    to={`/client/licenses/${l.id}`}
                                                    className="inline-flex items-center gap-0.5 text-xs font-medium text-primary hover:underline"
                                                >
                                                    Ver cópia <ChevronRight className="size-3.5" />
                                                </Link>
                                            </div>
                                        </header>

                                        <div className="divide-y divide-border/60">
                                            {l.billing && (
                                                <div className="p-5">
                                                    <BillingBody
                                                        id={`assinatura-${l.billing.subscription_id}`}
                                                        focus={focusedSubId === l.billing.subscription_id ? (target?.focus ?? null) : null}
                                                        billing={l.billing}
                                                        onChanged={refresh}
                                                        compact
                                                        hidePortalButton
                                                        licenseId={l.id}
                                                        hasActivePaidHosting={hostingActive}
                                                    />
                                                </div>
                                            )}

                                            {hostingActive && l.hosting && (
                                                <div className="p-5">
                                                    <HostingBillingBody
                                                        licenseId={l.id}
                                                        billing={l.hosting.billing}
                                                        price={data.hosting_price}
                                                        onChanged={refresh}
                                                        compact
                                                        hidePortalButton
                                                    />
                                                </div>
                                            )}

                                            {l.hosting?.billing.exempt && (
                                                <div className="flex items-center gap-2 px-5 py-3.5 text-xs text-muted-foreground">
                                                    <Server className="size-3.5 text-success" />
                                                    <span>Hospedagem na nuvem incluída, sem cobrança adicional.</span>
                                                </div>
                                            )}

                                            {canOfferHosting && data.hosting_price && (
                                                <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5 text-xs text-muted-foreground">
                                                    <span className="inline-flex items-center gap-1.5">
                                                        <Monitor className="size-3.5" /> Rodando no seu computador
                                                    </span>
                                                    <Link to={`/client/licenses/${l.id}?hospedar=1`} className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
                                                        <Cloud className="size-3.5" /> Ativar na nuvem ({hostingPriceLabel(data.hosting_price)})
                                                    </Link>
                                                </div>
                                            )}
                                        </div>
                                    </section>
                                );
                            })}
                        </div>
                    ) : billingLicenses.length > 0 && (
                        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border/70 bg-card/60 px-5 py-4 text-sm">
                            <p className="text-muted-foreground">Nenhuma assinatura ativa no momento.</p>
                            <Link to="/marketplace" className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline">
                                Explorar portfólios <ArrowRight className="size-3.5" />
                            </Link>
                        </div>
                    )}

                    {/* Free promo accesses or manually-approved licenses */}
                    {otherLicenses.length > 0 && (
                        <section className="overflow-hidden rounded-2xl border border-border/80 bg-card">
                            <header className="border-b border-border/60 px-5 py-4">
                                <h2 className="text-sm font-semibold text-foreground">Acessos grátis e outros planos</h2>
                                <p className="text-xs text-muted-foreground">
                                    Cópias liberadas por código promocional ou aprovação direta do trader.
                                </p>
                            </header>
                            <ul className="divide-y divide-border/60">
                                {otherLicenses.map(l => {
                                    const state = copyState(l);
                                    return (
                                        <li key={l.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 text-sm">
                                            <div className="min-w-0 space-y-0.5">
                                                <div className="flex flex-wrap items-center gap-2">
                                                    <span className="font-medium text-foreground">{licenseName(l)}</span>
                                                    <Badge variant={state.variant}>{state.label}</Badge>
                                                </div>
                                                <p className="text-xs text-muted-foreground">
                                                    {l.mt5_login != null ? `Conta MT5 ${l.mt5_login} · ` : ''}
                                                    {validityLabel(l)}
                                                </p>
                                            </div>
                                            <Link to={`/client/licenses/${l.id}`} className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">
                                                {l.promo ? 'Assinar ou abrir' : 'Abrir'} <ArrowRight className="size-3.5" />
                                            </Link>
                                        </li>
                                    );
                                })}
                            </ul>
                        </section>
                    )}

                    {/* Cancelled / Ended Subscriptions Submenu */}
                    {cancelledItems.length > 0 && (
                        <details open={openCancelled} className="group rounded-2xl border border-border/70 bg-card/50">
                            <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-4 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground [&::-webkit-details-marker]:hidden">
                                <span>
                                    Assinaturas canceladas{' '}
                                    <span className="font-mono text-xs">({cancelledCount})</span>
                                </span>
                                <ChevronDown className="size-4 transition-transform duration-200 group-open:rotate-180" />
                            </summary>
                            <div className="divide-y divide-border/60 border-t border-border/60">
                                {cancelledItems.map(l => {
                                    const showPortfolio = isPortfolioCancelled(l) && l.billing;
                                    const showHosting = isHostingCancelled(l) && l.hosting;
                                    return (
                                        <div key={`cancelled-${l.id}`} className="space-y-4 p-5">
                                            <div className="flex flex-wrap items-start justify-between gap-2">
                                                <div className="min-w-0">
                                                    <p className="truncate text-sm font-semibold text-foreground">{licenseName(l)}</p>
                                                    <p className="text-xs text-muted-foreground">
                                                        {l.mt5_login != null ? `Conta MT5 ${l.mt5_login}` : 'Sem conta conectada'}
                                                    </p>
                                                </div>
                                                <Link
                                                    to={`/client/licenses/${l.id}`}
                                                    className="inline-flex items-center gap-0.5 text-xs font-medium text-primary hover:underline"
                                                >
                                                    Ver cópia <ChevronRight className="size-3.5" />
                                                </Link>
                                            </div>

                                            {showPortfolio && l.billing && (
                                                <BillingBody
                                                    id={`assinatura-${l.billing.subscription_id}`}
                                                    focus={focusedSubId === l.billing.subscription_id ? (target?.focus ?? null) : null}
                                                    billing={l.billing}
                                                    onChanged={refresh}
                                                    compact
                                                    hidePortalButton
                                                    licenseId={l.id}
                                                />
                                            )}

                                            {showHosting && l.hosting && (
                                                <div className={showPortfolio ? 'border-t border-border/60 pt-4' : undefined}>
                                                    <HostingBillingBody
                                                        licenseId={l.id}
                                                        billing={l.hosting.billing}
                                                        price={data.hosting_price}
                                                        onChanged={refresh}
                                                        compact
                                                        hidePortalButton
                                                    />
                                                </div>
                                            )}
                                        </div>
                                    );
                                })}
                            </div>
                        </details>
                    )}

                    {billingLicenses.length > 0 && (
                        <details className="group rounded-2xl border border-border/70 bg-card/50">
                            <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-3.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground [&::-webkit-details-marker]:hidden">
                                <span>Dúvidas sobre cobrança e cancelamento</span>
                                <ChevronDown className="size-4 transition-transform duration-200 group-open:rotate-180" />
                            </summary>
                            <ul className="space-y-1.5 border-t border-border/60 px-5 py-3.5 text-xs text-muted-foreground">
                                <li>• <strong>Pausar a cópia não cancela a assinatura:</strong> para interromper cobranças, cancele o plano aqui.</li>
                                <li>• <strong>Ao cancelar, você não perde o que já pagou:</strong> a cópia continua funcionando até o fim do período atual.</li>
                                <li>• <strong>Portfólio e hospedagem são assinaturas independentes:</strong> se não for mais usar nenhum dos dois, cancele ambos.</li>
                            </ul>
                        </details>
                    )}
                </>
            )}
        </div>
    );
}
