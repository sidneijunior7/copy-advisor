import { FlaskConical } from 'lucide-react';
import type { BacktestView } from '../api';
import Card from './Card';
import ConeChart from './charts/ConeChart';
import { Tile } from './PerformanceView';
import SlideRow from './SlideRow';
import { Badge } from './ui/Badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui/Table';
import { signedPct } from '../lib/money';
import { capitalHint, CONE_MISSING, VERDICT, years } from '../lib/performance';
import { formatDate, parseUtc } from '../lib/utils';

const pct = (value: number | null) => (value == null ? '—' : `${value.toLocaleString('pt-BR', { maximumFractionDigits: 2 })}%`);

type Cone = NonNullable<Extract<BacktestView, { available: true }>['cone']>;

// The cone in numbers, about 15 points of it
export function ConeTable({ cone }: { cone: Cone }) {
    const rows = cone.bands.filter((_, i) => i % Math.max(1, Math.ceil(cone.bands.length / 15)) === 0 || i === cone.bands.length - 1);
    return (
        <Table stack className="mt-3">
            <TableHeader>
                <TableRow>
                    <TableHead>Operações</TableHead>
                    <TableHead className="text-right">Ao vivo</TableHead>
                    <TableHead className="text-right">Mediana</TableHead>
                    <TableHead className="text-right">50% dos cenários</TableHead>
                    <TableHead className="text-right">90% dos cenários</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {rows.map(r => (
                    <TableRow key={r.k}>
                        <TableCell label="Operações" className="tabular-nums">{r.k}</TableCell>
                        <TableCell label="Ao vivo" className="text-right tabular-nums">{signedPct(r.live)}</TableCell>
                        <TableCell label="Mediana" className="text-right tabular-nums">{signedPct(r.p50)}</TableCell>
                        <TableCell label="50% dos cenários" className="text-right tabular-nums">{signedPct(r.p25)} a {signedPct(r.p75)}</TableCell>
                        <TableCell label="90% dos cenários" className="text-right tabular-nums">{signedPct(r.p5)} a {signedPct(r.p95)}</TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}

// The backtest the manager declared on the Trademetric Dash, labelled as such, and the live result drawn in its
// Monte Carlo cone, both in percent of the account
export default function BacktestSection({ view }: { view: BacktestView }) {
    if (!view.available) return null;
    const b = view.backtest;
    const period = b.from && b.to ? `${formatDate(parseUtc(b.from))} a ${formatDate(parseUtc(b.to))}` : undefined;
    const inc = view.incubation;
    const incPeriod = inc?.from && inc.to ? `${formatDate(parseUtc(inc.from))} a ${formatDate(parseUtc(inc.to))}` : undefined;
    const cone = view.cone;

    return (
        <div className="space-y-6">
            <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                <Badge variant="warning">Backtest declarado</Badge>
                Simulação enviada pelo trader ao Trademetric Dash, não é resultado real.
                {b.strategies.length > 0 && <span>Estratégias: {b.strategies.join(', ')}.</span>}
            </p>
            <SlideRow className="md:grid-cols-3 xl:grid-cols-6">
                <Tile label="Retorno" value={pct(b.return_pct)}
                    hint={capitalHint(b)} />
                <Tile label="Maior queda" value={b.max_drawdown_pct == null ? '—' : pct(-b.max_drawdown_pct)} hint="do saldo" />
                <Tile label="Acerto" value={pct(b.win_rate)} />
                <Tile label="Fator de lucro" value={b.profit_factor == null ? '—' : b.profit_factor.toLocaleString('pt-BR')} hint="ganhos ÷ perdas" />
                <Tile label="Operações" value={b.trades.toLocaleString('pt-BR')} hint={b.truncated ? 'as primeiras 20 mil' : undefined} />
                <Tile label="Período" value={years(b.from, b.to)} hint={period} />
            </SlideRow>
            {inc && (
                <div className="space-y-3">
                    <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                        <Badge variant={inc.verified === inc.trades ? 'success' : 'primary'}>Homologação no Dash</Badge>
                        {inc.verified === inc.trades
                            ? 'Acompanhamento ao vivo da conta do trader no Trademetric Dash, verificado pela OnTick.'
                            : inc.verified > 0
                                ? `Acompanhamento ao vivo da conta do trader no Trademetric Dash: ${inc.verified} de ${inc.trades} operações verificadas pela OnTick, as outras informadas pelo EA do trader.`
                                : 'Acompanhamento ao vivo da conta do trader no Trademetric Dash, informado pelo EA do trader.'}
                        {' '}{inc.official === inc.trades
                            ? 'Fazem parte do histórico: vieram antes da primeira cópia.'
                            : `As ${inc.official} de antes da primeira cópia fazem parte do histórico; depois dela, vale o que os clientes receberam.`}
                        {inc.before_composed > 0 && inc.composed_at && (
                            ` O portfólio foi montado no Dash em ${formatDate(parseUtc(inc.composed_at))}: ${inc.before_composed === inc.trades ? 'todas' : `${inc.before_composed} delas`} são de antes, o acompanhamento ao vivo das estratégias que o compõem.`
                        )}
                    </p>
                    <SlideRow className="md:grid-cols-3 xl:grid-cols-6">
                        <Tile label="Retorno" value={pct(inc.return_pct)}
                            hint={capitalHint(inc)} />
                        <Tile label="Maior queda" value={inc.max_drawdown_pct == null ? '—' : pct(-inc.max_drawdown_pct)} hint="do saldo" />
                        <Tile label="Acerto" value={pct(inc.win_rate)} />
                        <Tile label="Fator de lucro" value={inc.profit_factor == null ? '—' : inc.profit_factor.toLocaleString('pt-BR')} hint="ganhos ÷ perdas" />
                        <Tile label="Operações" value={inc.trades.toLocaleString('pt-BR')} />
                        <Tile label="Período" value={incPeriod ?? '—'} />
                    </SlideRow>
                </div>
            )}
            <Card title="Ao vivo dentro do backtest" icon={<FlaskConical />}
                description="Mil caminhos sorteados das operações do backtest, com tantas operações quanto o histórico tem no período (homologação e cópia), em % da conta. A faixa mostra onde caíram 50% e 90% deles.">
                <div className="mt-4 space-y-4">
                    {cone ? (
                        <>
                            <p className="text-sm font-medium">{VERDICT[cone.verdict]}</p>
                            <ConeChart bands={cone.bands}
                                ariaLabel={`Resultado ao vivo de ${signedPct(cone.bands[cone.bands.length - 1].live)} em ${cone.trades} operações, contra o cone do backtest`} />
                            <details className="text-sm">
                                <summary className="cursor-pointer font-medium">Ver os números</summary>
                                <ConeTable cone={cone} />
                            </details>
                        </>
                    ) : (
                        <p className="text-sm text-muted-foreground">{CONE_MISSING[view.cone_missing ?? 'few-trades']}</p>
                    )}
                </div>
            </Card>
        </div>
    );
}
