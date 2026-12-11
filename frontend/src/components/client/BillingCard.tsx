import { type ReactNode, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { ArrowRight, CreditCard, Minus, Plus, RotateCcw, TrendingUp, X } from 'lucide-react';
import { toast } from 'sonner';
import api, { type Billing, type Subscription } from '../../api';
import Card from '../Card';
import PlanPicker from '../PlanPicker';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { formatMoney, periodLabel } from '../../lib/money';
import { openSubscriptionPortal } from '../../lib/stripe';
import { apiError, cn, formatDate } from '../../lib/utils';

export type BillingFocus = 'upgrade' | 'cancel';

const EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];
const units = (n: number) => `${n.toLocaleString('pt-BR')}× o portfólio`;
const lotsText = (lots: number) => `${lots.toLocaleString('pt-BR', { maximumFractionDigits: 2 })} ${lots === 1 ? 'contrato' : 'contratos'}`;

export function BillingBody({
    billing,
    onChanged,
    focus,
    id,
    compact = false,
    hidePortalButton = false,
    licenseId,
    hasActivePaidHosting = false,
}: {
    billing: Billing;
    onChanged: () => void;
    focus?: BillingFocus | null;
    id?: string;
    compact?: boolean;
    hidePortalButton?: boolean;
    licenseId?: number;
    hasActivePaidHosting?: boolean;
}) {
    const [panel, setPanel] = useState<BillingFocus | null>(focus ?? null);
    const [busy, setBusy] = useState(false);
    const panelRef = useRef<HTMLDivElement>(null);
    const until = billing.period_end ? formatDate(billing.period_end) : null;

    // A price per unit of the whole portfolio: the client changes how many times the trader's lots, not the plan
    const perPlan = billing.plans.find(p => p.per_contract) ?? null;
    const onPer = perPlan != null && billing.plan?.id === perPlan.id;
    const scheduled = onPer ? (billing.pending_quantity ?? billing.quantity) : null;
    const currentUnits = onPer
        ? billing.quantity
        : Math.max(1, Math.round((billing.lots ?? perPlan?.max_lots ?? 1) / (perPlan?.max_lots || 1)));
    const [qty, setQty] = useState<number>(() => Math.min(currentUnits + 1, billing.max_quantity));
    // Plans by lot limit (a listing without the price per unit)
    const [planId, setPlanId] = useState<number | null>(billing.plan?.id ?? null);
    const chosen = billing.plans.find(p => p.id === planId);
    const changing = chosen != null && chosen.id !== billing.plan?.id;

    const active = billing.renewing && !billing.cancel_at_period_end;
    const canChange = active && (perPlan != null || billing.plans.length > 1);
    const pastDue = billing.status === 'past_due';

    useEffect(() => {
        if (focus) panelRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, [focus]);

    const call = async (path: string, body: object, done: string, fallback: string) => {
        setBusy(true);
        try {
            await api.post<Subscription>(`/me/subscriptions/${billing.subscription_id}/${path}`, body);
            toast.success(done);
            setPanel(null);
            onChanged();
        } catch (e) {
            console.error(e);
            toast.error(apiError(e, fallback));
            onChanged(); // A declined charge still says how things stand
        } finally {
            setBusy(false);
        }
    };

    const cancelBoth = async () => {
        if (!licenseId) return;
        setBusy(true);
        try {
            await api.post<Subscription>(`/me/subscriptions/${billing.subscription_id}/renewal`, { renew: false });
            await api.post(`/me/licenses/${licenseId}/hosting/renewal`, { renew: false });
            toast.success('Plano e hospedagem cancelados', {
                description: 'Nenhuma cobrança futura será feita. A cópia continua até o fim do período pago.',
            });
            setPanel(null);
            onChanged();
        } catch (e) {
            console.error(e);
            toast.error(apiError(e, 'Não foi possível cancelar ambos agora. Confira o estado na página.'));
            onChanged();
        } finally {
            setBusy(false);
        }
    };

    const status = pastDue
        ? { variant: 'destructive' as const, label: 'Cobrança falhou', text: 'A última cobrança não passou. Atualize o cartão para evitar interrupção.' }
        : billing.cancel_at_period_end
            ? { variant: 'warning' as const, label: 'Cancelada', text: `Não renova mais. A cópia continua até ${until ?? 'o fim do período pago'}.` }
            : billing.status === 'trialing'
                ? { variant: 'success' as const, label: 'Ativa', text: `Primeira cobrança em ${until ?? 'breve'}, quando termina a validade atual.` }
                : { variant: 'success' as const, label: 'Ativa', text: `Renova em ${until ?? 'breve'}, no cartão.` };

    const price = billing.plan ? formatMoney(billing.plan.price * (onPer ? billing.quantity : 1), billing.plan.currency) : null;
    const showPortalBtn = pastDue || !hidePortalButton;

    return (
        <div id={id} className="scroll-mt-24 space-y-3.5 text-sm" ref={panelRef}>
            {/* What is paid for now */}
            <div className={cn(!compact && 'rounded-lg border border-border bg-secondary/30 p-4')}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-2">
                            <p className="text-xs font-medium text-muted-foreground">Plano do portfólio</p>
                            <Badge variant={status.variant}>{status.label}</Badge>
                        </div>
                        <p className={cn('font-semibold', compact ? 'text-base' : 'text-lg font-bold')}>
                            {onPer ? units(billing.quantity) : billing.plan?.name ?? 'Plano'}
                        </p>
                        <p className="text-xs text-muted-foreground">
                            {billing.lots != null ? `Até ${lotsText(billing.lots)} por estratégia · ` : ''}
                            {status.text}
                        </p>
                    </div>
                    {price && billing.plan && (
                        <div className="text-right">
                            <p className="whitespace-nowrap font-mono font-semibold tabular-nums">
                                {price}
                                <span className="font-sans text-xs font-normal text-muted-foreground">
                                    {' '}/ {periodLabel(billing.plan.days)}
                                </span>
                            </p>
                        </div>
                    )}
                </div>
                {onPer && billing.pending_quantity != null && (
                    <p className="mt-2.5 rounded-lg border border-border bg-secondary/40 px-3 py-2 text-xs text-muted-foreground">
                        Passa para <strong className="text-foreground">{units(billing.pending_quantity)}</strong> em {until ?? 'a próxima renovação'}. Até lá você continua com {units(billing.quantity)}.
                    </p>
                )}
            </div>

            {/* Primary billing actions */}
            <div className="flex flex-wrap items-center gap-2">
                {canChange && (
                    <Button
                        size="sm"
                        variant={panel === 'upgrade' ? 'outline' : 'default'}
                        disabled={pastDue}
                        onClick={() => setPanel(panel === 'upgrade' ? null : 'upgrade')}
                    >
                        <TrendingUp /> {onPer ? 'Alterar tamanho' : 'Alterar plano'}
                    </Button>
                )}
                {billing.renewing && billing.cancel_at_period_end && (
                    <Button
                        size="sm"
                        variant="outline"
                        loading={busy}
                        onClick={() => call('renewal', { renew: true }, 'A assinatura volta a renovar', 'Não foi possível retomar a assinatura.')}
                    >
                        {!busy && <RotateCcw />} Retomar assinatura
                    </Button>
                )}
                {showPortalBtn && (
                    <Button
                        size="sm"
                        variant={pastDue ? 'destructive' : 'outline'}
                        onClick={() => openSubscriptionPortal(billing.subscription_id)}
                    >
                        <CreditCard /> {pastDue ? 'Atualizar cartão' : 'Cartão e faturas'}
                    </Button>
                )}
                {active && (
                    <Button
                        size="sm"
                        variant="ghost"
                        className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                        onClick={() => setPanel(panel === 'cancel' ? null : 'cancel')}
                    >
                        <X /> Cancelar plano
                    </Button>
                )}
            </div>
            {pastDue && canChange && (
                <p className="text-xs text-muted-foreground">Para alterar o plano, atualize antes o cartão.</p>
            )}

            <AnimatePresence initial={false}>
                {panel === 'upgrade' && canChange && perPlan && (
                    <motion.div
                        key="upgrade-per"
                        initial={{ opacity: 0, y: -6 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: -6 }}
                        transition={{ duration: 0.22, ease: EASE }}
                        className="space-y-3.5 rounded-xl border border-primary/35 bg-primary/5 p-4"
                    >
                        <div>
                            <p className="font-semibold">{onPer ? 'Tamanho da cópia' : 'Mudar para o plano por unidade do portfólio'}</p>
                            <p className="text-xs text-muted-foreground">
                                1× copia os mesmos lotes do trader; 2×, o dobro.
                            </p>
                        </div>

                        {/* Visual Hoje -> Novo comparison */}
                        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border/80 bg-card/80 px-3.5 py-2.5 text-xs">
                            <div>
                                <span className="block text-[11px] text-muted-foreground">Hoje</span>
                                <span className="font-mono font-semibold text-foreground">
                                    {onPer ? units(billing.quantity) : billing.plan?.name}
                                    {price && ` · ${price}`}
                                </span>
                            </div>
                            <ArrowRight className="size-4 shrink-0 text-muted-foreground" />
                            <div className="text-right">
                                <span className="block text-[11px] text-muted-foreground">Novo</span>
                                <span className="font-mono font-semibold text-primary">
                                    {units(qty)} · {formatMoney(perPlan.price * qty, perPlan.currency)}/{periodLabel(perPlan.days)}
                                </span>
                            </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-3">
                            <div className="flex items-center gap-2">
                                <Button type="button" size="icon" variant="outline" aria-label="Diminuir" disabled={qty <= 1} onClick={() => setQty(q => q - 1)}><Minus /></Button>
                                <span className="min-w-32 text-center text-base font-semibold" aria-live="polite">{units(qty)}</span>
                                <Button type="button" size="icon" variant="outline" aria-label="Aumentar" disabled={qty >= billing.max_quantity} onClick={() => setQty(q => q + 1)}><Plus /></Button>
                            </div>
                            <p className="text-xs text-muted-foreground">
                                Até <strong className="text-foreground">{lotsText(perPlan.max_lots * qty)}</strong> por estratégia
                            </p>
                        </div>

                        {(!onPer || qty !== scheduled) && (
                            <>
                                <p className="inline-block rounded-md bg-background/80 px-2.5 py-1 text-xs font-medium text-muted-foreground">
                                    {!onPer
                                        ? `A diferença proporcional até ${until ?? 'a próxima cobrança'} é cobrada ou creditada agora.`
                                        : qty > billing.quantity
                                            ? `Aumento vale na hora · cobramos agora só a diferença proporcional até ${until ?? 'a próxima cobrança'}.`
                                            : qty < billing.quantity
                                                ? `Redução vale a partir de ${until ?? 'a próxima renovação'} · até lá você segue com ${units(billing.quantity)}.`
                                                : 'Cancela a redução agendada: você continua com o tamanho de hoje.'}
                                </p>
                                <div>
                                    <Button
                                        loading={busy}
                                        onClick={() => call(
                                            'plan',
                                            { plan_id: perPlan.id, quantity: qty },
                                            onPer && qty < billing.quantity ? `Redução para ${units(qty)} agendada` : `Agora são ${units(qty)}`,
                                            'Não foi possível mudar o plano.',
                                        )}
                                    >
                                        {onPer && qty === billing.quantity
                                            ? 'Manter o tamanho de hoje'
                                            : onPer && qty < billing.quantity
                                                ? `Reduzir para ${units(qty)}`
                                                : `Confirmar ${units(qty)}`}
                                    </Button>
                                </div>
                            </>
                        )}
                    </motion.div>
                )}

                {panel === 'upgrade' && canChange && !perPlan && (
                    <motion.div
                        key="upgrade-fixed"
                        initial={{ opacity: 0, y: -6 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: -6 }}
                        transition={{ duration: 0.22, ease: EASE }}
                        className="space-y-3 rounded-xl border border-primary/35 bg-primary/5 p-4"
                    >
                        <PlanPicker plans={billing.plans} value={planId} onChange={setPlanId} name={`plano-${billing.subscription_id}`} />
                        {changing && (
                            <>
                                <p className="text-xs text-muted-foreground">
                                    A diferença proporcional até {until ?? 'a próxima cobrança'} é {chosen.price > (billing.plan?.price ?? 0) ? 'cobrada agora no cartão' : 'creditada nas próximas cobranças'}.
                                    O limite de lotes muda assim que a Stripe confirmar.
                                </p>
                                <Button
                                    loading={busy}
                                    onClick={() => call('plan', { plan_id: chosen.id }, `Plano trocado para ${chosen.name}`, 'Não foi possível trocar de plano.')}
                                >
                                    Trocar para {chosen.name}
                                </Button>
                            </>
                        )}
                    </motion.div>
                )}

                {panel === 'cancel' && active && (
                    <motion.div
                        key="cancel"
                        role="alert"
                        initial={{ opacity: 0, y: -6 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: -6 }}
                        transition={{ duration: 0.22, ease: EASE }}
                        className="space-y-3 rounded-xl border border-warning/50 bg-warning/10 p-4"
                    >
                        <div className="space-y-1.5">
                            <p className="font-semibold">Cancelar a assinatura?</p>
                            <p className="text-xs text-muted-foreground">
                                Nada mais é cobrado depois de {until ?? 'o período pago'}, e a cópia continua até lá. Você pode retomar quando quiser antes dessa data.
                            </p>
                            {licenseId != null && (
                                <p className="text-xs text-muted-foreground">
                                    Quer apenas parar de operar por uns dias? Você pode{' '}
                                    <Link to={`/client/licenses/${licenseId}`} className="font-medium text-primary underline-offset-4 hover:underline">
                                        pausar a cópia
                                    </Link>{' '}
                                    sem cancelar seu plano.
                                </p>
                            )}
                            {hasActivePaidHosting && (
                                <p className="rounded-md border border-warning/40 bg-background/70 p-2 text-xs text-foreground">
                                    <strong>Atenção:</strong> esta conta também tem <strong>hospedagem na nuvem ativa</strong>. Cancelar só o plano não cancela a hospedagem.
                                </p>
                            )}
                        </div>
                        <div className="flex flex-wrap gap-2">
                            {hasActivePaidHosting && licenseId != null && (
                                <Button size="sm" variant="warning" loading={busy} onClick={cancelBoth}>
                                    Cancelar plano e hospedagem
                                </Button>
                            )}
                            <Button
                                size="sm"
                                variant={hasActivePaidHosting ? 'outline' : 'warning'}
                                loading={busy}
                                onClick={() => call('renewal', { renew: false }, 'Assinatura cancelada', 'Não foi possível cancelar a assinatura.')}
                            >
                                {hasActivePaidHosting ? 'Cancelar só o plano' : 'Sim, cancelar assinatura'}
                            </Button>
                            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setPanel(null)}>Manter</Button>
                        </div>
                    </motion.div>
                )}
            </AnimatePresence>
        </div>
    );
}

export default function BillingCard({ title = 'Assinatura', description, action, ...body }: Parameters<typeof BillingBody>[0] & {
    title?: string; description?: string; action?: ReactNode;
}) {
    return (
        <Card title={title} description={description} action={action} icon={<CreditCard />}>
            <BillingBody {...body} />
        </Card>
    );
}
