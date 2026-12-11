import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, CreditCard, MailWarning, Palette, User } from 'lucide-react';
import api, { type Me } from '../../api';
import ContactCard from '../../components/client/ContactCard';
import PrivacyCard from '../../components/client/PrivacyCard';
import SubscriptionsSection from '../../components/client/SubscriptionsSection';
import ResendLinkButton from '../../components/ResendLinkButton';
import { ThemeToggle } from '../../components/ThemeToggle';
import { Badge } from '../../components/ui/Badge';
import { useTheme } from '../../context/ThemeContext';
import { brokerLabel } from '../../lib/brokers';
import { cn } from '../../lib/utils';

type AccountTab = 'subscriptions' | 'profile';

export default function ClientAccountPage({ defaultTab = 'profile' }: { defaultTab?: AccountTab }) {
    const location = useLocation();
    const navigate = useNavigate();
    const [me, setMe] = useState<Me | null>(null);
    const { theme } = useTheme();

    const activeTab: AccountTab = location.pathname.startsWith('/client/subscriptions')
        ? 'subscriptions'
        : location.pathname.startsWith('/client/account')
            ? 'profile'
            : defaultTab;

    useEffect(() => {
        if (activeTab !== 'profile') return;
        api.get<Me>('/me').then(res => setMe(res.data)).catch(e => console.error(e));
    }, [activeTab]);

    const switchTab = (next: AccountTab) => {
        if (next === activeTab) return;
        navigate(next === 'subscriptions' ? '/client/subscriptions' : '/client/account', { replace: true });
    };

    return (
        <div className="mx-auto max-w-3xl space-y-6 py-2 sm:py-4">
            <div className="space-y-4">
                <Link
                    to="/client"
                    className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground"
                >
                    <ArrowLeft className="size-4" /> Início
                </Link>

                <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
                    <div className="space-y-1">
                        <h1 className="font-spartan text-2xl font-bold tracking-tight sm:text-3xl">Minha conta</h1>
                        <p className="text-sm text-muted-foreground">
                            {activeTab === 'subscriptions'
                                ? 'Planos ativos, cobranças, faturas e cancelamento em um só lugar.'
                                : 'Dados de acesso, notificações, aparência e privacidade.'}
                        </p>
                    </div>

                    <div role="tablist" className="inline-flex w-full rounded-xl border border-border/80 bg-card p-1 sm:w-auto">
                        <button
                            type="button"
                            role="tab"
                            aria-selected={activeTab === 'subscriptions'}
                            onClick={() => switchTab('subscriptions')}
                            className={cn(
                                'inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors sm:flex-initial',
                                activeTab === 'subscriptions'
                                    ? 'bg-foreground text-background'
                                    : 'text-muted-foreground hover:text-foreground',
                            )}
                        >
                            <CreditCard className="size-3.5" /> Assinaturas
                        </button>
                        <button
                            type="button"
                            role="tab"
                            aria-selected={activeTab === 'profile'}
                            onClick={() => switchTab('profile')}
                            className={cn(
                                'inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors sm:flex-initial',
                                activeTab === 'profile'
                                    ? 'bg-foreground text-background'
                                    : 'text-muted-foreground hover:text-foreground',
                            )}
                        >
                            <User className="size-3.5" /> Perfil e dados
                        </button>
                    </div>
                </div>
            </div>

            {activeTab === 'subscriptions' ? (
                <SubscriptionsSection />
            ) : (
                <div className="space-y-6">
                    <section className="rounded-2xl border border-border/80 bg-card p-5 sm:p-6">
                        <div className="mb-4 flex items-center gap-2.5">
                            <User className="size-4 text-muted-foreground" strokeWidth={1.6} />
                            <div>
                                <h2 className="font-semibold leading-tight text-foreground">Dados de acesso</h2>
                                <p className="text-xs text-muted-foreground">Seu cadastro e verificação de email.</p>
                            </div>
                        </div>

                        {!me ? (
                            <p className="text-sm text-muted-foreground">Carregando...</p>
                        ) : (
                            <div className="space-y-4 text-sm">
                                <dl className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                                    {me.name && (
                                        <div>
                                            <dt className="text-xs text-muted-foreground">Nome</dt>
                                            <dd className="font-medium">{me.name}</dd>
                                        </div>
                                    )}
                                    <div>
                                        <dt className="text-xs text-muted-foreground">Email</dt>
                                        <dd className="break-all font-medium">{me.email}</dd>
                                    </div>
                                    {me.broker && (
                                        <div>
                                            <dt className="text-xs text-muted-foreground">Corretora</dt>
                                            <dd className="font-medium">{brokerLabel(me.broker, me.broker_other)}</dd>
                                        </div>
                                    )}
                                </dl>

                                {me.email_enabled && (
                                    me.email_verified ? (
                                        <p className="inline-flex items-center gap-1.5 text-xs font-medium text-success">
                                            <CheckCircle2 className="size-4" /> Email confirmado
                                        </p>
                                    ) : (
                                        <div role="status" className="flex flex-col gap-3 rounded-xl border border-warning/40 bg-warning/5 p-3 sm:flex-row sm:items-center sm:justify-between">
                                            <div className="flex items-start gap-2">
                                                <MailWarning className="mt-0.5 size-4 shrink-0 text-warning" />
                                                <div>
                                                    <Badge variant="warning" className="mb-1">Email não confirmado</Badge>
                                                    <p className="text-xs text-muted-foreground">
                                                        Confirme seu email pelo link que enviamos para liberar novas assinaturas e conexões.
                                                    </p>
                                                </div>
                                            </div>
                                            <ResendLinkButton />
                                        </div>
                                    )
                                )}

                                <div className="flex items-center justify-between border-t border-border/60 pt-4">
                                    <div className="flex items-center gap-2">
                                        <Palette className="size-4 text-muted-foreground" />
                                        <div>
                                            <p className="font-medium">Aparência</p>
                                            <p className="text-xs text-muted-foreground">
                                                Tema atual: {theme === 'dark' ? 'Escuro' : 'Claro'}
                                            </p>
                                        </div>
                                    </div>
                                    <ThemeToggle />
                                </div>
                            </div>
                        )}
                    </section>

                    <ContactCard />
                    <PrivacyCard />
                </div>
            )}
        </div>
    );
}
