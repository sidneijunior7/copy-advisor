import { useEffect, useMemo, useState } from 'react';
import { geoCircle, geoGraticule10, geoNaturalEarth1, geoPath } from 'd3-geo';
import { Globe2 } from 'lucide-react';
import { feature } from 'topojson-client';
import type { GeometryCollection, Topology } from 'topojson-specification';
import countriesAtlas from 'world-atlas/countries-110m.json';
import type { GlobalIndex } from '../../api';
import { cn } from '../../lib/utils';

type Placement = { align: 'left' | 'right'; dx: number; dy: number };

const LABEL_POS: Record<string, Placement> = {
    CME: { align: 'left', dx: -10, dy: -4 },
    NYSE: { align: 'right', dx: 10, dy: 6 },
    B3: { align: 'right', dx: 10, dy: 4 },
    LSE: { align: 'left', dx: -10, dy: -5 },
    XETRA: { align: 'right', dx: 10, dy: 5 },
    SSE: { align: 'left', dx: -10, dy: 4 },
    JPX: { align: 'right', dx: 10, dy: -4 },
    ASX: { align: 'right', dx: 10, dy: 4 },
};

const COUNTRY_EXCHANGE: Record<string, string> = {
    '076': 'B3',
    '840': 'NYSE',
    '826': 'LSE',
    '276': 'XETRA',
    '156': 'SSE',
    '392': 'JPX',
    '036': 'ASX',
};

const atlas = countriesAtlas as unknown as Topology<{ countries: GeometryCollection }>;
const worldFeatures = feature(atlas, atlas.objects.countries).features.filter(
    f => String(f.id ?? '').padStart(3, '0') !== '010', // Drop Antarctica to maximize usable map area
);

const projection = geoNaturalEarth1().fitExtent([[12, 12], [788, 398]], { type: 'Sphere' });
const pathGen = geoPath(projection);
const SPHERE_PATH = pathGen({ type: 'Sphere' }) ?? '';
const GRATICULE_PATH = pathGen(geoGraticule10()) ?? '';
const COUNTRY_SHAPES = worldFeatures.map(f => ({
    id: String(f.id ?? '').padStart(3, '0'),
    d: pathGen(f) ?? '',
}));

const nightHemispherePath = (now: Date) => {
    const startOfYear = Date.UTC(now.getUTCFullYear(), 0, 0);
    const dayOfYear = Math.floor((now.getTime() - startOfYear) / 86_400_000);
    const decl = -23.44 * Math.cos(((2 * Math.PI) / 365) * (dayOfYear + 10));
    const hoursUtc = now.getUTCHours() + now.getUTCMinutes() / 60;
    const rawSubLon = 180 - hoursUtc * 15;
    const subLon = ((rawSubLon + 540) % 360) - 180;
    const antiLat = -decl;
    const antiLon = subLon > 0 ? subLon - 180 : subLon + 180;
    return pathGen(geoCircle().center([antiLon, antiLat]).radius(90)()) ?? '';
};

const STATUS_LABELS: Record<GlobalIndex['status'], string> = {
    open: 'Aberta',
    pre: 'Pré-abertura',
    closed: 'Fechada',
};

const formatIndexPrice = (price: number | null) => {
    if (price == null) return '—';
    return price.toLocaleString('pt-BR', { maximumFractionDigits: 2 });
};

const formatChange = (pct: number | null) => {
    if (pct == null) return null;
    return `${pct > 0 ? '+' : ''}${pct.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
};

export default function WorldMarketMap({
    indices,
    loading = false,
    compact = false,
}: {
    indices: GlobalIndex[];
    loading?: boolean;
    compact?: boolean;
}) {
    const [selectedCode, setSelectedCode] = useState<string | null>(null);
    const [minuteKey, setMinuteKey] = useState(() => Math.floor(Date.now() / 60_000));
    useEffect(() => {
        const timer = window.setInterval(() => setMinuteKey(Math.floor(Date.now() / 60_000)), 60_000); // Night shadow
        return () => window.clearInterval(timer);
    }, []);

    const nightPath = useMemo(() => nightHemispherePath(new Date(minuteKey * 60_000)), [minuteKey]);

    const byCode = useMemo(() => {
        const map = new Map<string, GlobalIndex>();
        for (const idx of indices) map.set(idx.code, idx);
        return map;
    }, [indices]);

    const activeIndex = selectedCode ? (byCode.get(selectedCode) ?? null) : null;
    const openCount = indices.filter(i => i.status === 'open').length;

    const countryFill = (exchangeCode: string | undefined, isSelected: boolean) => {
        if (!exchangeCode) return 'fill-muted/70 dark:fill-muted/55';
        const idx = byCode.get(exchangeCode);
        if (!idx || idx.change_pct == null) {
            return isSelected ? 'fill-primary/40' : 'fill-primary/25 hover:fill-primary/40';
        }
        if (idx.change_pct > 0) {
            return isSelected ? 'fill-success/40' : 'fill-success/25 hover:fill-success/40';
        }
        if (idx.change_pct < 0) {
            return isSelected ? 'fill-destructive/40' : 'fill-destructive/25 hover:fill-destructive/40';
        }
        return isSelected ? 'fill-primary/40' : 'fill-primary/25 hover:fill-primary/40';
    };

    return (
        <section className="flex h-full flex-col justify-between rounded-2xl border border-border/80 bg-card p-5">
            <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                        <Globe2 className="size-4 text-muted-foreground" strokeWidth={1.6} />
                        <h2 className="text-sm font-semibold tracking-tight text-foreground">Índices globais</h2>
                    </div>
                    <p className="text-xs text-muted-foreground">
                        {indices.length > 0
                            ? `${openCount} de ${indices.length} bolsas em pregão agora`
                            : 'Cotações e horários ao redor do mundo'}
                    </p>
                </div>

                {activeIndex ? (
                    <div className="rounded-lg border border-border bg-secondary/40 px-2.5 py-1 text-right text-xs">
                        <p className="font-medium text-foreground">
                            {activeIndex.name} <span className="font-mono text-muted-foreground">{activeIndex.symbol}</span>
                        </p>
                        <p className="font-mono text-[11px] text-muted-foreground tabular-nums">
                            {formatIndexPrice(activeIndex.price)}
                            {activeIndex.change_pct != null && (
                                <span className={cn('ml-1.5 font-semibold', activeIndex.change_pct >= 0 ? 'text-success' : 'text-destructive')}>
                                    {formatChange(activeIndex.change_pct)}
                                </span>
                            )}
                            {' · '}
                            {activeIndex.local_time} · {STATUS_LABELS[activeIndex.status]}
                        </p>
                    </div>
                ) : (
                    <span className="font-mono text-[11px] text-muted-foreground">Yahoo Finance</span>
                )}
            </div>

            {loading && indices.length === 0 ? (
                <div className="my-4 h-44 animate-pulse rounded-xl bg-muted/40" />
            ) : (
                <div className="relative my-3">
                    <svg
                        viewBox="0 0 800 410"
                        role="img"
                        aria-label="Mapa mundial de bolsas e índices"
                        className="w-full select-none overflow-visible"
                    >
                        <defs>
                            <clipPath id="mirror-ne-sphere">
                                <path d={SPHERE_PATH} />
                            </clipPath>
                        </defs>

                        {/* Natural Earth oval ocean background */}
                        <path
                            d={SPHERE_PATH}
                            className="fill-background/70 stroke-border/70"
                            strokeWidth="1"
                        />

                        <g clipPath="url(#mirror-ne-sphere)">
                            {/* Graticule lines */}
                            <path
                                d={GRATICULE_PATH}
                                fill="none"
                                className="stroke-border/30"
                                strokeWidth="0.6"
                            />

                            {/* Real Natural Earth 110m countries */}
                            {COUNTRY_SHAPES.map(c => {
                                const exCode = COUNTRY_EXCHANGE[c.id];
                                const isSelected = exCode != null && (selectedCode === exCode || (c.id === '840' && selectedCode === 'CME'));
                                return (
                                    <path
                                        key={c.id}
                                        d={c.d}
                                        className={cn(
                                            'stroke-background/80 transition-colors duration-200',
                                            exCode && 'cursor-pointer',
                                            countryFill(exCode, isSelected),
                                        )}
                                        strokeWidth={0.5}
                                        onMouseEnter={() => { if (exCode) setSelectedCode(exCode); }}
                                        onMouseLeave={() => { if (exCode) setSelectedCode(cur => (cur === exCode ? null : cur)); }}
                                        onClick={() => { if (exCode) setSelectedCode(cur => (cur === exCode ? null : exCode)); }}
                                    />
                                );
                            })}

                            {/* Real-time astronomical night shadow */}
                            {nightPath && (
                                <path
                                    d={nightPath}
                                    className="pointer-events-none fill-black/30 dark:fill-black/45"
                                />
                            )}
                        </g>

                        {/* Exchange markers projected with geoNaturalEarth1 */}
                        {indices.map(idx => {
                            const coords = projection([idx.lon, idx.lat]);
                            if (!coords) return null;
                            const [cx, cy] = coords;
                            const placement = LABEL_POS[idx.code] ?? { align: 'right', dx: 10, dy: 4 };
                            const pct = formatChange(idx.change_pct);
                            const isSelected = selectedCode === idx.code;
                            const ringClass =
                                idx.status === 'open'
                                    ? 'stroke-success'
                                    : idx.status === 'pre'
                                        ? 'stroke-warning'
                                        : 'stroke-muted-foreground/70';

                            return (
                                <g
                                    key={idx.code}
                                    className="cursor-pointer"
                                    onMouseEnter={() => setSelectedCode(idx.code)}
                                    onMouseLeave={() => setSelectedCode(cur => (cur === idx.code ? null : cur))}
                                    onClick={() => setSelectedCode(cur => (cur === idx.code ? null : idx.code))}
                                >
                                    <circle
                                        cx={cx}
                                        cy={cy}
                                        r={isSelected ? 9.5 : 7.5}
                                        className={cn('fill-card/90 transition-all', ringClass)}
                                        strokeWidth={idx.status === 'open' ? 2 : 1.5}
                                        strokeDasharray={idx.status === 'pre' ? '3 2' : undefined}
                                    />
                                    <circle
                                        cx={cx}
                                        cy={cy}
                                        r={2.4}
                                        className={cn(
                                            idx.status === 'open'
                                                ? 'fill-success'
                                                : idx.status === 'pre'
                                                    ? 'fill-warning'
                                                    : 'fill-muted-foreground',
                                        )}
                                    />
                                    {!compact && (
                                        <text
                                            x={cx + placement.dx}
                                            y={cy + placement.dy}
                                            textAnchor={placement.align === 'left' ? 'end' : 'start'}
                                            paintOrder="stroke"
                                            strokeWidth={3}
                                            className="fill-foreground stroke-card/90 font-mono text-[10.5px] font-semibold"
                                        >
                                            {idx.code}{' '}
                                            {pct && (
                                                <tspan
                                                    className={cn(
                                                        idx.change_pct! >= 0 ? 'fill-success' : 'fill-destructive',
                                                    )}
                                                >
                                                    {pct} {idx.change_pct! >= 0 ? '▲' : '▼'}
                                                </tspan>
                                            )}
                                        </text>
                                    )}
                                </g>
                            );
                        })}
                    </svg>
                </div>
            )}

            {/* Compact grid on mobile so quotes stay readable */}
            {compact && indices.length > 0 && (
                <div className="mb-3 grid grid-cols-2 gap-2">
                    {indices.map(idx => (
                        <div
                            key={idx.code}
                            className="flex items-center justify-between rounded-lg border border-border/60 bg-background/50 px-2.5 py-1.5 text-xs"
                        >
                            <span className="inline-flex items-center gap-1.5 font-mono font-semibold">
                                <span
                                    className={cn(
                                        'size-1.5 rounded-full',
                                        idx.status === 'open' ? 'bg-success' : idx.status === 'pre' ? 'bg-warning' : 'bg-muted-foreground/60',
                                    )}
                                />
                                {idx.code}
                            </span>
                            <span
                                className={cn(
                                    'font-mono text-[11px] font-medium tabular-nums',
                                    idx.change_pct == null
                                        ? 'text-muted-foreground'
                                        : idx.change_pct >= 0
                                            ? 'text-success'
                                            : 'text-destructive',
                                )}
                            >
                                {formatChange(idx.change_pct) ?? '—'}
                            </span>
                        </div>
                    ))}
                </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 text-[11px] text-muted-foreground">
                <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                    <span className="inline-flex items-center gap-1">
                        <span className="size-2 rounded-full border-2 border-success" /> negociando
                    </span>
                    <span className="inline-flex items-center gap-1">
                        <span className="size-2 rounded-full border border-dashed border-warning" /> pré-abertura
                    </span>
                    <span>sombra = noite</span>
                </span>
                {!compact && <span>passe o mouse sobre um índice</span>}
            </div>
        </section>
    );
}
