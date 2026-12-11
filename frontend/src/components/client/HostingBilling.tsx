import { type ReactNode, useState } from 'react';
import { CreditCard, RotateCcw, Server, X } from 'lucide-react';
import { toast } from 'sonner';
import api, { type HostingBilling as Billing, type HostingPrice } from '../../api';
import Card from '../Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { formatMoney, hostingPriceLabel, periodLabel } from '../../lib/money';
import { openBillingPortal, openHostingCheckout } from '../../lib/stripe';
import { apiError, formatDate } from '../../lib/utils';

// The hosting of a license paid in Stripe, apart from the portfolio's subscription: paying, cancelling or resuming
// the renewal. Nothing to show for an exempt terminal
export function HostingBillingBody({
    licenseId,
    billing,
    price,
    onChanged,
    compact = false,
    hidePortalButton = false,
}: {
    licenseId: number;
    billing: Billing;
    price: HostingPrice | null;
    onChanged: () => void;
    compact?: boolean;
    hidePortalButton?: boolean;
}) {
    const [confirming, setConfirming] = useState(false); // The cancellation waits on a second click
    const [busy, setBusy] = useState(false);
    if (billing.exempt) return null;
    const until = billing.period_end ? formatDate(billing.period_end) : null;

    const renewal = async (renew: boolean) => {
        setBusy(true);
        try {
            await api.post(`/me/licenses/${licenseId}/hosting/renewal`, { renew });
            toast.success(renew ? 'A hospedagem volta a renovar' : 'Hospedagem cancelada');
            setConfirming(false);
            onChanged();
        } catch (e) {
            console.error(e);
            toast.error(apiError(e, renew ? 'Não foi possível retomar a hospedagem.' : 'Não foi possível cancelar a hospedagem.'));
        } finally {
            setBusy(false);
        }
    };

    const pay = async () => {
        setBusy(true);
        await openHostingCheckout(licenseId);
        setBusy(false);
    };

    const pastDue = billing.renewing && billing.status === 'past_due';

    const status = !billing.renewing
        ? billing.paid
            ? { variant: 'warning' as const, label: 'Cancelada', text: `O terminal roda até ${until ?? 'o fim do período pago'}.` }
            : billing.status
                ? { variant: 'destructive' as const, label: 'Encerrada', text: 'A hospedagem terminou e o terminal foi desligado. Servidor e senha ficam guardados: assine de novo para voltar a copiar.' }
                : { variant: 'warning' as const, label: 'Aguardando pagamento', text: 'O terminal liga assim que o pagamento passar.' }
        : pastDue
            ? { variant: 'destructive' as const, label: 'Cobrança falhou', text: 'A última cobrança não passou. Atualize o cartão: o terminal desliga 2 dias depois do fim do período pago.' }
            : billing.cancel_at_period_end
                ? {
                    variant: 'warning' as const,
                    label: 'Cancelada',
                    text: billing.bundled
                        ? `Não renova mais. O terminal roda até ${until ?? 'o fim do período pago'} e, para continuar, assine a hospedagem à parte com a Trademetric (a primeira cobrança só ocorre depois dessa data).`
                        : `Não renova mais. O terminal roda até ${until ?? 'o fim do período pago'} e depois desliga.`,
                }
                : { variant: 'success' as const, label: 'Ativa', text: `Renova em ${until ?? 'breve'}, no cartão.` };

    const showPortalBtn = pastDue || (!hidePortalButton && Boolean(billing.status));

    return (
        <div className="space-y-3 text-sm">
            <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                        <p className={compact ? 'text-xs font-medium text-muted-foreground' : 'font-medium'}>
                            Hospedagem na nuvem
                        </p>
                        <Badge variant={status.variant}>{status.label}</Badge>
                    </div>
                    {!compact && price && <p className="text-xs text-muted-foreground">{hostingPriceLabel(price)}</p>}
                    <p className="text-xs text-muted-foreground">{status.text}</p>
                </div>
                {compact && price && (
                    <p className="whitespace-nowrap font-mono font-semibold tabular-nums">
                        {formatMoney(price.price, price.currency)}
                        <span className="font-sans text-xs font-normal text-muted-foreground">
                            {' '}/ {periodLabel(price.days)}
                        </span>
                    </p>
                )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
                {!billing.renewing && (
                    <Button size="sm" loading={busy} onClick={pay}>
                        {!busy && <CreditCard />} {billing.status ? 'Assinar de novo' : 'Pagar a hospedagem'}
                    </Button>
                )}
                {showPortalBtn && (
                    <Button size="sm" variant={pastDue ? 'destructive' : 'outline'} onClick={openBillingPortal}>
                        <CreditCard /> {pastDue ? 'Atualizar cartão' : 'Cartão e faturas'}
                    </Button>
                )}
                {billing.renewing && billing.cancel_at_period_end && (
                    billing.bundled ? (
                        <Button size="sm" loading={busy} onClick={pay}>
                            {!busy && <CreditCard />} Assinar a hospedagem à parte
                        </Button>
                    ) : (
                        <Button size="sm" variant="outline" loading={busy} onClick={() => renewal(true)}>
                            {!busy && <RotateCcw />} Retomar renovação
                        </Button>
                    )
                )}
                {billing.renewing && !billing.cancel_at_period_end && !confirming && (
                    <Button
                        size="sm"
                        variant="ghost"
                        className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                        onClick={() => setConfirming(true)}
                    >
                        <X /> Cancelar hospedagem
                    </Button>
                )}
            </div>

            {confirming && (
                <div role="alert" className="space-y-2 rounded-xl border border-warning/40 bg-warning/5 p-3 text-xs">
                    <p className="text-foreground">
                        Cancelar a renovação da hospedagem? Nada mais é cobrado, e o terminal continua copiando até {until ?? 'o fim do período pago'}. A assinatura do portfólio não muda.
                    </p>
                    <div className="flex flex-wrap gap-2">
                        <Button size="sm" variant="destructive" loading={busy} onClick={() => renewal(false)}>Cancelar renovação</Button>
                        <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>Voltar</Button>
                    </div>
                </div>
            )}
        </div>
    );
}

export default function HostingBillingCard({ title, description, action, ...body }: Parameters<typeof HostingBillingBody>[0] & {
    title: string; description?: string; action?: ReactNode;
}) {
    return (
        <Card title={title} description={description} action={action} icon={<Server />}>
            <HostingBillingBody {...body} />
        </Card>
    );
}
