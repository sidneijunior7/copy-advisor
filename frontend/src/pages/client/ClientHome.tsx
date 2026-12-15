import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { AnimatePresence, MotionConfig, motion } from 'framer-motion';
import {
    ArrowRight,
    ArrowUpRight,
    ChevronRight,
    CreditCard,
    GraduationCap,
    HelpCircle,
    KeyRound,
    RefreshCw,
    ShieldAlert,
    ShieldCheck,
    SlidersHorizontal,
    Store,
    Ticket,
    TrendingUp,
} from 'lucide-react';
import { toast } from 'sonner';
import api, {
    type ClientDashboardData,
    type ClientLicense,
    type Me,
    type MyEducation,
    type MyLicenses,
} from '../../api';
import { EmailReminder } from '../../components/client/MySubscriptions';
import SimulatorBanner from '../../components/simulator/SimulatorBanner';
import NextSteps from '../../components/client/NextSteps';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Field';
import { isActuallyCopying, needsSetup, nextStep } from '../../lib/clientLicense';
import { formatMoney } from '../../lib/money';
import { apiError, cn } from '../../lib/utils';

const EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];

const containerVariants = {
    hidden: { opacity: 0 },
    show: {
        opacity: 1,
        transition: { staggerChildren: 0.05, delayChildren: 0.03 },
    },
};

const itemVariants = {
    hidden: { opacity: 0, y: 12 },
    show: {
        opacity: 1,
        y: 0,
        transition: { duration: 0.45, ease: EASE },
    },
};

const cardClass =
    'group relative flex flex-col justify-between rounded-2xl border border-border/80 bg-card p-6 transition-[border-color,background-color,transform] duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] hover:-translate-y-0.5 hover:border-foreground/25 active:scale-[0.988] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50';

type CardSpec = {
    to: string;
    icon: ReactNode;
    meta?: ReactNode;
    title: string;
    description: string;
    highlight?: boolean;
    desktopClassName?: string;
};

function HubCard({
    to,
    icon,
    meta,
    title,
    description,
    className,
}: {
    to: string;
    icon: ReactNode;
    meta?: ReactNode;
    title: string;
    description: string;
    className?: string;
}) {
    return (
        <motion.div variants={itemVariants} className={className}>
            <Link to={to} className={cn(cardClass, 'h-full')}>
                <div className="flex items-start justify-between gap-4">
                    <span className="text-muted-foreground transition-colors duration-300 group-hover:text-foreground [&_svg]:size-[18px]">
                        {icon}
                    </span>
                    {meta && <div className="text-right">{meta}</div>}
                </div>

                <div className="mt-8 flex items-end justify-between gap-4">
                    <div className="space-y-1.5">
                        <h2 className="text-lg font-semibold tracking-tight text-foreground sm:text-xl">
                            {title}
                        </h2>
                        <p className="text-sm leading-relaxed text-muted-foreground">
                            {description}
                        </p>
                    </div>
                    <ArrowUpRight className="size-4 shrink-0 text-muted-foreground/60 transition-all duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-foreground" />
                </div>
            </Link>
        </motion.div>
    );
}

function MobileCardRows({ cards, maxPerRow = 3 }: { cards: CardSpec[]; maxPerRow?: number }) {
    const rowCount = Math.max(1, Math.ceil(cards.length / maxPerRow));
    const perRow = Math.ceil(cards.length / rowCount);

    return (
        <div className="space-y-3.5 md:hidden">
            {Array.from({ length: rowCount }, (_, r) => {
                const row = cards.slice(r * perRow, (r + 1) * perRow);
                return (
                    <div
                        key={r}
                        className="-mx-4 flex snap-x snap-mandatory scroll-px-4 gap-3 overflow-x-auto px-4 pb-1 scrollbar-none"
                    >
                        {row.map(card => (
                            <HubCard
                                key={card.to}
                                to={card.to}
                                icon={card.icon}
                                meta={card.meta}
                                title={card.title}
                                description={card.description}
                                className={cn(
                                    'w-[78%] shrink-0 snap-start sm:w-[46%] [&>a]:min-h-[156px]',
                                    card.highlight && '[&>a]:border-primary/35 [&>a:hover]:border-primary/60',
                                )}
                            />
                        ))}
                    </div>
                );
            })}
        </div>
    );
}

function ClaimCodeCard({ onClaimed }: { onClaimed: () => void }) {
    const [code, setCode] = useState('');
    const [claiming, setClaiming] = useState(false);

    const claim = async (e: FormEvent) => {
        e.preventDefault();
        if (!code.trim() || claiming) return;
        setClaiming(true);
        try {
            const res = await api.post<ClientLicense>('/me/licenses/claim', { code: code.trim() });
            toast.success(`Portfólio ${res.data.portfolio.name ?? ''} ativado!`, {
                description: `Conta MT5 ${res.data.mt5_login ?? 'conectada'}.`,
            });
            setCode('');
            onClaimed();
        } catch (err) {
            toast.error(apiError(err, 'Código inválido ou expirado.'));
        } finally {
            setClaiming(false);
        }
    };

    return (
        <details className="group rounded-2xl border border-border/70 bg-card/50">
            <summary className="flex cursor-pointer list-none items-center gap-2.5 px-6 py-4 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground [&::-webkit-details-marker]:hidden">
                <Ticket className="size-4" strokeWidth={1.6} />
                <span>Recebeu um código de acesso?</span>
                <ChevronRight className="ml-auto size-4 transition-transform duration-200 group-open:rotate-90" />
            </summary>
            <form onSubmit={claim} className="flex flex-col gap-3 border-t border-border/70 px-6 py-4 sm:flex-row sm:items-center" noValidate>
                <Input
                    value={code}
                    onChange={e => setCode(e.target.value.toUpperCase())}
                    placeholder="Ex.: ABCD-EFGH-JKLM"
                    className="flex-1 font-mono uppercase tracking-wider"
                    autoComplete="off"
                    aria-label="Código de acesso"
                />
                <Button type="submit" loading={claiming} disabled={!code.trim()}>
                    {!claiming && <ShieldCheck />} Ativar código
                </Button>
            </form>
        </details>
    );
}

export default function ClientHome() {
    const [firstName, setFirstName] = useState<string | null>(null);
    const [data, setData] = useState<ClientDashboardData | null>(null);
    const [mine, setMine] = useState<MyLicenses | null>(null);
    const [edu, setEdu] = useState<MyEducation | null>(null);
    const [loading, setLoading] = useState(true);
    const [failed, setFailed] = useState(false);
    const [reload, setReload] = useState(0);
    const [confirmPause, setConfirmPause] = useState(false);
    const [pausingAll, setPausingAll] = useState(false);

    useEffect(() => {
        let active = true;

        Promise.allSettled([
            api.get<Me>('/me'),
            api.get<ClientDashboardData>('/me/dashboard', { params: { days: 30 } }),
            api.get<MyLicenses>('/me/licenses'),
            api.get<MyEducation>('/me/education'),
        ]).then(([meRes, dashRes, licRes, eduRes]) => {
            if (!active) return;

            if (meRes.status === 'fulfilled') {
                const first = meRes.value.data.name?.trim().split(/\s+/)[0] || null;
                setFirstName(first);
            }

            if (dashRes.status === 'fulfilled') {
                setData(dashRes.value.data);
                setFailed(false);
            } else {
                setFailed(true);
            }

            if (licRes.status === 'fulfilled') {
                setMine(licRes.value.data);
            }

            if (eduRes.status === 'fulfilled') {
                setEdu(eduRes.value.data);
            }

            setLoading(false);
        });

        return () => {
            active = false;
        };
    }, [reload]);

    const refresh = () => setReload(n => n + 1);

    const handleMasterToggle = async () => {
        if (!data || pausingAll) return;
        const targetPause = !data.all_paused;
        setPausingAll(true);
        try {
            const res = await api.post<{ paused: boolean; count: number }>('/me/licenses/pause-all', {
                paused: targetPause,
            });
            setConfirmPause(false);
            if (targetPause) {
                toast.warning('Todas as cópias foram pausadas', {
                    description: `Pausa suave em ${res.data.count} portfólios. Novas ordens não serão abertas; as abertas seguem o trader.`,
                });
            } else {
                toast.success('Todas as cópias foram retomadas', {
                    description: `${res.data.count} portfólios voltaram a copiar em tempo real.`,
                });
            }
            refresh();
        } catch (err) {
            toast.error(apiError(err, 'Não foi possível alterar o estado das cópias.'));
        } finally {
            setPausingAll(false);
        }
    };

    if (loading && !data) {
        return (
            <div className="mx-auto max-w-5xl space-y-8 py-4 sm:space-y-10 sm:py-8 lg:py-10">
                <div className="space-y-3">
                    <div className="h-3.5 w-24 animate-pulse rounded bg-muted" />
                    <div className="h-9 w-80 max-w-full animate-pulse rounded bg-muted" />
                </div>
                <div className="space-y-3.5 md:hidden">
                    <div className="-mx-4 flex gap-3 overflow-hidden px-4">
                        <div className="h-[156px] w-[78%] shrink-0 animate-pulse rounded-2xl border border-border/60 bg-card" />
                        <div className="h-[156px] w-[78%] shrink-0 animate-pulse rounded-2xl border border-border/60 bg-card" />
                    </div>
                    <div className="-mx-4 flex gap-3 overflow-hidden px-4">
                        <div className="h-[156px] w-[78%] shrink-0 animate-pulse rounded-2xl border border-border/60 bg-card" />
                        <div className="h-[156px] w-[78%] shrink-0 animate-pulse rounded-2xl border border-border/60 bg-card" />
                    </div>
                </div>
                <div className="hidden space-y-4 md:block">
                    <div className="grid grid-cols-12 gap-4">
                        <div className="col-span-7 h-[168px] animate-pulse rounded-2xl border border-border/60 bg-card" />
                        <div className="col-span-5 h-[168px] animate-pulse rounded-2xl border border-border/60 bg-card" />
                    </div>
                    <div className="grid grid-cols-3 gap-4">
                        <div className="h-[148px] animate-pulse rounded-2xl border border-border/60 bg-card" />
                        <div className="h-[148px] animate-pulse rounded-2xl border border-border/60 bg-card" />
                        <div className="h-[148px] animate-pulse rounded-2xl border border-border/60 bg-card" />
                    </div>
                </div>
            </div>
        );
    }

    if (failed && !data) {
        return (
            <div className="mx-auto max-w-5xl py-10">
                <div className="rounded-2xl border border-border/80 bg-card p-8 text-center">
                    <ShieldAlert className="mx-auto mb-3 size-9 text-destructive" strokeWidth={1.6} />
                    <h2 className="text-lg font-semibold">Não foi possível carregar sua página inicial</h2>
                    <p className="mt-1 text-sm text-muted-foreground">Verifique sua conexão e tente novamente.</p>
                    <Button onClick={refresh} className="mt-4" variant="outline">
                        <RefreshCw className="size-4" /> Tentar novamente
                    </Button>
                </div>
            </div>
        );
    }

    const isLead = data?.is_lead ?? false;
    const licenses = mine?.licenses ?? [];
    const totalLicenses = licenses.length || (data?.traders.length ?? 0);
    const copyingNow = licenses.filter(isActuallyCopying).length;
    const attentionCount = licenses.filter(l => nextStep(l) !== null).length;
    const hasToggleable = licenses.some(l => l.is_active && l.valid && !needsSetup(l));

    // Active subscriptions & monthly total per currency
    let activeSubsCount = 0;
    const totalsByCurrency: Record<string, number> = {};
    for (const l of licenses) {
        if (l.billing?.renewing && !l.billing.cancel_at_period_end) {
            activeSubsCount += 1;
            if (l.billing.plan) {
                const amount = l.billing.plan.price * (l.billing.plan.per_contract ? l.billing.quantity : 1);
                const monthly = l.billing.plan.days > 0 ? amount * (30 / l.billing.plan.days) : amount;
                totalsByCurrency[l.billing.plan.currency] = (totalsByCurrency[l.billing.plan.currency] ?? 0) + monthly;
            }
        }
        if (l.hosting && !l.hosting.billing.exempt && l.hosting.billing.renewing && !l.hosting.billing.cancel_at_period_end) {
            activeSubsCount += 1;
            if (mine?.hosting_price) {
                const hp = mine.hosting_price;
                const monthly = hp.days > 0 ? hp.price * (30 / hp.days) : hp.price;
                totalsByCurrency[hp.currency] = (totalsByCurrency[hp.currency] ?? 0) + monthly;
            }
        }
    }
    const currencyKeys = Object.keys(totalsByCurrency);
    const singleCurrencyTotal = currencyKeys.length === 1
        ? `${formatMoney(totalsByCurrency[currencyKeys[0]], currencyKeys[0])}/mês`
        : null;

    // Lead education progress
    const modules = (edu?.modules ?? []).filter(m => m.lessons.length > 0);
    const firstModule = modules.find(m => m.lessons.some(l => !l.completed)) ?? modules[0];
    const nextLesson = firstModule ? (firstModule.lessons.find(l => !l.completed) ?? firstModule.lessons[0]) : null;
    const watched = firstModule ? firstModule.lessons.filter(l => l.completed).length : 0;
    const totalLessons = firstModule ? firstModule.lessons.length : 0;

    const profitToday = data?.profit_today ?? 0;
    const profitMonth = data?.profit_month ?? 0;
    const currency = data?.currency ?? 'BRL';
    const hasTradesToday = (data?.trades_today ?? 0) > 0;

    const leadCards: CardSpec[] = [
        {
            to: '/marketplace',
            highlight: true,
            desktopClassName: 'md:col-span-7 [&>a]:min-h-[176px] [&>a]:border-primary/35 [&>a:hover]:border-primary/60',
            icon: <Store strokeWidth={1.6} />,
            meta: data && data.lead_highlights.length > 0 ? (
                <span className="font-mono text-xs text-muted-foreground">
                    {data.lead_highlights.length} disponíveis
                </span>
            ) : null,
            title: 'Contratar um portfólio',
            description: 'Veja resultados reais, compare riscos e simule com o seu capital antes de decidir.',
        },
        {
            to: nextLesson ? `/client/education/${nextLesson.id}` : '/client/education',
            desktopClassName: 'md:col-span-5 [&>a]:min-h-[176px]',
            icon: <GraduationCap strokeWidth={1.6} />,
            meta: (
                <span className="font-mono text-xs text-muted-foreground">
                    {totalLessons > 0 ? `${watched}/${totalLessons} aulas` : 'Comece aqui'}
                </span>
            ),
            title: 'Entender como funciona',
            description: 'Aulas curtas explicando copy trade, corretora e segurança.',
        },
        {
            to: '/client/education?aba=duvidas',
            desktopClassName: '[&>a]:min-h-[136px]',
            icon: <HelpCircle strokeWidth={1.6} />,
            meta: <span className="text-xs text-muted-foreground">Respostas diretas</span>,
            title: 'Tirar minhas dúvidas',
            description: 'Conta na corretora, pausar, cancelar e como seu dinheiro fica protegido.',
        },
        {
            to: '/client/account',
            desktopClassName: '[&>a]:min-h-[136px]',
            icon: <SlidersHorizontal strokeWidth={1.6} />,
            meta: <span className="text-xs text-muted-foreground">Preferências</span>,
            title: 'Configurações da conta',
            description: 'Atualize seu WhatsApp, e-mails, aparência e dados pessoais.',
        },
    ];

    const activeCards: CardSpec[] = [
        {
            to: '/client/results',
            desktopClassName: 'md:col-span-7 [&>a]:min-h-[168px]',
            icon: <TrendingUp strokeWidth={1.6} />,
            meta: (
                <div className="space-y-0.5">
                    <p className={cn(
                        'font-mono text-sm font-semibold tabular-nums',
                        profitToday > 0 ? 'text-success' : profitToday < 0 ? 'text-destructive' : 'text-foreground',
                    )}>
                        {profitToday > 0 ? '+' : ''}{formatMoney(profitToday, currency)}
                    </p>
                    <p className="font-mono text-[11px] text-muted-foreground tabular-nums">
                        {hasTradesToday
                            ? `hoje · 30d: ${profitMonth > 0 ? '+' : ''}${formatMoney(profitMonth, currency)}`
                            : `30d: ${profitMonth > 0 ? '+' : ''}${formatMoney(profitMonth, currency)}`}
                    </p>
                </div>
            ),
            title: 'Ver meus resultados',
            description: 'Acompanhe seus lucros, curva de evolução e operações fechadas.',
        },
        {
            to: '/client/licenses',
            desktopClassName: 'md:col-span-5 [&>a]:min-h-[168px]',
            icon: <KeyRound strokeWidth={1.6} />,
            meta: (
                <span className="inline-flex items-center gap-1.5 font-mono text-xs text-muted-foreground tabular-nums">
                    <span className={cn(
                        'size-1.5 rounded-full',
                        copyingNow > 0 ? 'bg-success' : attentionCount > 0 ? 'bg-warning' : 'bg-muted-foreground',
                    )} />
                    {attentionCount > 0
                        ? `${attentionCount} ${attentionCount === 1 ? 'precisa de ação' : 'precisam de ação'}`
                        : data?.all_paused
                            ? 'Pausadas'
                            : `${copyingNow} copiando`}
                </span>
            ),
            title: 'Minhas cópias',
            description: 'Veja o status de cada conta, pause ou retome quando quiser.',
        },
        {
            to: '/marketplace',
            desktopClassName: '[&>a]:min-h-[148px]',
            icon: <Store strokeWidth={1.6} />,
            meta: <span className="text-xs text-muted-foreground">Catálogo</span>,
            title: 'Contratar um portfólio',
            description: 'Compare resultados reais e simule com o seu capital.',
        },
        {
            to: '/client/subscriptions',
            desktopClassName: '[&>a]:min-h-[148px]',
            icon: <CreditCard strokeWidth={1.6} />,
            meta: (
                <span className="font-mono text-xs text-muted-foreground tabular-nums">
                    {activeSubsCount > 0
                        ? `${activeSubsCount} ${activeSubsCount === 1 ? 'ativa' : 'ativas'}${singleCurrencyTotal ? ` · ${singleCurrencyTotal}` : ''}`
                        : 'Planos e faturas'}
                </span>
            ),
            title: 'Assinaturas e planos',
            description: 'Altere o tamanho da cópia, veja faturas ou cancele.',
        },
        {
            to: '/client/education',
            desktopClassName: '[&>a]:min-h-[148px]',
            icon: <GraduationCap strokeWidth={1.6} />,
            meta: <span className="text-xs text-muted-foreground">Aulas e FAQ</span>,
            title: 'Ajuda e aulas',
            description: 'Vídeos curtos e respostas diretas para o dia a dia.',
        },
        {
            to: '/client/account',
            icon: <SlidersHorizontal strokeWidth={1.6} />,
            meta: <span className="text-xs text-muted-foreground">Preferências</span>,
            title: 'Configurações da conta',
            description: 'WhatsApp, notificações por e-mail, tema e privacidade.',
        },
    ];

    const accountCard = activeCards[5];

    return (
        <MotionConfig reducedMotion="user">
            <motion.div
                variants={containerVariants}
                initial="hidden"
                animate="show"
                className="mx-auto max-w-5xl space-y-8 py-4 sm:space-y-10 sm:py-8 lg:py-10"
            >
                {/* Editorial Header */}
                <motion.header
                    variants={itemVariants}
                    className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end"
                >
                    <div className="space-y-2">
                        <p className="text-xs font-medium uppercase tracking-[0.16em] text-muted-foreground">
                            {firstName ? `Olá, ${firstName}` : 'Bem-vindo'}
                        </p>
                        <h1 className="font-spartan text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
                            O que você gostaria de fazer agora?
                        </h1>
                    </div>

                    {!isLead && (
                        <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                            <span className="inline-flex items-center gap-2 font-mono tabular-nums">
                                <span className={cn(
                                    'size-2 rounded-full',
                                    copyingNow > 0 ? 'bg-success' : attentionCount > 0 ? 'bg-warning' : 'bg-muted-foreground',
                                )} />
                                {data?.all_paused
                                    ? 'Todas pausadas'
                                    : `${copyingNow} de ${totalLicenses} copiando`}
                            </span>
                            {hasToggleable && (
                                <>
                                    <span className="text-border" aria-hidden="true">·</span>
                                    <button
                                        type="button"
                                        onClick={() => setConfirmPause(v => !v)}
                                        className="font-medium text-muted-foreground underline-offset-4 transition-colors hover:text-foreground hover:underline"
                                    >
                                        {data?.all_paused ? 'Retomar todas' : 'Pausar todas'}
                                    </button>
                                </>
                            )}
                        </div>
                    )}
                </motion.header>

                {/* Inline confirmation for master pause/resume */}
                <AnimatePresence>
                    {confirmPause && data && (
                        <motion.div
                            role="alert"
                            initial={{ opacity: 0, y: -6 }}
                            animate={{ opacity: 1, y: 0 }}
                            exit={{ opacity: 0, y: -6 }}
                            transition={{ duration: 0.25, ease: EASE }}
                            className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4 sm:flex-row sm:items-center sm:justify-between"
                        >
                            <div className="space-y-0.5 text-sm">
                                <p className="font-medium text-foreground">
                                    {data.all_paused ? 'Retomar todas as cópias agora?' : 'Pausar todas as cópias?'}
                                </p>
                                <p className="text-xs text-muted-foreground">
                                    {data.all_paused
                                        ? 'Seus portfólios válidos voltarão a abrir novas operações normalmente.'
                                        : 'Nenhuma nova operação será aberta. As já abertas seguem o trader até fechar e sua assinatura continua ativa.'}
                                </p>
                            </div>
                            <div className="flex shrink-0 gap-2">
                                <Button
                                    size="sm"
                                    variant={data.all_paused ? 'default' : 'warning'}
                                    loading={pausingAll}
                                    onClick={handleMasterToggle}
                                >
                                    {data.all_paused ? 'Confirmar retomada' : 'Confirmar pausa'}
                                </Button>
                                <Button
                                    size="sm"
                                    variant="ghost"
                                    disabled={pausingAll}
                                    onClick={() => setConfirmPause(false)}
                                >
                                    Cancelar
                                </Button>
                            </div>
                        </motion.div>
                    )}
                </AnimatePresence>

                <EmailReminder />
                <SimulatorBanner />
                {!isLead && mine && <NextSteps licenses={mine.licenses} />}

                {isLead ? (
                    <>
                        {/* Mobile: horizontal slide rows (max 3 per row -> 2 + 2) */}
                        <MobileCardRows cards={leadCards} maxPerRow={3} />

                        {/* Desktop: Bento Grid */}
                        <div className="hidden space-y-4 md:block">
                            <div className="grid grid-cols-12 gap-4">
                                {leadCards.slice(0, 2).map(card => (
                                    <HubCard
                                        key={card.to}
                                        to={card.to}
                                        icon={card.icon}
                                        meta={card.meta}
                                        title={card.title}
                                        description={card.description}
                                        className={card.desktopClassName}
                                    />
                                ))}
                            </div>

                            <div className="grid grid-cols-2 gap-4">
                                {leadCards.slice(2).map(card => (
                                    <HubCard
                                        key={card.to}
                                        to={card.to}
                                        icon={card.icon}
                                        meta={card.meta}
                                        title={card.title}
                                        description={card.description}
                                        className={card.desktopClassName}
                                    />
                                ))}
                            </div>
                        </div>

                        <motion.p
                            variants={itemVariants}
                            className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-center text-xs text-muted-foreground"
                        >
                            <span>O dinheiro fica na sua corretora</span>
                            <span aria-hidden="true">·</span>
                            <span>Pause ou cancele quando quiser</span>
                            <span aria-hidden="true">·</span>
                            <span>Risco transparente antes de assinar</span>
                        </motion.p>

                        <motion.div variants={itemVariants}>
                            <ClaimCodeCard onClaimed={refresh} />
                        </motion.div>
                    </>
                ) : (
                    <>
                        {/* Mobile: horizontal slide rows (max 3 per row -> 3 + 3) */}
                        <MobileCardRows cards={activeCards} maxPerRow={3} />

                        {/* Desktop: Bento Grid + Account Strip */}
                        <div className="hidden space-y-4 md:block">
                            <div className="grid grid-cols-12 gap-4">
                                {activeCards.slice(0, 2).map(card => (
                                    <HubCard
                                        key={card.to}
                                        to={card.to}
                                        icon={card.icon}
                                        meta={card.meta}
                                        title={card.title}
                                        description={card.description}
                                        className={card.desktopClassName}
                                    />
                                ))}
                            </div>

                            <div className="grid grid-cols-3 gap-4">
                                {activeCards.slice(2, 5).map(card => (
                                    <HubCard
                                        key={card.to}
                                        to={card.to}
                                        icon={card.icon}
                                        meta={card.meta}
                                        title={card.title}
                                        description={card.description}
                                        className={card.desktopClassName}
                                    />
                                ))}
                            </div>

                            <motion.div variants={itemVariants}>
                                <Link
                                    to={accountCard.to}
                                    className="group flex items-center justify-between gap-4 rounded-2xl border border-border/70 bg-card/60 px-6 py-4 transition-[border-color,background-color] duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] hover:border-foreground/25 hover:bg-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50"
                                >
                                    <div className="flex min-w-0 items-center gap-3.5">
                                        <SlidersHorizontal
                                            className="size-[18px] shrink-0 text-muted-foreground transition-colors duration-300 group-hover:text-foreground"
                                            strokeWidth={1.6}
                                        />
                                        <div className="min-w-0">
                                            <p className="text-sm font-semibold text-foreground">{accountCard.title}</p>
                                            <p className="truncate text-xs text-muted-foreground">
                                                {accountCard.description}
                                            </p>
                                        </div>
                                    </div>
                                    <ArrowRight className="size-4 shrink-0 text-muted-foreground/70 transition-transform duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] group-hover:translate-x-1 group-hover:text-foreground" />
                                </Link>
                            </motion.div>
                        </div>
                    </>
                )}
            </motion.div>
        </MotionConfig>
    );
}
