import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Briefcase, CreditCard, ExternalLink, KeyRound, RefreshCw } from 'lucide-react';
import { toast } from 'sonner';
import api, { type ClientIssue, type MyLicenses, type Subscription } from '../../api';
import Card from '../../components/Card';
import ClientHosting from '../../components/client/ClientHosting';
import ActivationWizard from '../../components/client/ActivationWizard';
import CopyToggle from '../../components/client/CopyToggle';
import ClientPerformance from '../../components/client/ClientPerformance';
import ClientSettingsForm from '../../components/client/ClientSettingsForm';
import { ClientIssues, CopiesTable } from '../../components/client/CopiesTable';
import EmptyState from '../../components/EmptyState';
import PageHeader from '../../components/PageHeader';
import PlanPicker from '../../components/PlanPicker';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { copyState, needsSetup, onFreeDays, validityLabel } from '../../lib/clientLicense';
import { openCheckout } from '../../lib/stripe';
import { formatMoney, periodLabel } from '../../lib/money';
import { apiError, cn, formatDate, parseUtc } from '../../lib/utils';

const POLL_MS = 15_000;
const MIN_TRIAL_MS = 49 * 3600_000; // Stripe waits for the end only this far ahead (payments.MIN_TRIAL)

const TABS = [
    { id: 'overview', label: 'Resumo' },
    { id: 'performance', label: 'Resultados' },
    { id: 'copies', label: 'Operações' },
    { id: 'issues', label: 'Avisos' },
    { id: 'settings', label: 'Avançado' },
] as const;
type Tab = typeof TABS[number]['id'];

export default function LicenseDetail() {
    const { id } = useParams();
    const [data, setData] = useState<MyLicenses | null>(null);
    const [failed, setFailed] = useState(false);
    const [tab, setTab] = useState<Tab>('overview');
    const [reload, setReload] = useState(0); // Bumped to load again now, after a change
    const refresh = () => setReload(n => n + 1);
    const [renewal, setRenewal] = useState<Subscription | null>(null);
    const [renewing, setRenewing] = useState(false);
    const [planId, setPlanId] = useState<number | null>(null);
    const [issueCount, setIssueCount] = useState(0);
    const [params, setParams] = useSearchParams();
    const [offerOpen] = useState(() => params.get('hospedar') === '1'); // A "yes" to the hosting offer on Subscriptions
    // The activation stays on screen from the first look at a license being set up until the client leaves it;
    // back from the hosting's Checkout, it shows the terminal starting
    const [wizard, setWizard] = useState<boolean | null>(() => (params.get('hospedagem') === 'ok' ? true : null));

    // Back from the hosting's Checkout: the webhook takes it within seconds, sooner than the next poll
    useEffect(() => {
        if (params.get('hospedagem') !== 'ok') return;
        toast.success('Pagamento da hospedagem recebido', { description: 'O terminal liga em instantes. Acompanhe o estado aqui.' });
        const timers = [3_000, 8_000].map(ms => window.setTimeout(refresh, ms));
        setParams({}, { replace: true });
        return () => timers.forEach(t => window.clearTimeout(t));
        // Once, on arrival: clearing the address must not cancel the reloads
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    useEffect(() => {
        const load = () => api.get<MyLicenses>('/me/licenses')
            .then(res => { setData(res.data); setFailed(false); })
            .catch(e => { console.error(e); setFailed(true); });
        load();
        const timer = window.setInterval(load, POLL_MS);
        return () => window.clearInterval(timer);
    }, [reload]);

    const license = data?.licenses.find(l => String(l.id) === id);
    const licenseId = license?.id;
    const setup = license ? needsSetup(license) : false;

    useEffect(() => {
        if (license && wizard === null) setWizard(setup);
    }, [license, wizard, setup]);

    // Faster while waiting on the EA or the terminal to connect
    useEffect(() => {
        if (!wizard) return;
        const timer = window.setInterval(refresh, 5_000);
        return () => window.clearInterval(timer);
    }, [wizard]);

    useEffect(() => {
        if (!licenseId || setup || wizard) return;
        api.get<ClientIssue[]>(`/me/licenses/${licenseId}/issues`, { params: { days: 30 } })
            .then(res => setIssueCount(res.data.length))
            .catch(() => undefined);
    }, [licenseId, setup, wizard, reload]);

    if (!license) {
        return (
            <div className="space-y-6">
                <Link to="/client/licenses" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
                    <ArrowLeft className="size-4" /> Minhas cópias
                </Link>
                {data === null ? (
                    <p className="text-sm text-muted-foreground">{failed ? 'Não foi possível carregar esta cópia.' : 'Carregando...'}</p>
                ) : (
                    <div className="panel">
                        <EmptyState icon={<KeyRound />} title="Cópia não encontrada" description="Ela pode ter sido desvinculada da sua conta." />
                    </div>
                )}
            </div>
        );
    }

    const state = copyState(license);
    const free = onFreeDays(license);
    const choosePlan = license.renew_plans.length > 1;
    const plan = planId ?? license.billing?.plan?.id ?? license.renew_plans[0]?.id ?? null;
    const chargesAtEnd = license.renew_plans.length > 0 && license.expires_at != null
        && parseUtc(license.expires_at).getTime() - Date.now() > MIN_TRIAL_MS;

    const renew = async () => {
        setRenewing(true);
        try {
            const res = await api.post<Subscription>(`/me/licenses/${license.id}/renew`, choosePlan ? { plan_id: plan } : {});
            if (res.data.listing.pay_online) {
                await openCheckout(res.data.id);
                return;
            }
            setRenewal(res.data);
            toast.success('Pedido de renovação enviado', { description: 'O trader estende a validade depois do pagamento.' });
        } catch (e) {
            toast.error(apiError(e, 'Não foi possível pedir a renovação.'));
        } finally {
            setRenewing(false);
        }
    };

    const billing = license.billing;
    const onPer = Boolean(billing?.plans.some(p => p.per_contract) && billing?.plan?.per_contract);
    const billingPrice = billing?.plan
        ? formatMoney(billing.plan.price * (onPer ? billing.quantity : 1), billing.plan.currency)
        : null;
    const billingUntil = billing?.period_end ? formatDate(billing.period_end) : null;
    const billingStatus = !billing ? null
        : billing.status === 'past_due' ? { variant: 'destructive' as const, label: 'Cobrança falhou' }
            : billing.cancel_at_period_end ? { variant: 'warning' as const, label: 'Cancelada' }
                : { variant: 'success' as const, label: 'Ativa' };

    return (
        <div className="space-y-6">
            <Link to="/client/licenses" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
                <ArrowLeft className="size-4" /> Minhas cópias
            </Link>
            <PageHeader
                title={license.portfolio.name ?? `Portfólio #${license.portfolio.id}`}
                description={`${license.mt5_login != null ? `Conta MT5 ${license.mt5_login}` : 'Sem conta MT5 ainda'}${license.manager ? ` · por ${license.manager}` : ''}`}
                icon={<Briefcase />}
            >
                <div className="flex flex-wrap items-center gap-3">
                    {!setup && (
                        <CopyToggle
                            variant="button"
                            licenseId={license.id}
                            isPaused={Boolean(license.is_paused)}
                            disabled={!license.valid}
                            traderName={license.portfolio.name ?? undefined}
                            onChanged={refresh}
                        />
                    )}
                    <Badge variant={state.variant} className="text-sm">{state.label}</Badge>
                </div>
            </PageHeader>

            {(setup || wizard) && data && (
                <ActivationWizard license={license} data={data} onChanged={refresh} onDone={() => setWizard(false)} />
            )}

            {!setup && !wizard && <>
            <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-border scrollbar-none">
                {TABS.map(t => (
                    <button
                        key={t.id}
                        role="tab"
                        aria-selected={tab === t.id}
                        onClick={() => setTab(t.id)}
                        className={cn('inline-flex items-center whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium transition-colors',
                            tab === t.id ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground')}
                    >
                        {t.label}
                        {t.id === 'issues' && issueCount > 0 && (
                            <span className="ml-1.5 rounded-full bg-warning/20 px-1.5 py-0.5 text-[11px] font-semibold text-warning">
                                {issueCount}
                            </span>
                        )}
                    </button>
                ))}
            </div>

            {tab === 'overview' && (
                <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-2">
                    <div className="space-y-6">
                        <Card title="Resumo da cópia" icon={<Briefcase />}>
                            <div className="space-y-4">
                                <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-secondary/30 p-3 text-sm">
                                    <Badge variant={state.variant}>{state.label}</Badge>
                                    {state.detail && <span className="text-xs text-muted-foreground">{state.detail}</span>}
                                </div>

                                <dl className="grid grid-cols-2 gap-4 text-sm">
                                    <div>
                                        <dt className="text-xs text-muted-foreground">Conta MT5</dt>
                                        <dd className="font-mono font-semibold">{license.mt5_login ?? '—'}</dd>
                                    </div>
                                    <div>
                                        <dt className="text-xs text-muted-foreground">Limite por estratégia</dt>
                                        <dd className="font-mono">{license.max_lots.toLocaleString('pt-BR', { minimumFractionDigits: 2 })} lotes</dd>
                                    </div>
                                    <div>
                                        <dt className="text-xs text-muted-foreground">Validade</dt>
                                        <dd>{validityLabel(license)}</dd>
                                    </div>
                                    <div>
                                        <dt className="text-xs text-muted-foreground">Onde copia</dt>
                                        <dd>{license.hosting ? 'Na nuvem' : 'No seu computador'}</dd>
                                    </div>
                                </dl>

                                <button
                                    type="button"
                                    onClick={() => setTab('settings')}
                                    className="text-xs font-medium text-primary hover:underline"
                                >
                                    Ajustes avançados (tamanho e símbolos) →
                                </button>
                            </div>

                            {!license.billing?.renewing && (
                                <div className="mt-4 space-y-3 border-t border-border pt-4">
                                    {renewal ? (
                                        <div className="flex flex-wrap items-center gap-2">
                                            <p className="text-sm text-muted-foreground">Renovação pedida.</p>
                                            {renewal.listing.checkout_url && (
                                                <a href={renewal.listing.checkout_url} target="_blank" rel="noopener noreferrer">
                                                    <Button size="sm"><ExternalLink /> Pagar</Button>
                                                </a>
                                            )}
                                        </div>
                                    ) : (
                                        <>
                                            {choosePlan && <PlanPicker plans={license.renew_plans} value={plan} onChange={setPlanId} name={`renovar-${license.id}`} />}
                                            {(() => {
                                                const per = license.renew_plans.find(p => p.id === plan && p.per_contract);
                                                if (!per) return null;
                                                const n = Math.max(1, Math.round(license.max_lots / per.max_lots));
                                                return (
                                                    <p className="text-sm text-muted-foreground">
                                                        {n}× o portfólio: {n} × {formatMoney(per.price, per.currency)} = {formatMoney(per.price * n, per.currency)} / {periodLabel(per.days)}.
                                                        Depois de assinar, você muda o tamanho em Assinaturas.
                                                    </p>
                                                );
                                            })()}
                                            {free && license.expires_at && (
                                                <p className="text-sm text-muted-foreground">
                                                    {chargesAtEnd
                                                        ? `Assinando agora, você não perde nenhum dia: a cobrança só começa quando o grátis acabar, em ${formatDate(license.expires_at)}.`
                                                        : `Seu acesso grátis termina em ${formatDate(license.expires_at)}. Assine para continuar copiando.`}
                                                </p>
                                            )}
                                            <Button size="sm" variant={free ? 'default' : 'outline'} loading={renewing} disabled={choosePlan && plan == null} onClick={renew}>
                                                {!renewing && <RefreshCw />} {free ? 'Assinar' : 'Renovar'}
                                            </Button>
                                        </>
                                    )}
                                </div>
                            )}
                        </Card>

                        {billing && billingStatus && (
                            <Card title="Assinatura" icon={<CreditCard />}>
                                <div className="space-y-3 text-sm">
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                        <div>
                                            <p className="font-semibold">
                                                {onPer ? `${billing.quantity}× o portfólio` : billing.plan?.name ?? 'Plano'}
                                            </p>
                                            {billingPrice && billing.plan && (
                                                <p className="text-xs text-muted-foreground">
                                                    {billingPrice} / {periodLabel(billing.plan.days)}
                                                    {billingUntil && (billing.cancel_at_period_end ? ` · termina em ${billingUntil}` : ` · renova em ${billingUntil}`)}
                                                </p>
                                            )}
                                        </div>
                                        <Badge variant={billingStatus.variant}>{billingStatus.label}</Badge>
                                    </div>
                                    <Link to={`/client/subscriptions?assinatura=${billing.subscription_id}`} className="inline-block">
                                        <Button size="sm" variant="outline">
                                            <CreditCard /> Gerenciar assinatura
                                        </Button>
                                    </Link>
                                </div>
                            </Card>
                        )}
                    </div>

                    <ClientHosting
                        license={license}
                        available={(data?.hosting_available && data.hosting_room) ?? false}
                        servers={data?.servers ?? []}
                        price={data?.hosting_price ?? null}
                        offerOpen={offerOpen}
                        onChanged={refresh}
                    />
                </div>
            )}
            {tab === 'performance' && <ClientPerformance license={license} />}
            {tab === 'copies' && <CopiesTable licenseId={license.id} />}
            {tab === 'settings' && <ClientSettingsForm key={JSON.stringify(license.settings)} license={license} onSaved={refresh} />}
            {tab === 'issues' && <ClientIssues licenseId={license.id} />}
            </>}
        </div>
    );
}
