import { type ReactNode, useEffect, useRef, useState } from 'react';
import { CreditCard, Minus, Plus, RotateCcw, TrendingUp, X } from 'lucide-react';
import { toast } from 'sonner';
import api, { type Billing, type Subscription } from '../../api';
import Card from '../Card';
import PlanPicker from '../PlanPicker';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { formatMoney, periodLabel } from '../../lib/money';
import { openSubscriptionPortal } from '../../lib/stripe';
import { apiError, formatDate } from '../../lib/utils';

export type BillingFocus = 'upgrade' | 'cancel';

const units = (n: number) => `${n.toLocaleString('pt-BR')}× o portfólio`;
const lotsText = (lots: number) => `${lots.toLocaleString('pt-BR', { maximumFractionDigits: 2 })} ${lots === 1 ? 'contrato' : 'contratos'}`;

// A license paid in Stripe, managed from here. What the client pays for comes first, then the two things it comes
// here to do, always in sight: a bigger plan (green) and cancelling (yellow). The card and the invoices are on
// Stripe's own page. focus opens one of them at once, from a link elsewhere in the Mirror
export default function BillingCard({ billing, onChanged, title = 'Assinatura', description, action, focus, id }: {
    billing: Billing; onChanged: () => void; title?: string; description?: string; action?: ReactNode;
    focus?: BillingFocus | null; id?: string;
}) {
    const [panel, setPanel] = useState<BillingFocus | null>(focus ?? null);
    const [busy, setBusy] = useState(false);
    const panelRef = useRef<HTMLDivElement>(null);
    const until = billing.period_end ? formatDate(billing.period_end) : null;

    // A price per unit of the whole portfolio: the client changes how many times the trader's lots, not the plan
    const perPlan = billing.plans.find(p => p.per_contract) ?? null;
    const onPer = perPlan != null && billing.plan?.id === perPlan.id;
    const scheduled = onPer ? (billing.pending_quantity ?? billing.quantity) : null;
    const currentUnits = onPer ? billing.quantity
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

    const status = pastDue
        ? { variant: 'destructive' as const, label: 'Cobrança falhou', text: 'A última cobrança não passou. Atualize o cartão em "Cartão e faturas": a Stripe tenta de novo nos próximos dias.' }
        : billing.cancel_at_period_end
            ? { variant: 'warning' as const, label: 'Cancelada', text: `Não renova mais. A cópia continua até ${until ?? 'o fim do período pago'}.` }
            : billing.status === 'trialing'
                ? { variant: 'success' as const, label: 'Ativa', text: `A primeira cobrança é em ${until ?? 'breve'}, quando termina a validade atual.` }
                : { variant: 'success' as const, label: 'Ativa', text: `Renova sozinha em ${until ?? 'breve'}, no cartão.` };

    const price = billing.plan ? formatMoney(billing.plan.price * (onPer ? billing.quantity : 1), billing.plan.currency) : null;

    return (
        <Card title={title} description={description} action={action} icon={<CreditCard />}>
            <div id={id} className="scroll-mt-24 space-y-4 text-sm" ref={panelRef}>
                {/* What is paid for now */}
                <div className="rounded-lg border border-border bg-secondary/30 p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                            <p className="text-xs text-muted-foreground">Seu plano</p>
                            <p className="text-lg font-bold">{onPer ? units(billing.quantity) : billing.plan?.name ?? 'Plano'}</p>
                            {billing.lots != null && <p className="text-xs text-muted-foreground">Até {lotsText(billing.lots)} por estratégia</p>}
                        </div>
                        <div className="text-right">
                            <Badge variant={status.variant}>{status.label}</Badge>
                            {price && billing.plan && (
                                <p className="mt-1 whitespace-nowrap font-semibold">
                                    {price}<span className="text-xs font-normal text-muted-foreground"> / {periodLabel(billing.plan.days)}</span>
                                </p>
                            )}
                        </div>
                    </div>
                    <p className="mt-2 text-xs text-muted-foreground">{status.text}</p>
                    {onPer && billing.pending_quantity != null && (
                        <p className="mt-2 rounded-md border border-border bg-background/60 p-2 text-xs">
                            Passa para <strong>{units(billing.pending_quantity)}</strong> em {until ?? 'a próxima renovação'}. Até lá você continua com {units(billing.quantity)}.
                        </p>
                    )}
                </div>

                {/* The two things the client comes here to do */}
                <div className="flex flex-wrap items-center gap-2">
                    {canChange && (
                        <Button variant={panel === 'upgrade' ? 'outline' : 'default'} disabled={pastDue}
                            onClick={() => setPanel(panel === 'upgrade' ? null : 'upgrade')}>
                            <TrendingUp /> Aumentar o plano
                        </Button>
                    )}
                    {billing.renewing && billing.cancel_at_period_end && (
                        <Button loading={busy}
                            onClick={() => call('renewal', { renew: true }, 'A assinatura volta a renovar', 'Não foi possível retomar a assinatura.')}>
                            {!busy && <RotateCcw />} Retomar a assinatura
                        </Button>
                    )}
                    {active && (
                        <Button variant="warning" onClick={() => setPanel(panel === 'cancel' ? null : 'cancel')}>
                            <X /> Cancelar assinatura
                        </Button>
                    )}
                    <Button variant="outline" onClick={() => openSubscriptionPortal(billing.subscription_id)}><CreditCard /> Cartão e faturas</Button>
                </div>
                {pastDue && canChange && (
                    <p className="text-xs text-muted-foreground">Para aumentar o plano, atualize antes o cartão em "Cartão e faturas".</p>
                )}

                {panel === 'upgrade' && canChange && perPlan && (
                    <div className="space-y-3 rounded-lg border border-primary/40 bg-primary/5 p-4">
                        <div>
                            <p className="font-semibold">{onPer ? 'Tamanho da cópia' : 'Mudar para o plano por unidade do portfólio'}</p>
                            <p className="text-xs text-muted-foreground">
                                1× copia os mesmos lotes do trader; 2×, o dobro. Aumentar vale na hora; reduzir, a partir da renovação.
                            </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-3">
                            <div className="flex items-center gap-2">
                                <Button type="button" size="icon" variant="outline" aria-label="Diminuir" disabled={qty <= 1} onClick={() => setQty(q => q - 1)}><Minus /></Button>
                                <span className="min-w-32 text-center text-base font-semibold" aria-live="polite">{units(qty)}</span>
                                <Button type="button" size="icon" variant="outline" aria-label="Aumentar" disabled={qty >= billing.max_quantity} onClick={() => setQty(q => q + 1)}><Plus /></Button>
                            </div>
                            <div className="text-xs text-muted-foreground">
                                <p>{qty} × {formatMoney(perPlan.price, perPlan.currency)} = <strong className="text-foreground">{formatMoney(perPlan.price * qty, perPlan.currency)}</strong> / {periodLabel(perPlan.days)}</p>
                                <p>Até {lotsText(perPlan.max_lots * qty)} por estratégia</p>
                            </div>
                        </div>
                        {(!onPer || qty !== scheduled) && (
                            <>
                                <p className="text-xs text-muted-foreground">
                                    {!onPer ? `A diferença proporcional até ${until ?? 'a próxima cobrança'} é cobrada ou creditada agora. O limite muda assim que a Stripe confirmar.`
                                        : qty > billing.quantity ? `Cobramos agora só a diferença proporcional até ${until ?? 'a próxima cobrança'}. A cópia aumenta assim que a Stripe confirmar.`
                                            : qty < billing.quantity ? `Vale a partir de ${until ?? 'a próxima renovação'}: até lá você continua com ${units(billing.quantity)}, que já estão pagos.`
                                                : 'Cancela a redução agendada: você continua com o tamanho de hoje.'}
                                </p>
                                <Button loading={busy}
                                    onClick={() => call('plan', { plan_id: perPlan.id, quantity: qty },
                                        onPer && qty < billing.quantity ? `Redução para ${units(qty)} agendada` : `Agora são ${units(qty)}`,
                                        'Não foi possível mudar o plano.')}>
                                    {onPer && qty === billing.quantity ? 'Manter o tamanho de hoje' : onPer && qty < billing.quantity ? `Reduzir para ${units(qty)}` : `Confirmar ${units(qty)}`}
                                </Button>
                            </>
                        )}
                    </div>
                )}

                {panel === 'upgrade' && canChange && !perPlan && (
                    <div className="space-y-3 rounded-lg border border-primary/40 bg-primary/5 p-4">
                        <PlanPicker plans={billing.plans} value={planId} onChange={setPlanId} name={`plano-${billing.subscription_id}`} />
                        {changing && (
                            <>
                                <p className="text-xs text-muted-foreground">
                                    A diferença proporcional até {until ?? 'a próxima cobrança'} é {chosen.price > (billing.plan?.price ?? 0) ? 'cobrada agora no cartão' : 'creditada nas próximas cobranças'}.
                                    O limite de lotes muda assim que a Stripe confirmar.
                                </p>
                                <Button loading={busy}
                                    onClick={() => call('plan', { plan_id: chosen.id }, `Plano trocado para ${chosen.name}`, 'Não foi possível trocar de plano.')}>
                                    Trocar para {chosen.name}
                                </Button>
                            </>
                        )}
                    </div>
                )}

                {panel === 'cancel' && active && (
                    <div role="alert" className="space-y-3 rounded-lg border border-warning/50 bg-warning/10 p-4">
                        <div>
                            <p className="font-semibold">Cancelar a assinatura?</p>
                            <p className="text-xs text-muted-foreground">
                                Nada mais é cobrado depois de {until ?? 'o período pago'}, e a cópia continua até lá. Você pode retomar
                                a assinatura aqui mesmo antes dessa data.
                            </p>
                        </div>
                        <div className="flex flex-wrap gap-2">
                            <Button variant="warning" loading={busy}
                                onClick={() => call('renewal', { renew: false }, 'Assinatura cancelada', 'Não foi possível cancelar a assinatura.')}>
                                Sim, cancelar a assinatura
                            </Button>
                            <Button variant="outline" onClick={() => setPanel(null)}>Manter a assinatura</Button>
                        </div>
                    </div>
                )}
            </div>
        </Card>
    );
}
