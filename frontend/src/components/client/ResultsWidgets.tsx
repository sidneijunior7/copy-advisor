import { Link } from 'react-router-dom';
import { ArrowUpRight, CalendarClock, Trophy } from 'lucide-react';
import type { MarketNewsEvent, TopStrategy } from '../../api';
import { formatMoney } from '../../lib/money';
import { cn } from '../../lib/utils';

const IMPACT_META: Record<MarketNewsEvent['impact'], { label: string; dot: string; text: string }> = {
    high: { label: 'Alto', dot: 'bg-destructive', text: 'text-destructive' },
    medium: { label: 'Médio', dot: 'bg-warning', text: 'text-warning' },
    low: { label: 'Baixo', dot: 'bg-muted-foreground/60', text: 'text-muted-foreground' },
    holiday: { label: 'Feriado', dot: 'bg-muted-foreground/40', text: 'text-muted-foreground' },
};

export function TopStrategiesCard({ items, loading }: { items: TopStrategy[]; loading: boolean }) {
    return (
        <section className="flex flex-col justify-between rounded-2xl border border-border/80 bg-card p-5">
            <div className="space-y-4">
                <div className="flex items-start justify-between gap-2">
                    <div className="space-y-0.5">
                        <div className="flex items-center gap-2">
                            <Trophy className="size-4 text-muted-foreground" strokeWidth={1.6} />
                            <h2 className="text-sm font-semibold tracking-tight text-foreground">Top 5 Estratégias</h2>
                        </div>
                        <p className="text-xs text-muted-foreground">Maior lucro/contrato no mês</p>
                    </div>
                </div>

                {loading ? (
                    <div className="space-y-2.5">
                        {[1, 2, 3, 4, 5].map(i => (
                            <div key={i} className="h-11 animate-pulse rounded-lg bg-muted/40" />
                        ))}
                    </div>
                ) : items.length === 0 ? (
                    <p className="py-8 text-center text-xs text-muted-foreground">
                        Nenhuma estratégia com operações fechadas nos últimos 30 dias.
                    </p>
                ) : (
                    <ol className="divide-y divide-border/60">
                        {items.map((item, idx) => {
                            const href = item.copied && item.license_id
                                ? `/client/licenses/${item.license_id}`
                                : `/marketplace/${item.listing_slug}`;
                            return (
                                <li key={`${item.listing_slug}-${item.strategy_id}`}>
                                    <Link
                                        to={href}
                                        className="group flex items-center justify-between gap-2.5 py-2.5 transition-colors first:pt-0 last:pb-0 hover:text-primary"
                                    >
                                        <div className="flex min-w-0 items-start gap-2.5">
                                            <span className="mt-0.5 w-4 shrink-0 font-mono text-xs text-muted-foreground tabular-nums">
                                                {idx + 1}.
                                            </span>
                                            <div className="min-w-0">
                                                <div className="flex flex-wrap items-center gap-1.5">
                                                    <span className="truncate text-xs font-semibold text-foreground group-hover:text-primary sm:text-sm">
                                                        {item.strategy_name}
                                                    </span>
                                                    {item.copied && (
                                                        <span className="rounded-full bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                                                            Você copia
                                                        </span>
                                                    )}
                                                </div>
                                                <p className="truncate text-[11px] text-muted-foreground">
                                                    {item.portfolio_name}
                                                </p>
                                            </div>
                                        </div>

                                        <div className="flex shrink-0 items-center gap-1">
                                            <span
                                                className={cn(
                                                    'font-mono text-xs font-semibold tabular-nums',
                                                    item.per_lot > 0 ? 'text-success' : item.per_lot < 0 ? 'text-destructive' : 'text-foreground',
                                                )}
                                            >
                                                {item.per_lot > 0 ? '+' : ''}
                                                {formatMoney(item.per_lot, item.currency)}/ct
                                            </span>
                                            <ArrowUpRight className="size-3.5 text-muted-foreground/50 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-primary" />
                                        </div>
                                    </Link>
                                </li>
                            );
                        })}
                    </ol>
                )}
            </div>

            <p className="mt-4 border-t border-border/60 pt-2.5 text-[11px] text-muted-foreground">
                Resultados passados não garantem retorno futuro.
            </p>
        </section>
    );
}

export function TodayNewsCard({
    news,
    loading,
}: {
    news: { day_label: string; events: MarketNewsEvent[] } | null;
    loading: boolean;
}) {
    const events = news?.events ?? [];
    const title = news?.day_label === 'Próximo pregão' ? 'Próximo pregão' : 'Notícias de hoje';

    return (
        <section className="flex flex-col justify-between rounded-2xl border border-border/80 bg-card p-5">
            <div className="space-y-4">
                <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                        <CalendarClock className="size-4 text-muted-foreground" strokeWidth={1.6} />
                        <h2 className="text-sm font-semibold tracking-tight text-foreground">{title}</h2>
                    </div>
                    <p className="text-xs text-muted-foreground">Calendário econômico e impacto</p>
                </div>

                {loading ? (
                    <div className="space-y-2.5">
                        {[1, 2, 3, 4, 5].map(i => (
                            <div key={i} className="h-10 animate-pulse rounded-lg bg-muted/40" />
                        ))}
                    </div>
                ) : events.length === 0 ? (
                    <p className="py-8 text-center text-xs text-muted-foreground">
                        Sem eventos econômicos relevantes no momento.
                    </p>
                ) : (
                    <ul className="max-h-[245px] divide-y divide-border/60 overflow-y-auto pr-1 scrollbar-none">
                        {events.map((ev, i) => {
                            const meta = IMPACT_META[ev.impact] ?? IMPACT_META.low;
                            return (
                                <li key={`${ev.time}-${ev.country}-${ev.title}-${i}`} className="py-2.5 first:pt-0 last:pb-0">
                                    <div className="flex items-start justify-between gap-2">
                                        <div className="min-w-0 space-y-0.5">
                                            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                                                <span className="font-mono tabular-nums">{ev.time}</span>
                                                <span className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[10px] font-medium text-foreground">
                                                    {ev.country}
                                                </span>
                                            </div>
                                            <p className="line-clamp-2 text-xs font-medium leading-snug text-foreground">
                                                {ev.title}
                                            </p>
                                            {(ev.forecast || ev.previous) && (
                                                <p className="font-mono text-[10px] text-muted-foreground">
                                                    {ev.forecast && `Prev: ${ev.forecast}`}
                                                    {ev.forecast && ev.previous && ' · '}
                                                    {ev.previous && `Ant: ${ev.previous}`}
                                                </p>
                                            )}
                                        </div>

                                        <span className={cn('inline-flex shrink-0 items-center gap-1 text-[11px] font-medium', meta.text)}>
                                            <span className={cn('size-1.5 rounded-full', meta.dot)} />
                                            {meta.label}
                                        </span>
                                    </div>
                                </li>
                            );
                        })}
                    </ul>
                )}
            </div>

            <p className="mt-4 border-t border-border/60 pt-2.5 text-[11px] text-muted-foreground">
                Eventos de alto impacto podem aumentar a oscilação.
            </p>
        </section>
    );
}
