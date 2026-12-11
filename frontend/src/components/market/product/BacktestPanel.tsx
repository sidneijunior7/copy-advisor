import type { BacktestView } from '../../../api';
import { capitalHint, CONE_MISSING, VERDICT, years } from '../../../lib/performance';
import { formatDate, parseUtc } from '../../../lib/utils';
import { ConeTable } from '../../BacktestSection';
import ConeChart from '../../charts/ConeChart';
import { signedPct } from '../../../lib/money';
import { Badge } from '../../ui/Badge';
import { Disclosure, Section } from './parts';

type View = Extract<BacktestView, { available: true }>;
type Numbers = NonNullable<View['incubation']> | View['backtest'];

const pct = (v: number | null) => (v == null ? '—' : `${v.toLocaleString('pt-BR', { maximumFractionDigits: 2 })}%`);
const period = (n: Numbers) => (n.from && n.to ? `${formatDate(parseUtc(n.from))} a ${formatDate(parseUtc(n.to))}` : years(n.from, n.to));

const ROWS: [string, (n: Numbers) => string][] = [
    ['Retorno', n => pct(n.return_pct)],
    ['Maior queda', n => (n.max_drawdown_pct == null ? '—' : pct(-n.max_drawdown_pct))],
    ['Acerto', n => pct(n.win_rate)],
    ['Fator de lucro', n => (n.profit_factor == null ? '—' : n.profit_factor.toLocaleString('pt-BR'))],
    ['Operações', n => n.trades.toLocaleString('pt-BR')],
    ['Período', period],
    ['Capital de referência', capitalHint],
];

// The trader's backtest, labelled as such: what a newcomer needs is whether the real account is behaving as the test
// predicted. The numbers side by side and the method are one tap away
export default function BacktestPanel({ view }: { view: View }) {
    const { backtest: b, incubation: inc, cone } = view;
    const columns: { name: string; data: Numbers }[] = [{ name: 'Backtest', data: b }, ...(inc ? [{ name: 'Homologação', data: inc }] : [])];

    return (
        <Section id="backtest" title="Backtest e resultado ao vivo">
            <div className="catalog-card space-y-4 rounded-2xl p-4 sm:p-6">
                <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <Badge variant="warning">Backtest declarado</Badge>
                    Simulação enviada pelo trader, não é resultado real.
                </p>
                {cone ? (
                    <>
                        <p className="text-sm font-medium sm:text-base">{VERDICT[cone.verdict]}</p>
                        <ConeChart bands={cone.bands} height={220} liveColor="hsl(var(--primary))"
                            ariaLabel={`Resultado ao vivo de ${signedPct(cone.bands[cone.bands.length - 1].live)} em ${cone.trades} operações, contra o cone do backtest`} />
                    </>
                ) : (
                    <p className="text-sm text-muted-foreground">{CONE_MISSING[view.cone_missing ?? 'few-trades']}</p>
                )}
                <Disclosure summary="Comparar os números" className="border-t border-[hsl(var(--catalog-line))] pt-3">
                    <table className="w-full text-sm">
                        <thead>
                            <tr className="border-b border-[hsl(var(--catalog-line))] text-xs text-muted-foreground">
                                <th scope="col" className="py-2 text-left font-medium"><span className="sr-only">Número</span></th>
                                {columns.map(c => <th key={c.name} scope="col" className="py-2 pl-3 text-right font-medium">{c.name}</th>)}
                            </tr>
                        </thead>
                        <tbody>
                            {ROWS.map(([label, value]) => (
                                <tr key={label} className="border-b border-[hsl(var(--catalog-line))] align-top">
                                    <th scope="row" className="py-2 text-left font-normal text-muted-foreground">{label}</th>
                                    {columns.map(c => <td key={c.name} className="py-2 pl-3 text-right tabular-nums">{value(c.data)}</td>)}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                    <div className="space-y-2 text-xs text-muted-foreground">
                        {b.truncated && <p>O backtest mostra as primeiras 20 mil operações.</p>}
                        {b.strategies.length > 0 && <p>Estratégias no backtest: {b.strategies.join(', ')}.</p>}
                        {inc && <IncubationNote inc={inc} />}
                        {cone && (
                            <p>O gráfico sorteia mil caminhos das operações do backtest, com tantas operações quanto o histórico tem no período
                                (homologação e cópia), em % da conta. A faixa mostra onde caíram 50% e 90% deles.</p>
                        )}
                    </div>
                    {cone && (
                        <details className="text-sm">
                            <summary className="cursor-pointer font-medium">Ver o gráfico em números</summary>
                            <ConeTable cone={cone} />
                        </details>
                    )}
                </Disclosure>
            </div>
        </Section>
    );
}

function IncubationNote({ inc }: { inc: NonNullable<View['incubation']> }) {
    return (
        <p>
            Homologação:{' '}
            {inc.verified === inc.trades
                ? 'acompanhamento ao vivo da conta do trader no Trademetric Dash, verificado pela OnTick.'
                : inc.verified > 0
                    ? `acompanhamento ao vivo da conta do trader no Trademetric Dash: ${inc.verified} de ${inc.trades} operações verificadas pela OnTick, as outras informadas pelo EA do trader.`
                    : 'acompanhamento ao vivo da conta do trader no Trademetric Dash, informado pelo EA do trader.'}
            {' '}{inc.official === inc.trades
                ? 'Fazem parte do histórico: vieram antes da primeira cópia.'
                : `As ${inc.official} de antes da primeira cópia fazem parte do histórico; depois dela, vale o que os clientes receberam.`}
            {inc.before_composed > 0 && inc.composed_at && (
                ` O portfólio foi montado no Dash em ${formatDate(parseUtc(inc.composed_at))}: ${inc.before_composed === inc.trades ? 'todas' : `${inc.before_composed} delas`} são de antes, o acompanhamento ao vivo das estratégias que o compõem.`
            )}
        </p>
    );
}
