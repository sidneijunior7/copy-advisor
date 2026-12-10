import { useEffect, useState, type FormEvent } from 'react';
import { AlertTriangle, Check, ChevronDown, Copy, CreditCard, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import api, { type ManagerStripe } from '../../api';
import Card from '../Card';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Field, Input } from '../ui/Field';
import { apiError } from '../../lib/utils';

const WEBHOOK_EVENTS = [
    'checkout.session.completed',
    'checkout.session.async_payment_succeeded',
    'customer.subscription.created',
    'customer.subscription.updated',
    'customer.subscription.deleted',
    'invoice.paid',
];

// The trader's own Stripe account: API secret key + dedicated webhook secret, stored encrypted on the server
export default function ManagerStripeCard() {
    const [data, setData] = useState<ManagerStripe | null>(null);
    const [secretKey, setSecretKey] = useState('');
    const [webhookSecret, setWebhookSecret] = useState('');
    const [saving, setSaving] = useState(false);
    const [removing, setRemoving] = useState(false);
    const [confirmRemove, setConfirmRemove] = useState(false);
    const [showEvents, setShowEvents] = useState(false);

    useEffect(() => {
        api.get<ManagerStripe>('/me/stripe')
            .then(res => setData(res.data))
            .catch(e => console.error(e));
    }, []);

    const copyWebhook = async () => {
        if (!data?.webhook_url) return;
        try {
            await navigator.clipboard.writeText(data.webhook_url);
            toast.success('URL do webhook copiada');
        } catch {
            toast.error('Não foi possível copiar automaticamente');
        }
    };

    const save = async (e: FormEvent) => {
        e.preventDefault();
        const sk = secretKey.trim();
        const wh = webhookSecret.trim();
        if (!sk && !wh) {
            toast.error('Informe a chave secreta ou o segredo do webhook para salvar.');
            return;
        }
        setSaving(true);
        try {
            const res = await api.put<ManagerStripe>('/me/stripe', {
                ...(sk ? { secret_key: sk } : {}),
                ...(wh ? { webhook_secret: wh } : {}),
            });
            setData(res.data);
            setSecretKey('');
            setWebhookSecret('');
            setConfirmRemove(false);
            toast.success('Configuração da Stripe salva');
        } catch (err) {
            toast.error(apiError(err, 'Não foi possível salvar os dados da Stripe.'));
        } finally {
            setSaving(false);
        }
    };

    const remove = async () => {
        setRemoving(true);
        try {
            const res = await api.delete<ManagerStripe>('/me/stripe');
            setData(res.data);
            setSecretKey('');
            setWebhookSecret('');
            setConfirmRemove(false);
            toast.success('Chaves da Stripe removidas');
        } catch (err) {
            toast.error(apiError(err, 'Não foi possível remover os dados da Stripe.'));
        } finally {
            setRemoving(false);
        }
    };

    const status = data?.configured
        ? { variant: 'success' as const, label: 'Configurada' }
        : data?.has_secret_key || data?.has_webhook_secret
            ? { variant: 'warning' as const, label: 'Incompleta' }
            : { variant: 'muted' as const, label: 'Não configurada' };

    const hasAny = Boolean(data?.has_secret_key || data?.has_webhook_secret);

    return (
        <Card
            title="Pagamentos (Stripe)"
            description="Conecte sua conta Stripe para receber as assinaturas dos seus portfólios diretamente nela."
            icon={<CreditCard />}
            action={data && <Badge variant={status.variant}>{status.label}</Badge>}
        >
            {data === null ? (
                <p className="text-sm text-muted-foreground">Carregando...</p>
            ) : (
                <form onSubmit={save} className="space-y-4" noValidate>
                    {!data.encryption_ready && (
                        <p role="alert" className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs">
                            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />
                            <span>O servidor ainda não tem a chave de criptografia (HOSTING_SECRET) configurada para guardar credenciais.</span>
                        </p>
                    )}

                    {data.webhook_url && (
                        <div className="space-y-2">
                            <Field label="URL do webhook (cadastre na sua Stripe)" htmlFor="manager-stripe-webhook-url">
                                <div className="flex gap-2">
                                    <Input id="manager-stripe-webhook-url" value={data.webhook_url} readOnly className="font-mono text-xs" />
                                    <Button type="button" size="sm" variant="outline" onClick={copyWebhook} aria-label="Copiar URL do webhook">
                                        <Copy /> Copiar
                                    </Button>
                                </div>
                            </Field>
                            <button
                                type="button"
                                onClick={() => setShowEvents(v => !v)}
                                aria-expanded={showEvents}
                                className="inline-flex items-center gap-1 text-xs font-medium text-muted-foreground hover:text-foreground"
                            >
                                Eventos necessários no webhook (6)
                                <ChevronDown className={`size-3.5 transition-transform ${showEvents ? 'rotate-180' : ''}`} />
                            </button>
                            {showEvents && (
                                <ul className="space-y-0.5 rounded-md border border-border bg-secondary/40 p-2.5 font-mono text-[11px] text-muted-foreground">
                                    {WEBHOOK_EVENTS.map(ev => <li key={ev}>{ev}</li>)}
                                </ul>
                            )}
                        </div>
                    )}

                    <Field
                        label="Chave secreta (sk_live_... ou rk_live_...)"
                        htmlFor="manager-stripe-secret"
                        hint={data.has_secret_key ? 'Já existe uma chave salva. Deixe em branco para mantê-la.' : 'Em Desenvolvedores → Chaves da API na sua Stripe.'}
                    >
                        <Input
                            id="manager-stripe-secret"
                            type="password"
                            autoComplete="off"
                            className="font-mono"
                            value={secretKey}
                            onChange={e => setSecretKey(e.target.value)}
                            placeholder={data.key_hint ?? 'sk_live_...'}
                        />
                    </Field>

                    <Field
                        label="Segredo do webhook (whsec_...)"
                        htmlFor="manager-stripe-whsec"
                        hint={data.has_webhook_secret ? 'Já existe um segredo salvo. Deixe em branco para mantê-lo.' : 'Gerado pela Stripe ao criar o endpoint com a URL acima.'}
                    >
                        <Input
                            id="manager-stripe-whsec"
                            type="password"
                            autoComplete="off"
                            className="font-mono"
                            value={webhookSecret}
                            onChange={e => setWebhookSecret(e.target.value)}
                            placeholder={data.webhook_hint ?? 'whsec_...'}
                        />
                    </Field>

                    <div className="flex flex-wrap items-center justify-between gap-2">
                        {hasAny ? (
                            confirmRemove ? (
                                <div className="flex items-center gap-2">
                                    <Button type="button" size="sm" variant="destructive" loading={removing} onClick={remove}>
                                        Confirmar remoção
                                    </Button>
                                    <Button type="button" size="sm" variant="ghost" onClick={() => setConfirmRemove(false)}>
                                        Cancelar
                                    </Button>
                                </div>
                            ) : (
                                <Button type="button" size="sm" variant="ghost" onClick={() => setConfirmRemove(true)}>
                                    <Trash2 /> Remover
                                </Button>
                            )
                        ) : <span />}

                        <Button type="submit" size="sm" loading={saving} disabled={!data.encryption_ready || (!secretKey.trim() && !webhookSecret.trim())}>
                            {!saving && <Check />} Salvar
                        </Button>
                    </div>
                </form>
            )}
        </Card>
    );
}
