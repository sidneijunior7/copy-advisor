import { useState } from 'react';
import type { PortfolioPerformance, PublicListing } from '../../../api';
import { Skeleton } from '../../../pages/market/checkout/parts';
import { formatMoney } from '../../../lib/money';
import { CAPITAL_SOURCE, monthLabel, NO_CAPITAL } from '../../../lib/performance';
import { cn, formatDate, parseUtc } from '../../../lib/utils';
import ColumnChart from '../../charts/ColumnChart';
import LineChart from '../../charts/LineChart';
import { BeforeMirrorNote, HomologationNote } from '../../PerformanceView';
import { Disclosure, Figure, Segmented } from './parts';

const PERIOD_CHIPS = [
    { value: 30, label: '30 dias' },
    { value: 90, label: '90 dias' },
    { value: 180, label: '6 meses' },
    { value: 365, label: '1 ano' },
];
const CHARTS = [{ value: 'curve' as const, label: 'Acumulado' }, { value: 'months' as const, label: 'Por mês' }];

const pct = (v: number | null, digits = 1) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v.toLocaleString('pt-BR', { maximumFractionDigits: digits })}%`);

interface PerformancePanelProps {
    listing: PublicListing;
    stats: PortfolioPerformance | null;
    days: number;
    onDays: (days: number) => void;
    loading: boolean;
}

// The whole track record in one place: four figures and one chart in sight, every other number one tap away
export default function PerformancePanel({ listing, stats, days, onDays, loading }: PerformancePanelProps) {
    const [chart, setChart] = useState<'curve' | 'months'>('curve');
    // Until the period's numbers arrive, the listing's own, which are of the same 12 months it opens on
    const shown = stats ?? listing.stats;
    const money = (v: number) => formatMoney(v, stats?.currency ?? listing.stats.currency);
    const empty = stats != null && stats.trades === 0;
    const curve = stats?.curve.map(p => ({ t: parseUtc(p.t).getTime(), v: p.v })) ?? [];
    const homologation = stats?.homologation;
    const basis = stats?.start_balance != null ? `sobre ${money(stats.start_balance)}` : (stats?.capital_source && NO_CAPITAL[stats.capital_source]) || undefined;

    return (
        <section aria-label="Desempenho real" className="catalog-card rounded-2xl p-4 sm:p-6">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <h2 className="text-base font-semibold">Desempenho real</h2>
                <Segmented label="Período" options={PERIOD_CHIPS} value={days} onChange={onDays} className="flex sm:inline-flex" />
            </div>

            <div className={cn('transition-opacity', loading && 'opacity-60')}>
                <dl className="-mx-4 mt-5 flex snap-x snap-mandatory scroll-px-4 gap-6 overflow-x-auto px-4 scrollbar-none sm:mx-0 sm:grid sm:grid-cols-4 sm:gap-x-4 sm:overflow-visible sm:px-0 [&>*]:w-[40%] [&>*]:shrink-0 [&>*]:snap-start sm:[&>*]:w-auto">
                    <Figure label="Retorno" value={pct(shown.return_pct)} hint={basis}
                        className={cn((shown.return_pct ?? 0) > 0 && 'text-success', (shown.return_pct ?? 0) < 0 && 'text-[hsl(var(--catalog-loss))]')} />
                    <Figure label="Maior queda" value={shown.max_drawdown_pct == null ? '—' : pct(-shown.max_drawdown_pct)} hint="do topo"
                        className={cn((shown.max_drawdown_pct ?? 0) > 0 && 'text-[hsl(var(--catalog-loss))]')} />
                    <Figure label="Acerto" value={shown.win_rate == null ? '—' : `${shown.win_rate.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`}
                        hint={stats ? `${stats.wins} de ${stats.trades} operações` : undefined} />
                    <Figure label="Operações" value={shown.trades.toLocaleString('pt-BR')} hint="fechadas" />
                </dl>

                {!stats ? <Skeleton className="mt-5 h-64" /> : empty ? (
                    <div className="mt-5 flex h-64 flex-col items-center justify-center gap-1 text-center">
                        <p className="text-sm font-medium">Sem operações fechadas no período</p>
                        <p className="text-sm text-muted-foreground">Escolha um período maior.</p>
                    </div>
                ) : (
                    <div className="mt-5">
                        <div className="mb-2 flex items-center justify-between gap-3">
                            <p className="text-xs text-muted-foreground">{chart === 'curve' ? 'Resultado acumulado' : 'Resultado de cada mês'}</p>
                            <Segmented label="Gráfico" options={CHARTS} value={chart} onChange={setChart} />
                        </div>
                        {chart === 'curve' ? (
                            <LineChart
                                series={[{ key: 'net', label: 'Resultado acumulado', color: 'hsl(var(--primary))', points: curve }]}
                                ariaLabel={`Resultado acumulado: ${money(stats.net)} em ${stats.trades} operações`}
                                formatValue={money}
                                formatTime={t => formatDate(t)}
                                zeroLine
                                area
                            />
                        ) : (
                            <ColumnChart
                                data={stats.months.map(m => ({ label: monthLabel(m.month), value: m.net }))}
                                ariaLabel="Resultado por mês"
                                formatValue={money}
                                positiveColor="hsl(var(--primary))"
                                height={240}
                            />
                        )}
                    </div>
                )}

                <p className="mt-3 text-xs text-muted-foreground">
                    Operações fechadas na conta do trader, no tamanho dele.
                    {homologation && homologation.trades > 0 && stats && (
                        ` ${homologation.trades} das ${stats.trades} são da homologação no Dash, antes de qualquer cliente copiar, sem custo de cópia${homologation.verified === homologation.trades ? ' (verificadas pela OnTick)' : ''}.`
                    )}
                </p>

                {stats && !empty && (
                    <Disclosure summary="Todos os números" className="mt-3 border-t border-[hsl(var(--catalog-line))] pt-3">
                        <AllNumbers stats={stats} money={money} />
                    </Disclosure>
                )}
                {stats && empty && <div className="mt-3"><BeforeMirrorNote before={stats.before_mirror} money={money} /></div>}
            </div>
        </section>
    );
}

function AllNumbers({ stats, money }: { stats: PortfolioPerformance; money: (v: number) => string }) {
    const optional = (v: number | null) => (v == null ? '—' : money(v));
    const source = stats.capital_source && CAPITAL_SOURCE[stats.capital_source];
    const rows: [string, string][] = [
        ['Resultado', money(stats.net)],
        ['Lucro por lote', optional(stats.per_lot)],
        ['Fator de lucro (ganhos ÷ perdas)', stats.profit_factor == null ? '—' : stats.profit_factor.toLocaleString('pt-BR')],
        ['Maior queda em dinheiro', money(-stats.max_drawdown)],
        ['Ganhos somados', money(stats.gross_profit)],
        ['Perdas somadas', money(-stats.gross_loss)],
        ['Ganho médio', optional(stats.avg_win)],
        ['Perda média', optional(stats.avg_loss)],
        ['Melhor operação', optional(stats.best)],
        ['Pior operação', optional(stats.worst)],
        ['Lotes negociados', stats.lots.toLocaleString('pt-BR')],
        ['Capital usado no retorno', stats.start_balance != null ? `${money(stats.start_balance)}${source ? ` (${source})` : ''}` : '—'],
    ];
    return (
        <>
            <dl className="grid grid-cols-1 gap-x-8 text-sm sm:grid-cols-2">
                {rows.map(([label, value]) => (
                    <div key={label} className="flex justify-between gap-3 border-b border-[hsl(var(--catalog-line))] py-2">
                        <dt className="text-muted-foreground">{label}</dt>
                        <dd className="text-right tabular-nums">{value}</dd>
                    </div>
                ))}
            </dl>
            <div>
                <h3 className="text-sm font-semibold">Mês a mês</h3>
                <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm sm:grid-cols-3">
                    {stats.months.map(m => (
                        <div key={m.month} className="flex justify-between gap-2">
                            <dt className="text-muted-foreground">{monthLabel(m.month)}</dt>
                            <dd className="tabular-nums">{money(m.net)}</dd>
                        </div>
                    ))}
                </dl>
            </div>
            {stats.strategies.length > 0 && (
                <div>
                    <h3 className="text-sm font-semibold">Por estratégia</h3>
                    <dl className="mt-2 grid grid-cols-1 gap-x-8 gap-y-1 text-sm sm:grid-cols-2">
                        {stats.strategies.map(s => (
                            <div key={s.id ?? 'homologation'} className="flex justify-between gap-3">
                                <dt className="text-muted-foreground">{s.id == null ? 'Homologação, outras estratégias' : s.name ?? `Estratégia ${s.id}`} ({s.trades})</dt>
                                <dd className="tabular-nums">{money(s.net)}</dd>
                            </div>
                        ))}
                    </dl>
                </div>
            )}
            <HomologationNote homologation={stats.homologation} money={money} />
            <BeforeMirrorNote before={stats.before_mirror} money={money} />
        </>
    );
}
