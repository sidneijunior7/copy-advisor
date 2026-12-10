import { useEffect, useState } from 'react';
import { CheckCircle2, MailWarning, Palette, User } from 'lucide-react';
import api, { type Me } from '../../api';
import Card from '../../components/Card';
import ContactCard from '../../components/client/ContactCard';
import PrivacyCard from '../../components/client/PrivacyCard';
import PageHeader from '../../components/PageHeader';
import ResendLinkButton from '../../components/ResendLinkButton';
import { ThemeToggle } from '../../components/ThemeToggle';
import { Badge } from '../../components/ui/Badge';
import { useTheme } from '../../context/ThemeContext';
import { brokerLabel } from '../../lib/brokers';

export default function ClientAccountPage() {
    const [me, setMe] = useState<Me | null>(null);
    const { theme } = useTheme();

    useEffect(() => {
        api.get<Me>('/me').then(res => setMe(res.data)).catch(e => console.error(e));
    }, []);

    return (
        <div className="space-y-6">
            <PageHeader
                title="Minha conta"
                description="Seus dados de acesso, preferências de notificação, tema e privacidade."
                icon={<User />}
            />

            <Card title="Dados de acesso" description="Seu cadastro e verificação de email." icon={<User />}>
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
                                <div role="status" className="flex flex-col gap-3 rounded-lg border border-warning/40 bg-warning/5 p-3 sm:flex-row sm:items-center sm:justify-between">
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

                        <div className="flex items-center justify-between border-t border-border pt-4">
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
            </Card>

            <ContactCard />
            <PrivacyCard />
        </div>
    );
}
