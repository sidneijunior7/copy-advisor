import { useId } from 'react';
import { useWidth } from './useWidth';

type SparklineProps = {
    values: number[];
    label: string;
    height?: number;
    variant?: 'area' | 'line';
    edgeLabels?: [string, string];
};

// The cumulative result curve of a catalog card or headline: clean area gradient by default,
// or a plain baseline-anchored line when `variant="line"` is chosen.
export default function Sparkline({ values, label, height = 40, variant = 'area', edgeLabels }: SparklineProps) {
    const rawId = useId();
    const gradId = `spark-grad-${rawId.replace(/:/g, '')}`;
    const [ref, width] = useWidth<HTMLDivElement>(240, 80);

    if (values.length < 2) {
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
    const padX = 3;
    const padY = 4;

    const x = (i: number) => padX + (i / (values.length - 1)) * (width - padX * 2);
    const y = (v: number) => (span === 0 ? height / 2 : padY + (1 - (v - min) / span) * (height - padY * 2));

    const linePath = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
    const areaPath = `${linePath} L${x(values.length - 1).toFixed(1)},${height} L${x(0).toFixed(1)},${height} Z`;

    const last = values[values.length - 1];
    const stroke = isArea
        ? (last < 0 ? 'hsl(var(--destructive))' : 'hsl(var(--success))')
        : 'var(--viz-series-1)';

    const showZeroLine = isArea ? (min < 0 && max > 0) : true;

    return (
        <div ref={ref} className="w-full">
            <svg width={width} height={height} role="img" aria-label={label} className="block overflow-visible">
                {isArea && (
                    <defs>
                        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor={stroke} stopOpacity={0.3} />
                            <stop offset="75%" stopColor={stroke} stopOpacity={0.04} />
                            <stop offset="100%" stopColor={stroke} stopOpacity={0} />
                        </linearGradient>
                    </defs>
                )}
                {showZeroLine && (
                    <line
                        x1={padX}
                        x2={width - padX}
                        y1={y(0)}
                        y2={y(0)}
                        stroke="hsl(var(--muted-foreground))"
                        strokeOpacity={isArea ? 0.2 : 0.4}
                        strokeWidth={1}
                        strokeDasharray={isArea ? '2 3' : undefined}
                    />
                )}
                {isArea && <path d={areaPath} fill={`url(#${gradId})`} />}
                {isArea && (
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
                <path d={linePath} fill="none" stroke={stroke} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                {isArea && (
                    <circle
                        cx={x(values.length - 1)}
                        cy={y(last)}
                        r={6}
                        fill={stroke}
                        fillOpacity={0.22}
                    />
                )}
                <circle
                    cx={x(values.length - 1)}
                    cy={y(last)}
                    r={isArea ? 3 : 2.5}
                    fill={stroke}
                    stroke={isArea ? undefined : 'hsl(var(--card))'}
                    strokeWidth={isArea ? undefined : 1.5}
                />
            </svg>
            {edgeLabels && (
                <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted-foreground/75">
                    <span>{edgeLabels[0]}</span>
                    <span>{edgeLabels[1]}</span>
                </div>
            )}
        </div>
    );
}
