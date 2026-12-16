import { useCallback, useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { MailCheck, Plug, RefreshCw } from 'lucide-react';
import { toast } from 'sonner';
import api, { type ClientLicense, type Me } from '../../api';
import Card from '../Card';
import B3AccountNotice from '../market/B3AccountNotice';
import ResendLinkButton from '../ResendLinkButton';
import { Button } from '../ui/Button';
import { Field, Input } from '../ui/Field';
import { apiError } from '../../lib/utils';

type AccountForm = { mt5_login: string };

// A license bought without the account: the step between paying and copying
export default function ConnectAccount({ license, onDone }: { license: ClientLicense; onDone: () => void }) {
    const [me, setMe] = useState<Me | null>(null);
    const [checking, setChecking] = useState(false);
    const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<AccountForm>();

    const fetchMe = useCallback(() => {
        return api.get<Me>('/me')
            .then(res => setMe(res.data))
            .catch(e => console.error(e));
    }, []);

    const checkNow = () => {
        setChecking(true);
        void fetchMe().finally(() => setChecking(false));
    };

    useEffect(() => {
        void fetchMe();
        const onVisible = () => {
            if (document.visibilityState === 'visible') void fetchMe();
        };
        document.addEventListener('visibilitychange', onVisible);
        return () => document.removeEventListener('visibilitychange', onVisible);
    }, [fetchMe]);

    const connect = async ({ mt5_login }: AccountForm) => {
        try {
            await api.put<ClientLicense>(`/me/licenses/${license.id}/account`, { mt5_login: Number(mt5_login) });
            toast.success(`Conta ${mt5_login} conectada`, {
                description: `${license.promo ? `Seus ${license.promo.free_days} dias grátis começaram. ` : ''}Agora escolha como copiar: hospedado ou no seu computador.`,
            });
            onDone();
        } catch (e) {
            console.error(e);
            toast.error(apiError(e, 'Não foi possível conectar a conta.'));
        }
    };

    if (me?.email_enabled && !me.email_verified) {
        return (
            <Card title="Confirme seu email" icon={<MailCheck />}>
                <div className="space-y-3 text-sm">
                    <p>Falta só isso para conectar sua conta MT5: o link está na sua caixa de entrada ({me.email}).</p>
                    <div className="flex flex-wrap items-center gap-2">
                        <Button type="button" size="sm" variant="outline" loading={checking} onClick={checkNow}>
                            {!checking && <RefreshCw />} Já confirmei meu email
                        </Button>
                        <ResendLinkButton />
                    </div>
                </div>
            </Card>
        );
    }
    return (
        <Card
            title="Conecte sua conta MT5"
            description={license.promo && !license.promo.started_at
                ? `A conta da corretora que vai copiar este portfólio. Seus ${license.promo.free_days} dias grátis começam ao conectar.`
                : 'A conta da corretora que vai copiar este portfólio.'}
            icon={<Plug />}
        >
            <B3AccountNotice markets={license.listing_markets ?? []} className="mb-4" />
            <form onSubmit={handleSubmit(connect)} className="flex flex-col gap-3 sm:flex-row sm:items-start" noValidate>
                <Field label="Número da conta" htmlFor="connect-login" error={errors.mt5_login?.message} className="flex-1"
                    hint="Somente números — é o login do MetaTrader 5 enviado pela corretora.">
                    <Input
                        {...register('mt5_login', { required: 'Informe a conta', pattern: { value: /^\d{1,12}$/, message: 'Só números' } })}
                        id="connect-login"
                        inputMode="numeric"
                        placeholder="Ex.: 12345678"
                        className="font-mono"
                    />
                </Field>
                <Button className="sm:mt-6" loading={isSubmitting}>Conectar</Button>
            </form>
            <details className="mt-4 text-xs text-muted-foreground">
                <summary className="cursor-pointer font-medium hover:text-foreground">
                    Onde encontro o número da minha conta MT5?
                </summary>
                <ul className="mt-2 list-disc space-y-1 pl-4">
                    <li>No email da corretora com o assunto de ativação do MetaTrader 5.</li>
                    <li>No topo da janela do MetaTrader 5 no seu computador.</li>
                    <li>No painel <strong>Navegador › Contas</strong> dentro do próprio MetaTrader 5.</li>
                </ul>
            </details>
        </Card>
    );
}
