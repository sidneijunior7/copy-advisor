import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ChevronRight, Cloud, CreditCard, Monitor, Server, Store, User } from 'lucide-react';
import api, { type ClientLicense, type MyLicenses } from '../../api';
import Card from '../../components/Card';
import { BillingBody } from '../../components/client/BillingCard';
import { HostingBillingBody } from '../../components/client/HostingBilling';
import MySubscriptions, { EmailReminder } from '../../components/client/MySubscriptions';
import EmptyState from '../../components/EmptyState';
import PageHeader from '../../components/PageHeader';
import { Button } from '../../components/ui/Button';
import { needsSetup } from '../../lib/clientLicense';
import { formatMoney, hostingPriceLabel } from '../../lib/money';
import { openBillingPortal } from '../../lib/stripe';
import { billingFocusFrom } from '../../lib/billingLinks';
import { cn } from '../../lib/utils';

const licenseName = (l: ClientLicense) => l.portfolio.name ?? `Portfólio #${l.portfolio.id}`;

const licenseLink = (l: ClientLicense, label = 'Ver cópia') => (
    <Link to={`/client/licenses/${l.id}`} className="inline-flex items-center gap-0.5 text-xs font-medium text-primary hover:underline">
        {label} <ChevronRight className="size-3.5" />
    </Link>
);

// Unified financial center: portfolio subscription + cloud hosting grouped per account/portfolio
export default function MySubscriptionsPage() {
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
    const hasPortal = billingLicenses.some(l => l.billing || l.hosting?.billing.status);

    // Count active renewing subscriptions and sum monthly equivalents per currency (never mixing currencies)
    let activeCount = 0;
    const totalsByCurrency: Record<string, number> = {};
    for (const l of billingLicenses) {
        if (l.billing?.renewing && !l.billing.cancel_at_period_end) {
            activeCount += 1;
            if (l.billing.plan) {
                const amount = l.billing.plan.price * (l.billing.plan.per_contract ? l.billing.quantity : 1);
                const monthly = l.billing.plan.days > 0 ? amount * (30 / l.billing.plan.days) : amount;
                totalsByCurrency[l.billing.plan.currency] = (totalsByCurrency[l.billing.plan.currency] ?? 0) + monthly;
            }
        }
        if (l.hosting && !l.hosting.billing.exempt && l.hosting.billing.renewing && !l.hosting.billing.cancel_at_period_end) {
            activeCount += 1;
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
            <PageHeader
                title="Assinaturas"
                description="Gerencie seus planos de portfólio e hospedagem, altere o tamanho da cópia, acesse faturas ou cancele quando quiser."
                icon={<CreditCard />}
            >
                {hasPortal && (
                    <Button variant="outline" onClick={openBillingPortal}><CreditCard /> Cartão e faturas</Button>
                )}
            </PageHeader>

            <EmailReminder />

            {data === null ? (
                <p className="text-sm text-muted-foreground">
                    {failed ? 'Não foi possível carregar as assinaturas.' : 'Carregando...'}
                </p>
            ) : billingLicenses.length === 0 ? (
                <div className="panel">
                    <EmptyState
                        icon={<Store />}
                        title="Nenhuma assinatura paga online"
                        description="Quando você assinar um portfólio com cartão, gerencie seus planos e cobranças por aqui."
                        action={<Link to="/marketplace"><Button><Store /> Explorar portfólios</Button></Link>}
                    />
                </div>
            ) : (
                <>
                    <div className="panel flex flex-wrap items-center justify-between gap-4 p-4 text-sm">
                        <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
                            <div>
                                <p className="text-xs text-muted-foreground">Assinaturas ativas</p>
                                <p className="text-base font-bold">{activeCount}</p>
                            </div>
                            <div>
                                <p className="text-xs text-muted-foreground">Estimativa mensal</p>
                                <p className="text-base font-bold">
                                    {formattedTotals.length > 0 ? `${formattedTotals.join(' + ')} / mês` : 'Nenhuma renovação ativa'}
                                </p>
                            </div>
                        </div>
                        <Link to="/client/account" className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground">
                            <User className="size-3.5" /> Dados da conta e privacidade <ChevronRight className="size-3.5" />
                        </Link>
                    </div>

                    <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                        {billingLicenses.map(l => {
                            const hasPortfolioBilling = Boolean(l.billing);
                            const hasPaidHosting = Boolean(l.hosting && !l.hosting.billing.exempt);
                            const canOfferHosting = !l.hosting && data.hosting_available && data.hosting_room && data.hosting_price && l.valid && l.mt5_login != null && !needsSetup(l);

                            return (
                                <Card
                                    key={l.id}
                                    title={licenseName(l)}
                                    description={[l.manager && `por ${l.manager}`, l.mt5_login != null && `conta MT5 ${l.mt5_login}`].filter(Boolean).join(' · ') || undefined}
                                    action={licenseLink(l)}
                                    icon={<CreditCard />}
                                >
                                    <div>
                                        {l.billing && (
                                            <BillingBody
                                                id={`assinatura-${l.billing.subscription_id}`}
                                                focus={focusedSubId === l.billing.subscription_id ? (target?.focus ?? null) : null}
                                                billing={l.billing}
                                                onChanged={refresh}
                                            />
                                        )}

                                        {hasPaidHosting && l.hosting && (
                                            <div className={cn(hasPortfolioBilling && 'mt-5 border-t border-border pt-5')}>
                                                <HostingBillingBody
                                                    licenseId={l.id}
                                                    billing={l.hosting.billing}
                                                    price={data.hosting_price}
                                                    onChanged={refresh}
                                                />
                                            </div>
                                        )}

                                        {l.hosting?.billing.exempt && (
                                            <p className={cn('flex items-center gap-2 text-xs text-muted-foreground', hasPortfolioBilling && 'mt-5 border-t border-border pt-4')}>
                                                <Server className="size-4 text-success" /> Hospedagem na nuvem incluída, sem cobrança adicional.
                                            </p>
                                        )}

                                        {canOfferHosting && data.hosting_price && (
                                            <div className={cn('flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground', hasPortfolioBilling && 'mt-5 border-t border-border pt-4')}>
                                                <span className="inline-flex items-center gap-1.5">
                                                    <Monitor className="size-3.5" /> Rodando no seu computador
                                                </span>
                                                <Link to={`/client/licenses/${l.id}?hospedar=1`} className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
                                                    <Cloud className="size-3.5" /> Deixar automático na nuvem ({hostingPriceLabel(data.hosting_price)})
                                                </Link>
                                            </div>
                                        )}
                                    </div>
                                </Card>
                            );
                        })}
                    </div>
                </>
            )}

            <MySubscriptions />
        </div>
    );
}
