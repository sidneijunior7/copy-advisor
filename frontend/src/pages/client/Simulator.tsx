import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Award, BarChart3, CheckCircle2, ChevronDown, Circle, FlaskConical, Flame, Lock, Store, X } from 'lucide-react';
import api, { type SimulatorReplay, type SimulatorState, type SimulatorSummary, type SimulatorTrade } from '../../api';
import Card from '../../components/Card';
import EmptyState from '../../components/EmptyState';
import PageHeader from '../../components/PageHeader';
import LineChart from '../../components/charts/LineChart';
import Replay from '../../components/simulator/Replay';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { formatMoney } from '../../lib/money';
import { BADGE_INFO, DISCLAIMER, copyForReal, panelHref } from '../../lib/simulator';
import { track } from '../../lib/track';
import { cn, formatDate, formatDateTime, parseUtc } from '../../lib/utils';

const POLL_MS = 30_000;
type SideTab = 'missions' | 'badges' | 'risk';
const signed = (v: number, c: string) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${formatMoney(Math.abs(v), c)}`;
const tone = (v: number | null) => (v == null || v === 0 ? '' : v > 0 ? 'text-success' : 'text-destructive');
const duration = (s: number) => (s < 90 ? `${s} s` : s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${(s / 3600).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} h` : `${Math.round(s / 86400)} dias`);

// /client/simulador: the client's latest Ambiente de Testes (the running one first); /client/simulador/:id: one of them
export function SimulatorIndex() {
    const [list, setList] = useState<SimulatorSummary[] | null>(null);
    useEffect(() => { api.get<SimulatorSummary[]>('/api/simulator').then(r => setList(r.data)).catch(() => setList([])); }, []);
    if (!list) return <div className="p-6 text-sm text-muted-foreground">Carregando…</div>;
    if (list.length > 0) return <Navigate to={panelHref(list[0].id)} replace />;
    return (
        <div className="space-y-6">
            <PageHeader title="Ambiente de Testes" description="A Conta Simulação: dinheiro fictício, operações reais." icon={<FlaskConical />} />
            <Card>
                <EmptyState icon={<FlaskConical />} title="Você ainda não começou um Ambiente de Testes"
                    description="Escolha um portfólio e acompanhe as operações reais dele por 30 dias, sem assinar e sem arriscar dinheiro."
                    action={<Link to="/marketplace"><Button><Store /> Escolher um portfólio</Button></Link>} />
            </Card>
        </div>
    );
}

// One panel per simulation: the address' id is its key, so moving to another starts from nothing
export default function Simulator() {
    const { id } = useParams();
    return <SimulatorPanel key={id} id={id} />;
}

function SimulatorPanel({ id }: { id?: string }) {
    const navigate = useNavigate();
    const [sim, setSim] = useState<SimulatorState | null>(null);
    const [all, setAll] = useState<SimulatorSummary[]>([]);
    const [missing, setMissing] = useState(false);
    const [replay, setReplay] = useState<SimulatorReplay | null>(null);
    const [showReplay, setShowReplay] = useState(false);
    const [open, setOpen] = useState<number | null>(null);
    const [tab, setTab] = useState<SideTab>('missions');
    const seen = useRef(new Set<number>());

    const load = useCallback(() => {
        api.get<SimulatorState>(`/api/simulator/${id}`).then(r => { setSim(r.data); setMissing(false); }).catch(() => setMissing(true));
    }, [id]);

    useEffect(() => {
        load();
        api.get<SimulatorSummary[]>('/api/simulator').then(r => setAll(r.data)).catch(() => undefined);
    }, [load]);

    // The panel follows the market: a light read every 30 s, only while the tab is on screen
    useEffect(() => {
        const tick = () => { if (document.visibilityState === 'visible') load(); };
        const timer = window.setInterval(tick, POLL_MS);
        document.addEventListener('visibilitychange', tick);
        return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', tick); };
    }, [load]);

    const openReplay = () => {
        if (!sim) return;
        setShowReplay(true);
        if (!replay) api.get<SimulatorReplay>(`/api/marketplace/${sim.listing.slug}/replay`).then(r => setReplay(r.data)).catch(() => undefined);
    };

    const replayDone = async () => {
        if (!sim) return;
        await api.post(`/api/simulator/${sim.id}/replay-done`).catch(() => undefined);
        setShowReplay(false);
        load();
    };

    const toggle = (t: SimulatorTrade) => {
        const next = open === t.id ? null : t.id;
        setOpen(next);
        if (next != null && !seen.current.has(t.id) && sim?.status === 'active') {
            seen.current.add(t.id);
            api.post(`/api/simulator/${sim.id}/trade-seen`, { trade_id: t.id }).then(load).catch(() => undefined);
        }
    };

    if (missing) {
        return <Card><EmptyState icon={<FlaskConical />} title="Ambiente de Testes não encontrado"
            action={<Link to="/client/simulador"><Button variant="outline">Ver os meus</Button></Link>} /></Card>;
    }
    if (!sim) return <div className="p-6 text-sm text-muted-foreground">Carregando…</div>;

    const c = sim.currency;
    const finished = sim.status === 'finished';
    const others = all.filter(s => s.id !== sim.id);
    const checkout = () => { track('simulator_copy', { slug: sim.listing.slug }); navigate(copyForReal(sim.listing.slug, sim.checkout.capital, sim.checkout.quantity)); };

    const missionsCard = (
        <Card title="Missões" description={`${sim.missions_done} de ${sim.missions_total} cumpridas`} icon={<Award />}>
            <div className="h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={sim.missions_done} aria-valuemax={sim.missions_total}>
                <div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${sim.missions_total ? (sim.missions_done / sim.missions_total) * 100 : 0}%` }} />
            </div>
            <ul className="mt-4 space-y-1 lg:space-y-3">
                {sim.missions.filter(m => !m.na).map(m => (
                    <li key={m.code} className="flex min-h-11 items-center gap-2.5 text-sm lg:min-h-0 lg:items-start">
                        {m.done ? <CheckCircle2 className="size-4 shrink-0 text-success lg:mt-0.5" /> : <Circle className="size-4 shrink-0 text-muted-foreground lg:mt-0.5" />}
                        <span className={cn(m.done && 'text-muted-foreground line-through')}>{m.title}</span>
                        {m.code === 'replay' && !m.done && <button type="button" onClick={openReplay} className={missionAction}>Ver</button>}
                        {m.code === 'lesson' && !m.done && m.lesson_id && <Link to={`/client/education/${m.lesson_id}`} className={missionAction}>Fazer</Link>}
                    </li>
                ))}
            </ul>
            <p className="mt-4 text-xs text-muted-foreground">As conquistas premiam o seu comportamento, nunca o lucro.</p>
        </Card>
    );

    const badgesCard = (
        <Card title="Conquistas">
            <ul className="space-y-3">
                {Object.entries(BADGE_INFO).map(([code, info]) => {
                    const got = sim.badges.find(b => b.code === code);
                    return (
                        <li key={code} className={cn('flex items-start gap-2.5 text-sm', !got && 'opacity-60')}>
                            {got ? <Award className="mt-0.5 size-4 shrink-0 text-warning" /> : <Lock className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
                            <span><strong className="font-semibold">{info.name}</strong><span className="block text-xs text-muted-foreground">{got ? got.text : info.hint}</span></span>
                        </li>
                    );
                })}
            </ul>
        </Card>
    );

    const riskCard = sim.thermometer.guess_pct != null && (
        <Card title="Termômetro de risco">
            <p className="text-sm">Seu palpite: <strong>{sim.thermometer.guess_pct}%</strong></p>
            <p className="text-sm">No histórico: <strong>{sim.thermometer.real_pct?.toLocaleString('pt-BR')}%</strong></p>
            <p className="mt-2 text-xs text-muted-foreground">A maior queda que o portfólio já teve, no capital da sua simulação.</p>
        </Card>
    );

    const tabs: [SideTab, string][] = [['missions', 'Missões'], ['badges', 'Conquistas']];
    if (riskCard) tabs.push(['risk', 'Risco']);

    return (
        <div className="space-y-6 animate-fade-in">
            {finished && <Report sim={sim} onCopy={checkout} />}

            <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:grid-rows-[auto_1fr] lg:items-start">
                {/* Same shape as /client/results: the account, its curve and the numbers in one card */}
                <section className="relative flex min-w-0 flex-col overflow-hidden rounded-2xl border border-border/80 bg-card p-5 sm:p-6 lg:col-span-7">
                    <div className="pointer-events-none absolute -left-24 -top-24 size-72 rounded-full bg-primary/5 blur-3xl" />

                    <div className="relative z-10 flex items-center justify-between gap-2">
                        <Link to="/client" className="inline-flex items-center gap-1.5 rounded-full border border-border/80 bg-background/60 px-3 py-1.5 text-xs font-medium text-muted-foreground backdrop-blur transition-colors hover:border-foreground/25 hover:text-foreground">
                            <ArrowLeft className="size-3.5" /> Início
                        </Link>
                        {!finished && <Button size="sm" className="h-8 shrink-0 rounded-full px-3 text-xs" onClick={checkout}>Copiar de verdade</Button>}
                    </div>

                    <div className="relative z-10 mt-5 space-y-1">
                        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-muted-foreground">
                            <span className="font-medium uppercase tracking-[0.14em]">Ambiente de Testes · Conta Simulação · {sim.quantity}×</span>
                            <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
                                <span className={cn('size-1.5 rounded-full', finished ? 'bg-muted-foreground' : 'animate-pulse bg-success')} />
                                {finished ? `terminou em ${formatDate(sim.ends_at)}` : `dia ${sim.day} de ${sim.days}`}
                            </span>
                        </div>
                        <h1 className="font-spartan text-3xl font-bold tracking-tight tabular-nums sm:text-4xl lg:text-[2.6rem]">{formatMoney(sim.balance, c)}</h1>
                        <p className={cn('text-sm font-medium tabular-nums', tone(sim.net))}>
                            {signed(sim.net, c)}{sim.return_pct != null ? ` (${sim.return_pct > 0 ? '+' : ''}${sim.return_pct.toLocaleString('pt-BR')}%)` : ''} desde o início
                        </p>
                        <p className="text-xs text-muted-foreground">{sim.listing.title} · começou com {formatMoney(sim.capital, c)}</p>
                        <Badge variant={sim.level === 'ready' ? 'success' : sim.level === 'apprentice' ? 'primary' : 'muted'} className="!mt-2"><Award className="size-3.5" /> {sim.level_name}</Badge>
                    </div>

                    <div className="relative my-3 flex min-h-[240px] flex-col justify-center">
                        {sim.curve.length > 1 ? (
                            <div className="relative">
                                <LineChart
                                    series={[{ key: 'balance', label: 'Saldo', color: 'var(--viz-series-1)', points: sim.curve.map(p => ({ t: parseUtc(p.t).getTime(), v: p.v })) }]}
                                    ariaLabel={`Saldo da Conta Simulação: ${formatMoney(sim.balance, c)}`}
                                    formatValue={v => formatMoney(v, c)} formatTime={t => formatDate(t)} height={265} area />
                                <div className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-card/90 to-transparent" />
                            </div>
                        ) : (
                            <div className="flex h-56 flex-col items-center justify-center p-4 text-center">
                                <BarChart3 className="mb-2 size-8 text-muted-foreground/40" strokeWidth={1.5} />
                                <p className="text-sm font-medium text-muted-foreground">
                                    {sim.trades > 0 ? 'Ainda há poucas operações para formar o gráfico' : finished ? 'Nenhuma operação fechou no período' : sim.open.length > 0 ? 'Nenhuma operação fechada ainda' : 'O robô ainda não operou'}
                                </p>
                                {!finished && (
                                    <p className="text-xs text-muted-foreground/75">
                                        {sim.trades === 0 && sim.open.length === 0 ? 'A primeira operação aparece aqui e avisamos no seu WhatsApp, se você permitiu.' : 'O gráfico se forma conforme as operações fecham, antes de custos.'}
                                    </p>
                                )}
                            </div>
                        )}
                    </div>

                    <dl className="relative z-10 -mx-5 -mt-3 flex snap-x snap-mandatory scroll-px-5 gap-2.5 overflow-x-auto px-5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden [&>*]:w-40 [&>*]:shrink-0 [&>*]:snap-start sm:mx-0 sm:grid sm:grid-cols-4 sm:overflow-visible sm:px-0 sm:[&>*]:w-auto md:grid-cols-2 2xl:grid-cols-4">
                        <Metric label="Operações" value={String(sim.trades)} sub={sim.trades === 1 ? 'fechada' : 'fechadas'} />
                        <Metric label="Acertos" value={sim.win_rate != null ? `${sim.win_rate.toLocaleString('pt-BR')}%` : '—'} sub={sim.open.length ? `${sim.open.length} ${sim.open.length === 1 ? 'aberta agora' : 'abertas agora'}` : 'nenhuma aberta'} />
                        <Metric label="Maior queda" value={sim.max_drawdown > 0 ? formatMoney(sim.max_drawdown, c) : '—'} sub={sim.max_drawdown > 0 && sim.max_drawdown_pct != null ? `${sim.max_drawdown_pct.toLocaleString('pt-BR')}% do capital` : 'até agora'} />
                        <Metric label="Sequência" icon={<Flame className="size-4 shrink-0 text-warning" />} value={`${sim.streak} ${sim.streak === 1 ? 'dia' : 'dias'}`} sub={finished ? `melhor: ${sim.best_streak}` : `faltam ${sim.days_left} ${sim.days_left === 1 ? 'dia' : 'dias'}`} />
                    </dl>
                </section>

                <div className="hidden space-y-5 lg:col-span-5 lg:row-span-2 lg:block">
                    {missionsCard}
                    {badgesCard}
                    {riskCard}
                </div>

                <div className="space-y-3 lg:hidden">
                    <div role="tablist" className={cn('grid gap-1 rounded-xl border border-border/80 bg-card p-1', tabs.length === 3 ? 'grid-cols-3' : 'grid-cols-2')}>
                        {tabs.map(([key, label]) => (
                            <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
                                className={cn('rounded-lg py-2 text-xs font-medium transition-colors', tab === key ? 'bg-foreground text-background' : 'text-muted-foreground hover:text-foreground')}>
                                {label}
                            </button>
                        ))}
                    </div>
                    {tab === 'missions' && missionsCard}
                    {tab === 'badges' && badgesCard}
                    {tab === 'risk' && riskCard}
                </div>

            <div className="min-w-0 space-y-5 lg:col-span-7">
                <Card title={finished ? 'Abertas quando terminou' : 'Abertas agora'} description={sim.open.length ? 'Sem resultado até fechar: o resultado só conta quando a operação termina.' : 'Nenhuma operação aberta.'}>
                    {sim.open.length > 0 && (
                        <ul className="divide-y divide-border">
                            {sim.open.map(t => <TradeRow key={t.id} t={t} c={c} open={open === t.id} onToggle={() => toggle(t)} />)}
                        </ul>
                    )}
                </Card>

                <Card title="Operações concluídas" description={sim.closed.length ? 'Toque numa operação para abrir os detalhes.' : 'Ainda não fechou nenhuma.'}>
                    {sim.closed.length > 0 && (
                        <ul className="divide-y divide-border">
                            {sim.closed.map(t => <TradeRow key={t.id} t={t} c={c} open={open === t.id} onToggle={() => toggle(t)} />)}
                        </ul>
                    )}
                </Card>
            </div>
            </div>

            {others.length > 0 && (
                <Card title="Seus outros Ambientes de Testes">
                    <ul className="space-y-2 text-sm">
                        {others.map(s => (
                            <li key={s.id}><Link to={panelHref(s.id)} className="font-medium text-primary hover:underline">{s.listing.title}</Link>
                                <span className="text-muted-foreground"> · {s.status === 'active' ? 'em andamento' : `terminou em ${formatDate(s.ends_at)}`}</span></li>
                        ))}
                    </ul>
                </Card>
            )}

            <p className="text-xs leading-snug text-muted-foreground">{DISCLAIMER}</p>
            <p className="text-xs text-muted-foreground"><Link to={`/marketplace/${sim.listing.slug}`} className="underline underline-offset-4">Ver a página do portfólio</Link></p>

            {showReplay && (
                <div role="dialog" aria-modal="true" aria-label="Replay do último mês" className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-0 sm:items-center sm:p-6">
                    <div className="max-h-[90dvh] w-full max-w-2xl overflow-y-auto rounded-t-2xl border border-border bg-background p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:rounded-2xl sm:p-5">
                        <div className="mb-4 flex items-center justify-between">
                            <h2 className="font-semibold">Replay do último mês</h2>
                            <button type="button" onClick={() => setShowReplay(false)} aria-label="Fechar" className="rounded-md p-1 hover:bg-accent"><X className="size-5" /></button>
                        </div>
                        {replay
                            ? <Replay data={replay} capital={sim.capital} quantity={sim.quantity} onDone={replayDone} />
                            : <p className="text-sm text-muted-foreground">Carregando o replay…</p>}
                    </div>
                </div>
            )}
        </div>
    );
}

const missionAction = 'ml-auto flex min-h-11 min-w-11 shrink-0 items-center justify-end text-xs font-medium text-primary hover:underline lg:min-h-0 lg:min-w-0';

function Metric({ label, value, sub, icon }: { label: string; value: string; sub: string; icon?: React.ReactNode }) {
    return (
        <div className="min-w-0 rounded-xl border border-border/70 bg-background/75 p-3 backdrop-blur-md">
            <dt className="text-[11px] font-medium text-muted-foreground">{label}</dt>
            <dd className="mt-1 flex min-w-0 items-center gap-1.5 font-mono text-sm font-semibold tabular-nums sm:text-base">{icon}<span className="truncate">{value}</span></dd>
            <dd className="mt-0.5 truncate text-[11px] text-muted-foreground">{sub}</dd>
        </div>
    );
}

function TradeRow({ t, c, open, onToggle }: { t: SimulatorTrade; c: string; open: boolean; onToggle: () => void }) {
    const side = t.side === 'buy' ? 'Compra' : 'Venda';
    const lots = t.lots.toLocaleString('pt-BR');
    return (
        <li>
            <button type="button" onClick={onToggle} aria-expanded={open} className="flex min-h-14 w-full items-center gap-3 py-3 text-left">
                <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium">{side} de {t.asset}, {lots} {t.lots === 1 ? 'contrato' : 'contratos'}</span>
                    <span className="block text-xs text-muted-foreground">{t.closed_at ? `Fechou ${formatDateTime(t.closed_at)}` : `Abriu ${formatDateTime(t.opened_at)}`}</span>
                </span>
                {t.result != null
                    ? <span className={cn('text-sm font-semibold tabular-nums', tone(t.result))}>{signed(t.result, c)}</span>
                    : <Badge variant="primary">Aberta</Badge>}
                <ChevronDown className={cn('size-4 shrink-0 text-muted-foreground transition-transform', open && 'rotate-180')} />
            </button>
            {open && (
                <dl className="mb-3 grid grid-cols-2 gap-x-4 gap-y-2 rounded-lg bg-muted/40 p-3 text-xs sm:grid-cols-3">
                    <Detail label="Ativo" value={t.asset} />
                    <Detail label="Lado" value={side} />
                    <Detail label="Tamanho" value={`${lots} ${t.lots === 1 ? 'contrato' : 'contratos'}`} />
                    <Detail label="Abriu" value={formatDateTime(t.opened_at)} />
                    <Detail label="Fechou" value={t.closed_at ? formatDateTime(t.closed_at) : '—'} />
                    <Detail label={t.closed_at ? 'Durou' : 'Aberta há'} value={duration(t.seconds)} />
                    <Detail label="Resultado" value={t.result != null ? signed(t.result, c) : 'Só ao fechar'} />
                </dl>
            )}
        </li>
    );
}

function Detail({ label, value }: { label: string; value: string }) {
    return <div><dt className="text-muted-foreground">{label}</dt><dd className="font-medium">{value}</dd></div>;
}

// The end of the 30 days: what happened, what the portfolio would have cost, and the way to copy it for real
function Report({ sim, onCopy }: { sim: SimulatorState; onCopy: () => void }) {
    const c = sim.currency;
    const fee = sim.fee;
    return (
        <section className="space-y-4 rounded-2xl border border-border bg-card p-5 sm:p-6" aria-label="Relatório final">
            <div>
                <h2 className="text-lg font-bold">Relatório dos 30 dias</h2>
                <p className="text-sm text-muted-foreground">O que a sua Conta Simulação viveu, da primeira à última operação.</p>
            </div>
            <ul className="space-y-2 text-sm">
                <li><strong>{sim.trades}</strong> {sim.trades === 1 ? 'operação fechada' : 'operações fechadas'}, resultado de <strong className={tone(sim.net)}>{signed(sim.net, c)}</strong>.</li>
                {sim.max_drawdown > 0 && <li>A maior queda que você atravessou foi de <strong>{formatMoney(sim.max_drawdown, c)}</strong>{sim.max_drawdown_pct != null ? ` (${sim.max_drawdown_pct.toLocaleString('pt-BR')}% do capital)` : ''}.</li>}
                {sim.thermometer.guess_pct != null && <li>Seu palpite de queda foi {sim.thermometer.guess_pct}%; o histórico mostrava {sim.thermometer.real_pct?.toLocaleString('pt-BR')}%.</li>}
                <li>Você acompanhou {sim.best_streak} {sim.best_streak === 1 ? 'pregão seguido' : 'pregões seguidos'} no melhor momento.</li>
                <li>Missões: {sim.missions_done} de {sim.missions_total}. Nível: <strong>{sim.level_name}</strong>.</li>
            </ul>
            {fee && (
                <div className="rounded-xl border border-border bg-muted/30 p-4 text-sm">
                    <p>O portfólio custaria <strong>{formatMoney(fee.amount, fee.currency)}</strong> no período, para {sim.quantity} {sim.quantity === 1 ? 'unidade' : 'unidades'}.</p>
                    {fee.same_currency && sim.net_after_fee != null
                        ? <p className="mt-1">Resultado menos a mensalidade: <strong className={tone(sim.net_after_fee)}>{signed(sim.net_after_fee, c)}</strong>, antes de corretagem e outros custos.</p>
                        : <p className="mt-1 text-muted-foreground">O plano é cobrado em outra moeda que a da conta: não dá para somar.</p>}
                </div>
            )}
            <div className="flex flex-wrap items-center gap-3">
                <Button size="lg" onClick={onCopy}>Copiar de verdade</Button>
                <p className="text-xs text-muted-foreground">Abre o checkout com o seu capital e as suas unidades. Você só paga ao confirmar.</p>
            </div>
        </section>
    );
}
