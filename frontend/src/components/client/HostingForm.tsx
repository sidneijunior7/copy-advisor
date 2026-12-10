import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { Check, Eye, EyeOff, Lock, ShieldCheck, Wallet } from 'lucide-react';
import { toast } from 'sonner';
import api, { type BrokerChoice, type ClientLicense, type HostedTerminal, type HostingPrice } from '../../api';
import { Button } from '../ui/Button';
import { Field, Input } from '../ui/Field';
import { openHostingCheckout } from '../../lib/stripe';
import { apiError } from '../../lib/utils';

type Form = { server: string; password: string };

// Why handing over the broker password is safe, next to the field: what holds a newcomer back
const PROMISES = [
    { icon: Lock, text: 'A senha fica cifrada e só abre o MetaTrader no nosso servidor.' },
    { icon: Wallet, text: 'Depósitos e saques continuam só com você, na corretora.' },
    { icon: ShieldCheck, text: 'Trocou a senha na corretora? O acesso para na hora.' },
];

// The broker server and password of a hosted terminal. Creating one that has to be paid goes on to the Checkout
export default function HostingForm({ license, servers, price, preferredBroker, onCancel, cancelLabel = 'Cancelar', onSaved }: {
    license: ClientLicense;
    servers: string[]; // Broker servers our servers can log into
    price: HostingPrice | null;
    preferredBroker?: BrokerChoice | null;
    onCancel?: () => void;
    cancelLabel?: string;
    onSaved: () => void;
}) {
    const hosted = license.hosting;
    const [showPassword, setShowPassword] = useState(false);
    const [dropdownOpen, setDropdownOpen] = useState(false);
    const { register, handleSubmit, watch, setValue, reset, formState: { errors, isSubmitting } } = useForm<Form>({
        defaultValues: { server: hosted?.server ?? '', password: '' },
    });
    const server = watch('server').trim();

    const query = servers.includes(server) ? '' : server.toLowerCase();
    const filtered = servers.filter(s => !query || s.toLowerCase().includes(query));
    const brokerHint = preferredBroker && preferredBroker !== 'other' && preferredBroker !== 'none'
        ? preferredBroker.toLowerCase()
        : null;
    const suggested = brokerHint ? filtered.filter(s => s.toLowerCase().includes(brokerHint)) : [];
    const others = brokerHint ? filtered.filter(s => !s.toLowerCase().includes(brokerHint)) : filtered;

    const pickServer = (value: string) => {
        setValue('server', value, { shouldValidate: true, shouldDirty: true });
        setDropdownOpen(false);
    };

    const save = async (data: Form) => {
        try {
            const res = await api.put<HostedTerminal>(`/me/licenses/${license.id}/hosting`, {
                server: data.server.trim(),
                ...(data.password && { password: data.password }),
            });
            if (!hosted && !res.data.billing.paid) { // Kept: the terminal starts once Stripe takes the payment
                await openHostingCheckout(license.id);
                onSaved();
                return;
            }
            toast.success(hosted ? 'Hospedagem atualizada' : 'Conta hospedada', {
                description: 'O terminal inicia em instantes. Acompanhe o estado aqui.',
            });
            reset({ server: data.server.trim(), password: '' });
            onSaved();
        } catch (e) {
            console.error(e);
            toast.error(apiError(e, 'Não foi possível salvar a hospedagem.'));
        }
    };

    const serverField = register('server', {
        required: 'Informe o servidor',
        pattern: { value: /^[\w .-]+$/, message: 'Letras, números, espaço, ponto e hífen' },
    });

    return (
        <form onSubmit={handleSubmit(save)} className="space-y-4" noValidate>
            <div className="grid grid-cols-1 items-start gap-4 sm:grid-cols-2">
                <Field
                    label="Servidor da corretora"
                    htmlFor={`server-${license.id}`}
                    error={errors.server?.message}
                    hint={server && servers.length > 0 && !servers.includes(server)
                        ? 'Ainda não atendemos este servidor: a conta não vai conectar.'
                        : servers.length > 0 ? 'Toque no campo para buscar ou escolher um servidor.' : 'Como aparece na tela de login do MetaTrader 5.'}
                >
                    <div className="relative">
                        <Input
                            {...serverField}
                            onFocus={() => setDropdownOpen(true)}
                            onBlur={e => {
                                serverField.onBlur(e);
                                window.setTimeout(() => setDropdownOpen(false), 120);
                            }}
                            onChange={e => {
                                serverField.onChange(e);
                                setDropdownOpen(true);
                            }}
                            id={`server-${license.id}`}
                            autoComplete="off"
                            autoCapitalize="none"
                            placeholder="Ex.: XPMT5-PRD (digite ou escolha)"
                            className="h-11"
                        />
                        {dropdownOpen && servers.length > 0 && filtered.length > 0 && (
                            <div className="absolute z-20 mt-1 max-h-56 w-full overflow-y-auto rounded-lg border border-border bg-popover p-1 shadow-lg">
                                {suggested.length > 0 && (
                                    <>
                                        <p className="px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-primary">
                                            Sugeridos para sua corretora
                                        </p>
                                        {suggested.map(s => (
                                            <button
                                                key={s}
                                                type="button"
                                                onMouseDown={e => { e.preventDefault(); pickServer(s); }}
                                                className="flex w-full items-center justify-between rounded-md px-2.5 py-2 text-left text-sm hover:bg-accent"
                                            >
                                                <span className="font-mono">{s}</span>
                                                {server === s && <Check className="size-4 text-primary" />}
                                            </button>
                                        ))}
                                        {others.length > 0 && (
                                            <p className="mt-1 border-t border-border px-2.5 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                                                Outros servidores
                                            </p>
                                        )}
                                    </>
                                )}
                                {others.map(s => (
                                    <button
                                        key={s}
                                        type="button"
                                        onMouseDown={e => { e.preventDefault(); pickServer(s); }}
                                        className="flex w-full items-center justify-between rounded-md px-2.5 py-2 text-left text-sm hover:bg-accent"
                                    >
                                        <span className="font-mono">{s}</span>
                                        {server === s && <Check className="size-4 text-primary" />}
                                    </button>
                                ))}
                            </div>
                        )}
                    </div>
                </Field>
                <Field
                    label={`Senha da conta ${license.mt5_login ?? 'MT5'}`}
                    htmlFor={`password-${license.id}`}
                    error={errors.password?.message}
                    hint={hosted
                        ? 'Deixe em branco para manter a senha atual.'
                        : 'Use a senha de negociação do MetaTrader enviada pela corretora (não é a senha de investidor nem a do app do banco).'}
                >
                    <div className="relative">
                        <Input
                            {...register('password', { required: hosted ? false : 'Informe a senha' })}
                            id={`password-${license.id}`}
                            type={showPassword ? 'text' : 'password'}
                            autoComplete="new-password"
                            className="h-11 pr-11"
                        />
                        <button
                            type="button"
                            onClick={() => setShowPassword(v => !v)}
                            aria-label={showPassword ? 'Esconder a senha' : 'Mostrar a senha'}
                            className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground [&_svg]:size-4"
                        >
                            {showPassword ? <EyeOff /> : <Eye />}
                        </button>
                    </div>
                </Field>
            </div>
            {!hosted && (
                <ul className="space-y-1.5 text-xs text-muted-foreground">
                    {PROMISES.map(({ icon: Icon, text }) => (
                        <li key={text} className="flex items-start gap-2"><Icon className="mt-0.5 size-3.5 shrink-0 text-success" /> {text}</li>
                    ))}
                </ul>
            )}
            <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
                {onCancel && (
                    <Button type="button" variant="ghost" className="w-full sm:w-auto" onClick={onCancel}>{cancelLabel}</Button>
                )}
                <Button className="w-full sm:w-auto" loading={isSubmitting}>
                    {!isSubmitting && <Check />} {hosted ? 'Salvar' : price ? 'Continuar para o pagamento' : 'Hospedar minha conta'}
                </Button>
            </div>
            {!hosted && price && (
                <p className="text-center text-xs text-muted-foreground sm:text-right">
                    Uma assinatura separada da assinatura do portfólio. Cancele quando quiser.
                </p>
            )}
        </form>
    );
}
