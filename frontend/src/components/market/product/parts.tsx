import { BadgeCheck, ChevronDown } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '../../../lib/utils';

// The pieces the portfolio's page is made of, in the catalog card's language: figures without boxes, one surface

// The trader's initials, until the API has their photo
export function Avatar({ name, className }: { name: string; className?: string }) {
    const parts = name.trim().split(/\s+/).filter(Boolean);
    const initials = parts.length === 0 ? 'TR' : parts.length === 1 ? parts[0].slice(0, 2) : `${parts[0][0]}${parts[parts.length - 1][0]}`;
    return (
        <span aria-hidden className={cn('inline-flex shrink-0 items-center justify-center rounded-full bg-foreground/10 font-semibold uppercase text-foreground', className)}>
            {initials}
        </span>
    );
}

export function Verified({ className }: { className?: string }) {
    return (
        <BadgeCheck
            aria-label="Trader verificado"
            className={cn('shrink-0 [&>path:first-child]:fill-sky-400 [&>path:first-child]:stroke-sky-400 [&>path:last-child]:stroke-white [&>path:last-child]:[stroke-width:2.75]', className)}
        />
    );
}

export function Section({ id, title, hint, children }: { id?: string; title: string; hint?: string; children: ReactNode }) {
    return (
        <section id={id} className="scroll-mt-24 space-y-4">
            <div>
                <h2 className="text-lg font-semibold tracking-tight sm:text-xl">{title}</h2>
                {hint && <p className="mt-1 text-sm text-muted-foreground">{hint}</p>}
            </div>
            {children}
        </section>
    );
}

// What most people do not need, one tap away
export function Disclosure({ summary, children, className }: { summary: string; children: ReactNode; className?: string }) {
    return (
        <details className={cn('group/more', className)}>
            <summary className="flex cursor-pointer list-none items-center gap-1.5 py-1 text-sm font-medium text-primary [&::-webkit-details-marker]:hidden">
                {summary}
                <ChevronDown className="size-4 transition-transform group-open/more:rotate-180" />
            </summary>
            <div className="space-y-5 pt-4">{children}</div>
        </details>
    );
}

export function Figure({ label, value, hint, className }: { label: string; value: string; hint?: string; className?: string }) {
    return (
        <div className="min-w-0">
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className={cn('mt-1 whitespace-nowrap text-2xl font-bold tracking-tight tabular-nums sm:text-[1.7rem]', className)}>{value}</dd>
            {hint && <dd className="mt-0.5 text-xs text-muted-foreground">{hint}</dd>}
        </div>
    );
}

export function Segmented<T extends string | number>({ label, options, value, onChange, className }: {
    label: string; options: { value: T; label: string }[]; value: T; onChange: (value: T) => void; className?: string;
}) {
    return (
        <div role="group" aria-label={label} className={cn('inline-flex rounded-full border border-[hsl(var(--catalog-line,var(--border)))] p-0.5', className)}>
            {options.map(o => (
                <button
                    key={o.value}
                    type="button"
                    aria-pressed={o.value === value}
                    onClick={() => onChange(o.value)}
                    className={cn(
                        'flex-1 whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                        o.value === value ? 'bg-primary/15 text-primary' : 'text-muted-foreground hover:text-foreground',
                    )}
                >
                    {o.label}
                </button>
            ))}
        </div>
    );
}
