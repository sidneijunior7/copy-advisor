import { useEffect, useId, useRef, useState, type CSSProperties } from 'react';
import { useWidth } from './useWidth';

type SparklineProps = {
    values: number[];
    label: string;
    height?: number;
    variant?: 'area' | 'line';
    edgeLabels?: [string, string];
    // The catalog card: thicker glowing line, dashed line at where the curve started, drawn again when the card is
    // hovered or, on a touch screen, comes into view
    glow?: boolean;
};

// The cumulative result curve of a catalog card or headline: clean area gradient by default,
// or a plain baseline-anchored line when `variant="line"` is chosen.
export default function Sparkline({ values, label, height = 40, variant = 'area', edgeLabels, glow = false }: SparklineProps) {
    const rawId = useId();
    const gradId = `spark-grad-${rawId.replace(/:/g, '')}`;
    const [ref, width] = useWidth<HTMLDivElement>(240, 80);
    const svg = useRef<SVGSVGElement>(null);
    const [inView, setInView] = useState(false);
    const empty = values.length < 2;

    // Without a mouse there is no hover: the chart is drawn when it is almost all on screen, and again after it has
    // been swiped mostly away (the next card of a row keeps a piece showing)
    useEffect(() => {
        // The box around the chart, not the chart: the observer counts the clip-path of the drawing, which would
        // report it gone as soon as it starts and loop
        const el = svg.current?.parentElement;
        if (!glow || !el || !window.matchMedia('(hover: none)').matches) return;
        const observer = new IntersectionObserver(([entry]) => {
            if (entry.intersectionRatio >= 0.9) setInView(true);
            else if (entry.intersectionRatio < 0.5) setInView(false);
        }, { threshold: [0.5, 0.9] });
        observer.observe(el);
        return () => observer.disconnect();
    }, [glow, empty]);

    if (empty) {
        return (
            <div
                style={{ height }}
                className="flex items-center justify-center rounded-lg border border-dashed border-border/60 bg-muted/20 text-xs text-muted-foreground"
            >
                Sem histórico suficiente
            </div>
        );
    }

    const isArea = variant === 'area';
    const min = isArea ? Math.min(...values) : Math.min(0, ...values);
    const max = isArea ? Math.max(...values) : Math.max(0, ...values);
    const span = max - min;
    const padX = glow ? 5 : 3;
    const padY = glow ? 6 : 4;

    const x = (i: number) => padX + (i / (values.length - 1)) * (width - padX * 2);
    const y = (v: number) => (span === 0 ? height / 2 : padY + (1 - (v - min) / span) * (height - padY * 2));

    const linePath = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
    const areaPath = `${linePath} L${x(values.length - 1).toFixed(1)},${height} L${x(0).toFixed(1)},${height} Z`;

    const last = values[values.length - 1];
    const stroke = isArea
        ? (last < 0 ? 'hsl(var(--destructive))' : 'hsl(var(--success))')
        : 'var(--viz-series-1)';

    const baseline = glow ? values[0] : 0;
    const showBaseline = glow || (isArea ? (min < 0 && max > 0) : true);
    // The halo is CSS (.spark-glow), so the light theme can drop it
    const shine = glow ? { '--spark-glow': stroke.replace(/\)$/, ' / 0.7)') } as CSSProperties : undefined;

    return (
        <div ref={ref} className="w-full">
            <svg
                ref={svg}
                width={width}
                height={height}
                role="img"
                aria-label={label}
                className={`block overflow-visible${glow ? ' spark-draw' : ''}${inView ? ' spark-in-view' : ''}`}
            >
                {isArea && (
                    <defs>
                        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor={stroke} stopOpacity={glow ? 0.36 : 0.3} />
                            <stop offset="75%" stopColor={stroke} stopOpacity={glow ? 0.08 : 0.04} />
                            <stop offset="100%" stopColor={stroke} stopOpacity={0} />
                        </linearGradient>
                    </defs>
                )}
                {showBaseline && (
                    <line
                        x1={padX}
                        x2={width - padX}
                        y1={y(baseline)}
                        y2={y(baseline)}
                        stroke="hsl(var(--muted-foreground))"
                        strokeOpacity={glow ? 0.35 : isArea ? 0.2 : 0.4}
                        strokeWidth={1}
                        strokeDasharray={glow ? '4 4' : isArea ? '2 3' : undefined}
                    />
                )}
                {isArea && <path d={areaPath} fill={`url(#${gradId})`} />}
                {isArea && !glow && (
                    <line
                        x1={padX}
                        x2={width - padX}
                        y1={height - 0.5}
                        y2={height - 0.5}
                        stroke="hsl(var(--border))"
                        strokeOpacity={0.65}
                        strokeWidth={1}
                    />
                )}
                <path d={linePath} fill="none" stroke={stroke} strokeWidth={glow ? 3 : 2} strokeLinejoin="round" strokeLinecap="round" style={shine} className={glow ? 'spark-glow' : undefined} />
                {isArea && (
                    <circle
                        cx={x(values.length - 1)}
                        cy={y(last)}
                        r={glow ? 8 : 6}
                        fill={stroke}
                        fillOpacity={0.22}
                    />
                )}
                <circle
                    cx={x(values.length - 1)}
                    cy={y(last)}
                    r={glow ? 4.5 : isArea ? 3 : 2.5}
                    style={shine}
                    className={glow ? 'spark-glow' : undefined}
                    fill={stroke}
                    stroke={isArea ? undefined : 'hsl(var(--card))'}
                    strokeWidth={isArea ? undefined : 1.5}
                />
            </svg>
            {edgeLabels && (
                <div className={glow
                    ? 'mt-[4px] flex items-center justify-between text-[13px] leading-[18px] text-[hsl(var(--catalog-muted))]'
                    : 'mt-1.5 flex items-center justify-between text-[11px] text-muted-foreground/75'}>
                    <span>{edgeLabels[0]}</span>
                    <span>{edgeLabels[1]}</span>
                </div>
            )}
        </div>
    );
}
