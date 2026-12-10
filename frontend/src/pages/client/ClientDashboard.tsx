import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
    Activity,
    ArrowLeft,
    ArrowRight,
    BarChart3,
    Calendar,
    CheckCircle2,
    ChevronRight,
    Layers,
    Pause,
    Play,
    Radio,
    RefreshCw,
    ShieldAlert,
    Store,
    TrendingDown,
    TrendingUp,
} from 'lucide-react';
import { toast } from 'sonner';
import api, { type ClientDashboardData, type MyLicenses } from '../../api';
import LineChart from '../../components/charts/LineChart';
import CopyToggle from '../../components/client/CopyToggle';
import { HostingOfferList } from '../../components/client/HostingOffer';
import { EmailReminder } from '../../components/client/MySubscriptions';
import NextSteps from '../../components/client/NextSteps';
import EmptyState from '../../components/EmptyState';
import KPICard from '../../components/KPICard';
import PageHeader from '../../components/PageHeader';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { copyState, hostingCandidates, isActuallyCopying, needsSetup, nextStep } from '../../lib/clientLicense';
import { formatMoney } from '../../lib/money';
import { apiError, cn, formatDate } from '../../lib/utils';
import SlideRow from '../../components/SlideRow';

const POLL_MS = 15_000;

export default function ClientDashboard() {
    const [data, setData] = useState<ClientDashboardData | null>(null);
    const [loading, setLoading] = useState(true);
    const [failed, setFailed] = useState(false);
    const [days, setDays] = useState(30);
    const [reload, setReload] = useState(0);
    const [masterPausing, setMasterPausing] = useState(false);
    const [confirmMaster, setConfirmMaster] = useState(false);
    const [mine, setMine] = useState<MyLicenses | null>(null);

    useEffect(() => {
        let active = true;
        const load = () => {
            api.get<ClientDashboardData>('/me/dashboard', { params: { days } })
                .then(res => {
                    if (active) {
                        setData(res.data);
                        setFailed(false);
                    }
                })
                .catch(err => {
                    console.error(err);
                    if (active) setFailed(true);
                })
                .finally(() => {
                    if (active) setLoading(false);
                });
        };

        const loadLicenses = () => {
            api.get<MyLicenses>('/me/licenses')
                .then(res => { if (active) setMine(res.data); })
                .catch(err => console.error(err));
        };

        load();
        loadLicenses();
        const timer = window.setInterval(() => { load(); loadLicenses(); }, POLL_MS);
        return () => {
            active = false;
            window.clearInterval(timer);
        };
    }, [days, reload]);

    const refresh = () => {
        setReload(n => n + 1);
    };

    const handleMasterToggle = async () => {
        if (!data || masterPausing) return;
        const targetPause = !data.all_paused;
        setMasterPausing(true);
        try {
            const res = await api.post<{ paused: boolean; count: number }>('/me/licenses/pause-all', {
                paused: targetPause,
            });
            setConfirmMaster(false);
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
            toast.error(apiError(err, 'Não foi possível alterar o estado geral.'));
        } finally {
            setMasterPausing(false);
        }
    };

    if (loading && !data) {
        return (
            <div className="space-y-6">
                <Link to="/client" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground">
                    <ArrowLeft className="size-4" /> Início
                </Link>
                <PageHeader
                    title="Meus resultados"
                    description="Carregando métricas e desempenho da sua conta..."
                    icon={<Activity />}
                />
                <SlideRow className="md:grid-cols-2 md:gap-4 lg:grid-cols-4">
                    {[1, 2, 3, 4].map(i => (
                        <div key={i} className="panel h-28 animate-pulse p-4" />
                    ))}
                </SlideRow>
            </div>
        );
    }

    if (failed && !data) {
        return (
            <div className="space-y-6">
                <Link to="/client" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground">
                    <ArrowLeft className="size-4" /> Início
                </Link>
                <PageHeader title="Meus resultados" description="Lucros, curva de evolução, estratégias e controle das suas cópias." icon={<Activity />} />
                <div className="panel p-8 text-center">
                    <ShieldAlert className="mx-auto mb-3 size-10 text-destructive" />
                    <h3 className="text-lg font-semibold">Não foi possível carregar os resultados</h3>
                    <p className="mt-1 text-sm text-muted-foreground">Verifique sua conexão ou tente novamente.</p>
                    <Button onClick={refresh} className="mt-4" variant="outline">
                        <RefreshCw className="size-4" /> Tentar novamente
                    </Button>
                </div>
            </div>
        );
    }

    if (data?.is_lead) {
        return (
            <div className="space-y-6">
                <Link to="/client" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground">
                    <ArrowLeft className="size-4" /> Início
                </Link>
                <PageHeader
                    title="Meus resultados"
                    description="Lucros, curva de evolução, estratégias e controle das suas cópias."
                    icon={<Activity />}
                />
                <div className="panel">
                    <EmptyState
                        icon={<TrendingUp />}
                        title="Você ainda não tem resultados para acompanhar"
                        description="Assim que contratar e ativar um portfólio, seus lucros e gráficos aparecem aqui."
                        action={<Link to="/marketplace"><Button><Store /> Contratar um portfólio</Button></Link>}
                    />
                </div>
            </div>
        );
    }

    const {
        profit_today,
        trades_today,
        profit_week,
        trades_week,
        profit_month,
        trades_month,
        currency,
        curve,
        running_today,
        traders,
        all_paused,
    } = data!;

    const totalOpenPositions = traders.reduce((acc, t) => acc + t.open_positions, 0);
    const totalLicenses = mine ? mine.licenses.length : traders.length;
    const copyingNow = mine ? mine.licenses.filter(isActuallyCopying).length : 0;
    const attentionCount = mine ? mine.licenses.filter(l => nextStep(l) !== null).length : 0;
    const hasToggleable = mine
        ? mine.licenses.some(l => l.is_active && l.valid && !needsSetup(l))
        : traders.some(t => t.valid);

    // First-time buyer whose copies still need setup/connection and has no trade history yet
    const activationFocus = mine != null
        && mine.licenses.length > 0
        && mine.licenses.every(l => !isActuallyCopying(l) && nextStep(l) !== null)
        && trades_month === 0
        && totalOpenPositions === 0;

    const hasAccount = mine ? mine.licenses.some(l => l.mt5_login != null) : false;

    const chartSeries = curve.length > 0 ? [{
        key: 'cumulative',
        label: 'Lucro acumulado',
        color: 'var(--viz-series-1)',
        points: curve.map(p => ({
            t: new Date(p.t).getTime(),
            v: p.v,
        })),
    }] : [];

    const statusSubValue = attentionCount > 0
        ? `${attentionCount} ${attentionCount === 1 ? 'cópia precisa' : 'cópias precisam'} de ação`
        : totalOpenPositions > 0
            ? `${totalOpenPositions} ${totalOpenPositions === 1 ? 'ordem aberta agora' : 'ordens abertas agora'}`
            : 'Nenhuma ordem aberta no momento';

    const kpiCards = (
        <SlideRow className="md:grid-cols-2 md:gap-4 lg:grid-cols-4">
            <KPICard
                label="Lucro Hoje"
                value={
                    <span className={cn(profit_today > 0 && 'text-success', profit_today < 0 && 'text-destructive')}>
                        {profit_today > 0 ? '+' : ''}{formatMoney(profit_today, currency)}
                    </span>
                }
                subValue={`${trades_today} ${trades_today === 1 ? 'operação fechada' : 'operações fechadas'} hoje`}
                icon={profit_today >= 0 ? <TrendingUp className="size-4" /> : <TrendingDown className="size-4" />}
            />

            <KPICard
                label="Lucro na Semana (7d)"
                value={
                    <span className={cn(profit_week > 0 && 'text-success', profit_week < 0 && 'text-destructive')}>
                        {profit_week > 0 ? '+' : ''}{formatMoney(profit_week, currency)}
                    </span>
                }
                subValue={`${trades_week} ${trades_week === 1 ? 'operação' : 'operações'} no período`}
                icon={<Calendar className="size-4" />}
            />

            <KPICard
                label="Lucro no Mês (30d)"
                value={
                    <span className={cn(profit_month > 0 && 'text-success', profit_month < 0 && 'text-destructive')}>
                        {profit_month > 0 ? '+' : ''}{formatMoney(profit_month, currency)}
                    </span>
                }
                subValue={`${trades_month} ${trades_month === 1 ? 'operação' : 'operações'} no período`}
                icon={<BarChart3 className="size-4" />}
            />

            <KPICard
                label="Cópias rodando"
                value={
                    <span className="inline-flex items-center gap-2">
                        <span className={cn(
                            'size-2.5 rounded-full',
                            copyingNow > 0 ? 'bg-success animate-pulse' : attentionCount > 0 ? 'bg-warning' : 'bg-muted-foreground',
                        )} />
                        {mine ? `${copyingNow} de ${totalLicenses} copiando` : 'Carregando…'}
                    </span>
                }
                subValue={statusSubValue}
                icon={<Radio className="size-4" />}
            />
        </SlideRow>
    );

    if (activationFocus && mine) {
        return (
            <div className="space-y-6 animate-fade-in">
                <Link to="/client" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground">
                    <ArrowLeft className="size-4" /> Início
                </Link>
                <div className="flex items-start justify-between gap-3 sm:items-center">
                    <div className="min-w-0">
                        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Meus resultados</h1>
                        <p className="text-sm text-muted-foreground">
                            Falta pouco para você começar a copiar no automático.
                        </p>
                    </div>
                    <Button variant="ghost" size="icon" onClick={refresh} title="Atualizar dados agora" aria-label="Atualizar dados agora" className="size-9">
                        <RefreshCw className="size-4" />
                    </Button>
                </div>

                <EmailReminder />

                <section className="panel space-y-4 p-5 sm:p-6">
                    <div className="space-y-1">
                        <h2 className="text-lg font-semibold">Caminho até sua primeira cópia</h2>
                        <p className="text-sm text-muted-foreground">
                            Assim que concluir os passos abaixo, seus resultados e gráficos passam a aparecer aqui automaticamente.
                        </p>
                    </div>
                    <ol className="grid gap-3 sm:grid-cols-3">
                        <li className="flex items-center gap-2.5 rounded-lg border border-success/30 bg-success/5 p-3 text-sm font-medium">
                            <CheckCircle2 className="size-5 shrink-0 text-success" />
                            <span>1. Assinatura confirmada</span>
                        </li>
                        <li className={cn(
                            'flex items-center gap-2.5 rounded-lg border p-3 text-sm font-medium',
                            hasAccount ? 'border-success/30 bg-success/5' : 'border-primary/40 bg-primary/5',
                        )}>
                            {hasAccount
                                ? <CheckCircle2 className="size-5 shrink-0 text-success" />
                                : <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-bold text-primary-foreground">2</span>}
                            <span>2. Conectar conta MT5</span>
                        </li>
                        <li className="flex items-center gap-2.5 rounded-lg border border-border bg-card p-3 text-sm font-medium text-muted-foreground">
                            <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-bold text-foreground">3</span>
                            <span>3. Escolher nuvem ou PC</span>
                        </li>
                    </ol>
                </section>

                <NextSteps licenses={mine.licenses} />

                <details className="group panel">
                    <summary className="cursor-pointer list-none p-4 text-sm font-medium text-muted-foreground hover:text-foreground">
                        Ver resumo da conta (sem operações ainda)
                    </summary>
                    <div className="border-t border-border p-4">{kpiCards}</div>
                </details>
            </div>
        );
    }

    return (
        <div className="space-y-6 sm:space-y-8 animate-fade-in">
            <Link to="/client" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground">
                <ArrowLeft className="size-4" /> Início
            </Link>
            {/* Header with Title & Master Controls */}
            <div className="flex flex-wrap items-start justify-between gap-3 sm:items-center">
                <div className="min-w-0">
                    <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Meus resultados</h1>
                    <p className="text-sm text-muted-foreground">
                        Lucros, curva de evolução, estratégias e controle das suas cópias.
                    </p>
                </div>

                <div className="flex shrink-0 items-center gap-2">
                    {hasToggleable && (
                        <Button
                            variant={all_paused ? 'default' : 'outline'}
                            size="sm"
                            onClick={() => setConfirmMaster(v => !v)}
                            loading={masterPausing}
                            className={cn(
                                all_paused
                                    ? 'bg-success text-success-foreground shadow-none hover:bg-success/90'
                                    : 'border-warning/50 text-warning hover:bg-warning/10',
                            )}
                        >
                            {!masterPausing && (all_paused ? <Play className="size-3.5 fill-current" /> : <Pause className="size-3.5 fill-current" />)}
                            {all_paused ? 'Retomar todas' : 'Pausar todas'}
                        </Button>
                    )}

                    <Button variant="ghost" size="icon" onClick={refresh} title="Atualizar dados agora" aria-label="Atualizar dados agora" className="size-9">
                        <RefreshCw className="size-4" />
                    </Button>
                </div>
            </div>

            {confirmMaster && (
                <div role="alert" className={cn(
                    'flex flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-center sm:justify-between',
                    all_paused ? 'border-success/40 bg-success/5' : 'border-warning/40 bg-warning/5',
                )}>
                    <div className="space-y-1 text-sm">
                        <p className="font-semibold">
                            {all_paused ? 'Retomar todas as cópias agora?' : 'Pausar todas as cópias?'}
                        </p>
                        <p className="text-xs text-muted-foreground">
                            {all_paused
                                ? 'Seus portfólios válidos voltarão a abrir e copiar novas operações em tempo real.'
                                : 'Nenhuma nova operação será aberta. As operações já abertas continuam sendo acompanhadas até fechar. Sua assinatura continua ativa.'}
                        </p>
                    </div>
                    <div className="flex shrink-0 gap-2">
                        <Button size="sm" variant={all_paused ? 'default' : 'warning'} loading={masterPausing} onClick={handleMasterToggle}>
                            {all_paused ? 'Confirmar retomada' : 'Confirmar pausa'}
                        </Button>
                        <Button size="sm" variant="ghost" disabled={masterPausing} onClick={() => setConfirmMaster(false)}>
                            Cancelar
                        </Button>
                    </div>
                </div>
            )}

            <EmailReminder />

            {/* Actionable items first */}
            {mine && <NextSteps licenses={mine.licenses} />}

            {/* Top KPI Cards Row */}
            {kpiCards}

            {/* Primary section: Your Copies (above the chart so pause/status are effortless on mobile) */}
            <div className="space-y-4">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                    <div>
                        <h2 className="text-xl font-bold tracking-tight">Suas cópias</h2>
                        <p className="text-xs text-muted-foreground">
                            Pausar interrompe apenas novas entradas: posições já abertas continuam sendo acompanhadas até fechar.
                        </p>
                    </div>

                    <Link to="/client/licenses" className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline">
                        Ver todas em Minhas cópias <ChevronRight className="size-3.5" />
                    </Link>
                </div>

                <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
                    {traders.map(t => {
                        const lic = mine?.licenses.find(l => l.id === t.license_id);
                        const state = lic ? copyState(lic) : null;
                        const canToggle = lic ? (lic.valid && !needsSetup(lic)) : t.valid;
                        return (
                            <div
                                key={t.license_id}
                                className={cn(
                                    'panel flex flex-col space-y-4 p-5 transition-all',
                                    t.is_paused ? 'border-warning/30 opacity-90' : 'hover:border-primary/40',
                                )}
                            >
                                <div className="flex items-start justify-between gap-3">
                                    <div className="min-w-0">
                                        <h3 className="truncate text-base font-semibold leading-tight">{t.portfolio_name}</h3>
                                        {t.manager_name && (
                                            <p className="text-xs text-muted-foreground">por {t.manager_name}</p>
                                        )}
                                    </div>

                                    <Badge variant={state?.variant ?? (t.is_paused ? 'warning' : 'muted')} className="shrink-0 text-xs">
                                        {state?.label ?? (t.is_paused ? 'Pausado' : '…')}
                                    </Badge>
                                </div>

                                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                                    {t.mt5_login && (
                                        <span className="font-mono">Conta MT5: {t.mt5_login}</span>
                                    )}
                                    <span>
                                        {t.open_positions > 0 ? `${t.open_positions} ${t.open_positions === 1 ? 'posição aberta' : 'posições abertas'}` : 'Sem posições abertas'}
                                    </span>
                                </div>

                                <div className="grid grid-cols-3 gap-2 rounded-lg border border-border/50 bg-card/40 p-2.5 text-center text-xs">
                                    <div>
                                        <span className="block text-[10px] text-muted-foreground">Hoje</span>
                                        <span className={cn('font-mono font-medium', t.profit_today > 0 && 'text-success', t.profit_today < 0 && 'text-destructive')}>
                                            {t.profit_today > 0 ? '+' : ''}{formatMoney(t.profit_today, t.currency)}
                                        </span>
                                    </div>
                                    <div>
                                        <span className="block text-[10px] text-muted-foreground">7 dias</span>
                                        <span className={cn('font-mono font-medium', t.profit_week > 0 && 'text-success', t.profit_week < 0 && 'text-destructive')}>
                                            {t.profit_week > 0 ? '+' : ''}{formatMoney(t.profit_week, t.currency)}
                                        </span>
                                    </div>
                                    <div>
                                        <span className="block text-[10px] text-muted-foreground">30 dias</span>
                                        <span className={cn('font-mono font-medium', t.profit_month > 0 && 'text-success', t.profit_month < 0 && 'text-destructive')}>
                                            {t.profit_month > 0 ? '+' : ''}{formatMoney(t.profit_month, t.currency)}
                                        </span>
                                    </div>
                                </div>

                                <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-xs">
                                    {canToggle ? (
                                        <CopyToggle
                                            variant="button"
                                            size="sm"
                                            licenseId={t.license_id}
                                            isPaused={t.is_paused}
                                            disabled={!t.valid}
                                            traderName={t.portfolio_name}
                                            onChanged={refresh}
                                        />
                                    ) : (
                                        <span className="text-muted-foreground">Precisa de ativação</span>
                                    )}
                                    <Link
                                        to={`/client/licenses/${t.license_id}`}
                                        className="inline-flex items-center gap-1 font-semibold text-primary hover:underline"
                                    >
                                        {lic && needsSetup(lic) ? 'Ativar agora' : 'Abrir'} <ArrowRight className="size-3.5" />
                                    </Link>
                                </div>
                            </div>
                        );
                    })}
                </div>
            </div>

            {/* Middle Section: Cumulative Chart & Running Strategies */}
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
                <div className="panel space-y-4 p-5 sm:p-6 lg:col-span-2">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                        <div>
                            <h2 className="text-lg font-semibold tracking-tight">Lucro Acumulado na Conta</h2>
                            <p className="text-xs text-muted-foreground">Evolução do saldo fechado pelas suas cópias</p>
                        </div>
                        <div className="flex items-center gap-1.5 text-xs">
                            <span className="text-muted-foreground">Janela:</span>
                            {[7, 30, 90].map(d => (
                                <button
                                    key={d}
                                    type="button"
                                    onClick={() => setDays(d)}
                                    className={cn(
                                        'rounded-md px-2.5 py-1 font-medium transition-colors',
                                        days === d
                                            ? 'bg-primary text-primary-foreground'
                                            : 'bg-muted/50 text-muted-foreground hover:bg-muted',
                                    )}
                                >
                                    {d}d
                                </button>
                            ))}
                        </div>
                    </div>

                    {chartSeries.length > 0 ? (
                        <div className="pt-2">
                            <LineChart
                                series={chartSeries}
                                ariaLabel="Gráfico de Lucro Acumulado"
                                formatValue={v => formatMoney(v, currency)}
                                formatTime={t => formatDate(t)}
                                height={240}
                                zeroLine
                                area
                            />
                        </div>
                    ) : (
                        <div className="flex h-56 flex-col items-center justify-center p-4 text-center">
                            <BarChart3 className="mb-2 size-8 text-muted-foreground/50" />
                            <p className="text-sm font-medium text-muted-foreground">Sem operações fechadas neste período</p>
                            <p className="text-xs text-muted-foreground/70">O gráfico se formará conforme suas cópias forem finalizadas.</p>
                        </div>
                    )}
                </div>

                <div className="panel space-y-4 p-5 sm:p-6">
                    <div className="flex items-center justify-between">
                        <div>
                            <h2 className="text-lg font-semibold tracking-tight">Estratégias Hoje</h2>
                            <p className="text-xs text-muted-foreground">Subestratégias dos portfólios que você copia</p>
                        </div>
                        <Badge variant="primary" className="text-xs">{running_today.length}</Badge>
                    </div>

                    {running_today.length === 0 ? (
                        <div className="flex h-48 flex-col items-center justify-center p-4 text-center">
                            <Layers className="mb-2 size-8 text-muted-foreground/50" />
                            <p className="text-xs text-muted-foreground">Nenhuma estratégia configurada ainda.</p>
                        </div>
                    ) : (
                        <div className="max-h-[300px] space-y-3 overflow-y-auto pr-1 scrollbar-none">
                            {running_today.map((s, idx) => {
                                const isOperating = s.open_positions > 0 || s.trades_today > 0;
                                return (
                                    <Link
                                        key={`${s.license_id}-${s.magic_number ?? idx}`}
                                        to={`/client/licenses/${s.license_id}`}
                                        className="block rounded-lg border border-border bg-card/60 p-3 text-sm transition-colors hover:border-primary/30"
                                    >
                                        <div className="flex items-start justify-between gap-2">
                                            <div className="min-w-0">
                                                <p className="truncate font-semibold">{s.strategy_name}</p>
                                                <p className="truncate text-[11px] text-muted-foreground">
                                                    {s.portfolio_name} {s.manager_name ? `· ${s.manager_name}` : ''}
                                                </p>
                                            </div>
                                            <Badge
                                                variant={s.is_paused ? 'warning' : isOperating ? 'success' : 'muted'}
                                                className="text-[10px]"
                                            >
                                                {s.status}
                                            </Badge>
                                        </div>

                                        <div className="mt-2.5 flex items-center justify-between border-t border-border/50 pt-2 text-xs text-muted-foreground">
                                            <span>Hoje: <strong>{s.trades_today} op.</strong></span>
                                            <span className={cn('font-mono font-medium', s.profit_today > 0 && 'text-success', s.profit_today < 0 && 'text-destructive')}>
                                                {s.profit_today !== 0 ? `${s.profit_today > 0 ? '+' : ''}${formatMoney(s.profit_today, s.currency)}` : '0,00'}
                                            </span>
                                        </div>
                                    </Link>
                                );
                            })}
                        </div>
                    )}
                </div>
            </div>

            {/* Hosting upsell: shown only when no copy needs attention */}
            {mine?.hosting_price && attentionCount === 0 && (
                <HostingOfferList price={mine.hosting_price} licenses={hostingCandidates(mine)} dismissible />
            )}
        </div>
    );
}
