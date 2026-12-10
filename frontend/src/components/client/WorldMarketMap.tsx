import { useMemo, useState } from 'react';
import { Globe2 } from 'lucide-react';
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

const CONTINENTS: { id: string; coords: [number, number][]; highlight?: boolean }[] = [
    {
        id: 'na',
        coords: [
            [-168, 66], [-162, 70], [-138, 70], [-124, 72], [-95, 74], [-80, 68], [-64, 60],
            [-53, 48], [-67, 44], [-75, 36], [-81, 25], [-83, 30], [-90, 29], [-97, 26],
            [-96, 19], [-88, 21], [-84, 11], [-78, 8], [-84, 9], [-92, 15], [-105, 20],
            [-110, 24], [-117, 32], [-124, 42], [-130, 54], [-148, 60], [-166, 60],
        ],
    },
    {
        id: 'gl',
        coords: [[-72, 78], [-42, 83], [-18, 81], [-22, 71], [-42, 60], [-52, 64], [-60, 74]],
    },
    {
        id: 'sa',
        highlight: true,
        coords: [
            [-81, 9], [-76, 11], [-68, 12], [-61, 10], [-50, 1], [-35, -6], [-38, -14],
            [-40, -22], [-48, -28], [-54, -34], [-62, -40], [-67, -52], [-72, -55],
            [-75, -46], [-72, -34], [-71, -18], [-78, -12], [-81, -5],
        ],
    },
    {
        id: 'uk',
        coords: [[-10, 51], [-6, 58], [-1, 58], [1, 52], [-5, 50]],
    },
    {
        id: 'eu',
        coords: [
            [-9, 37], [-9, 43], [-2, 43], [0, 47], [4, 52], [9, 55], [5, 61], [14, 68],
            [28, 71], [32, 68], [28, 60], [22, 55], [24, 48], [29, 45], [28, 41], [22, 37],
            [16, 38], [12, 43], [7, 44], [2, 41], [-5, 36],
        ],
    },
    {
        id: 'af',
        coords: [
            [-17, 15], [-13, 28], [-6, 36], [10, 37], [25, 32], [33, 31], [43, 12], [51, 12],
            [41, -2], [40, -15], [34, -26], [20, -35], [15, -27], [12, -14], [9, 4], [2, 6],
            [-8, 5], [-15, 11],
        ],
    },
    {
        id: 'mg',
        coords: [[44, -25], [49, -12], [50, -16], [47, -25]],
    },
    {
        id: 'as',
        coords: [
            [28, 41], [35, 37], [35, 31], [43, 13], [59, 22], [56, 26], [62, 25], [73, 20],
            [77, 8], [82, 16], [90, 22], [98, 16], [104, 2], [105, 10], [109, 18], [121, 25],
            [122, 36], [129, 35], [129, 41], [141, 46], [143, 58], [162, 60], [178, 66],
            [168, 70], [120, 73], [95, 76], [65, 70], [55, 68], [42, 67], [32, 60], [30, 46],
        ],
    },
    {
        id: 'jp',
        coords: [[130, 31], [135, 34], [141, 38], [145, 44], [140, 42], [136, 36]],
    },
    {
        id: 'id',
        coords: [[96, 5], [105, -6], [115, -8], [118, 1], [106, -2]],
    },
    {
        id: 'au',
        coords: [
            [114, -22], [122, -17], [132, -12], [137, -15], [142, -11], [146, -18],
            [153, -26], [150, -37], [140, -38], [132, -32], [120, -34], [115, -34], [113, -26],
        ],
    },
    {
        id: 'nz',
        coords: [[167, -46], [174, -41], [178, -37], [175, -43]],
    },
];

const DEG = Math.PI / 180;

const project = (lon: number, lat: number): [number, number] => {
    const rad = lat * DEG;
    const x = 400 + (lon / 180) * 372 * Math.cos(rad * 0.45);
    const y = 195 - (lat / 90) * 176;
    return [x, y];
};

const polygonPath = (coords: [number, number][]) =>
    coords
        .map(([lon, lat], i) => {
            const [x, y] = project(lon, lat);
            return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join('') + 'Z';

const nightTerminatorPath = (now: Date) => {
    const startOfYear = Date.UTC(now.getUTCFullYear(), 0, 0);
    const dayOfYear = Math.floor((now.getTime() - startOfYear) / 86_400_000);
    const decl = -23.44 * Math.cos(((2 * Math.PI) / 365) * (dayOfYear + 10));
    const hoursUtc = now.getUTCHours() + now.getUTCMinutes() / 60;
    const rawSubLon = 180 - hoursUtc * 15;
    const subLon = ((rawSubLon + 540) % 360) - 180;
    const safeDecl = Math.abs(decl) < 0.25 ? (decl >= 0 ? 0.25 : -0.25) : decl;
    const tanDecl = Math.tan(safeDecl * DEG);

    const pts: [number, number][] = [];
    for (let lon = -180; lon <= 180; lon += 6) {
        const lat = Math.atan(-Math.cos((lon - subLon) * DEG) / tanDecl) / DEG;
        pts.push([lon, Math.max(-89.5, Math.min(89.5, lat))]);
    }
    const nightPole = safeDecl >= 0 ? -90 : 90;
    pts.push([180, nightPole], [-180, nightPole]);
    return polygonPath(pts);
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
    const [minuteKey] = useState(() => Math.floor(Date.now() / 60_000));

    const continentPaths = useMemo(
        () => CONTINENTS.map(c => ({ id: c.id, highlight: c.highlight, d: polygonPath(c.coords) })),
        [],
    );
    const nightPath = useMemo(() => nightTerminatorPath(new Date(minuteKey * 60_000)), [minuteKey]);

    const activeIndex = useMemo(
        () => indices.find(i => i.code === selectedCode) ?? null,
        [indices, selectedCode],
    );

    const openCount = indices.filter(i => i.status === 'open').length;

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
                        viewBox="0 0 800 390"
                        role="img"
                        aria-label="Mapa mundial de bolsas e índices"
                        className="w-full select-none overflow-visible"
                    >
                        <defs>
                            <clipPath id="mirror-world-oval">
                                <ellipse cx="400" cy="195" rx="386" ry="184" />
                            </clipPath>
                        </defs>

                        {/* Globe silhouette */}
                        <ellipse
                            cx="400"
                            cy="195"
                            rx="386"
                            ry="184"
                            className="fill-background/70 stroke-border/70"
                            strokeWidth="1"
                        />

                        <g clipPath="url(#mirror-world-oval)">
                            {/* Subtle graticule */}
                            {[-60, -30, 0, 30, 60].map(lat => {
                                const [, y] = project(0, lat);
                                return (
                                    <line
                                        key={`lat-${lat}`}
                                        x1="14"
                                        x2="786"
                                        y1={y}
                                        y2={y}
                                        className="stroke-border/35"
                                        strokeWidth="0.7"
                                    />
                                );
                            })}
                            {[-120, -60, 0, 60, 120].map(lon => {
                                const [x] = project(lon, 0);
                                return (
                                    <line
                                        key={`lon-${lon}`}
                                        x1={x}
                                        x2={x}
                                        y1="11"
                                        y2="379"
                                        className="stroke-border/30"
                                        strokeWidth="0.7"
                                    />
                                );
                            })}

                            {/* Continents */}
                            {continentPaths.map(c => (
                                <path
                                    key={c.id}
                                    d={c.d}
                                    className={cn(
                                        c.highlight
                                            ? 'fill-primary/25 stroke-primary/40'
                                            : 'fill-muted/75 stroke-border/60',
                                    )}
                                    strokeWidth="0.8"
                                    strokeLinejoin="round"
                                />
                            ))}

                            {/* Real-time night terminator shadow */}
                            <path
                                d={nightPath}
                                className="fill-black/35 dark:fill-black/45"
                            />
                        </g>

                        {/* Exchange markers */}
                        {indices.map(idx => {
                            const [cx, cy] = project(idx.lon, idx.lat);
                            const placement = LABEL_POS[idx.code] ?? { align: 'right', dx: 10, dy: 4 };
                            const pct = formatChange(idx.change_pct);
                            const isSelected = selectedCode === idx.code;
                            const ringClass =
                                idx.status === 'open'
                                    ? 'stroke-success'
                                    : idx.status === 'pre'
                                        ? 'stroke-warning'
                                        : 'stroke-muted-foreground/60';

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
                                        r={isSelected ? 10 : 8}
                                        className={cn('fill-card/90 transition-all', ringClass)}
                                        strokeWidth={idx.status === 'open' ? 2 : 1.5}
                                        strokeDasharray={idx.status === 'pre' ? '3 2' : undefined}
                                    />
                                    <circle
                                        cx={cx}
                                        cy={cy}
                                        r={2.5}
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
                                            className="fill-foreground font-mono text-[10.5px] font-semibold"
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
