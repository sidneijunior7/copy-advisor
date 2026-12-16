import { useEffect, useMemo, useState } from 'react';
import { History, Pause, Play, SkipForward } from 'lucide-react';
import type { SimulatorReplay } from '../../api';
import { formatMoney } from '../../lib/money';
import { cn, formatDate, parseUtc } from '../../lib/utils';
import { Button } from '../ui/Button';
import LineChart from '../charts/LineChart';

const TARGET_MS = 45_000; // The month in under a minute
const MIN_STEP = 90;
const MAX_STEP = 1_400;

const signed = (v: number, currency: string) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${formatMoney(Math.abs(v), currency)}`;

// The last month of the portfolio's history, trade by trade, at the client's capital and units: so the first loss is
// seen before it is lived. It is history, not the simulation, and the badge says so
export default function Replay({ data, capital, quantity, onDone, onSkip }: {
    data: SimulatorReplay; capital: number; quantity: number; onDone: () => void; onSkip?: () => void;
}) {
    const currency = data.currency;
    const points = useMemo(() => {
        const out: { t: number; v: number; result: number }[] = [];
        let total = capital;
        for (const trade of data.trades) {
            const result = trade.result * quantity;
            total += result;
            out.push({ t: parseUtc(trade.t).getTime(), v: Math.round(total * 100) / 100, result });
        }
        return out;
    }, [data, capital, quantity]);
    const [shown, setShown] = useState(0);
    const [paused, setPaused] = useState(false);
    const done = shown >= points.length;

    useEffect(() => {
        if (paused || done) return;
        const step = Math.min(MAX_STEP, Math.max(MIN_STEP, TARGET_MS / Math.max(1, points.length)));
        const id = window.setTimeout(() => setShown(n => n + 1), step);
        return () => window.clearTimeout(id);
    }, [shown, paused, done, points.length]);

    const visible = points.slice(0, shown);
    const last = visible[visible.length - 1];
    const worst = visible.length ? Math.min(...visible.map(p => p.v)) : capital;

    return (
        <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-warning/40 bg-warning/10 px-3 py-1 text-xs font-semibold text-warning">
                    <History className="size-3.5" /> Histórico, não é a sua simulação
                </span>
                <span className="text-xs text-muted-foreground">
                    {points.length > 0 ? `Últimos ${data.days} dias do portfólio` : ''}
                </span>
            </div>

            {points.length === 0 ? (
                <p className="rounded-lg border border-border bg-muted/30 p-4 text-sm text-muted-foreground">
                    O portfólio ainda não tem operações no histórico recente para mostrar aqui. Sua simulação começa mesmo assim.
                </p>
            ) : (
                <>
                    <div className="grid grid-cols-3 gap-2 sm:gap-3">
                        <Stat label="Saldo no replay" value={formatMoney(last?.v ?? capital, currency)} />
                        <Stat label="Operação" value={`${shown} de ${points.length}`} />
                        <Stat label="Pior momento" value={formatMoney(worst, currency)} tone={worst < capital ? 'down' : undefined} />
                    </div>
                    <div className="rounded-xl border border-border bg-card p-3">
                        {visible.length > 0 && (
                            <LineChart
                                series={[{ key: 'replay', label: 'Saldo', color: 'var(--viz-series-1)', points: visible.map(p => ({ t: p.t, v: p.v })) }]}
                                ariaLabel="O saldo do replay, operação por operação"
                                formatValue={v => formatMoney(v, currency)}
                                formatTime={t => formatDate(t)}
                                height={220}
                                area
                            />
                        )}
                        {visible.length === 0 && <div className="flex h-[220px] items-center justify-center text-sm text-muted-foreground">Começando…</div>}
                    </div>
                    <p className={cn('min-h-6 text-center text-sm font-medium tabular-nums',
                        last && (last.result > 0 ? 'text-success' : last.result < 0 ? 'text-destructive' : ''))}>
                        {last ? `Operação ${shown}: ${signed(last.result, currency)}` : ''}
                    </p>
                </>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
                {points.length > 0 && !done ? (
                    <Button variant="outline" size="sm" onClick={() => setPaused(p => !p)}>
                        {paused ? <><Play /> Continuar</> : <><Pause /> Pausar</>}
                    </Button>
                ) : <span />}
                <div className="flex gap-2">
                    {!done && onSkip && <Button variant="ghost" size="sm" onClick={onSkip}><SkipForward /> Pular</Button>}
                    {!done && points.length > 0 && <Button variant="ghost" size="sm" onClick={() => setShown(points.length)}>Ir ao final</Button>}
                    {(done || points.length === 0) && <Button onClick={onDone}>Concluir o replay</Button>}
                </div>
            </div>
        </div>
    );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: 'down' }) {
    return (
        <div className="rounded-lg border border-border bg-card p-2 sm:p-3">
            <p className="text-[11px] sm:text-xs text-muted-foreground">{label}</p>
            <p className={cn('break-words text-xs font-bold tabular-nums sm:text-lg', tone === 'down' && 'text-destructive')}>{value}</p>
        </div>
    );
}
