import { useEffect, useRef, useState, type ReactNode, type SelectHTMLAttributes } from 'react';
import { Link } from 'react-router-dom';
import {
    ArrowUpDown, ArrowUpRight, BadgeCheck, ChevronDown, ChevronLeft, ChevronRight,
    Filter, LayoutGrid, List, Store, TrendingDown, TrendingUp,
} from 'lucide-react';
import api, { MARKETS, type PublicListing } from '../../api';
import Sparkline from '../../components/charts/Sparkline';
import EmptyState from '../../components/EmptyState';
import { Badge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Faq, HowItWorks } from '../../components/market/HowItWorks';
import { useAuth } from '../../context/AuthContext';
import { IconSelect } from '../../components/ui/Field';
import { formatMoney, periodLabel } from '../../lib/money';
import { Skeleton } from './checkout/parts';
import { cn } from '../../lib/utils';

// From this many portfolios on screen, the catalog turns into one row per market
const SHELF_MIN = 8;
// The rows by asset that go last, in this order: what has no result per lot to compare yet
const NO_ASSET = 'Ativo não informado';
const NO_TRADES = 'Sem operações ainda';
const LAST = [NO_ASSET, NO_TRADES];

const SORTS = {
    // Return for each point of the biggest fall: the top is not the one that risked the most
    recommended: {
        label: 'Retorno por risco',
        key: (l: PublicListing) => (l.stats.return_pct == null ? Infinity : -(l.stats.return_pct / Math.max(l.stats.max_drawdown_pct ?? 0, 5))),
    },
    return: { label: 'Maior retorno', key: (l: PublicListing) => -(l.stats.return_pct ?? -Infinity) },
    drawdown: { label: 'Menor queda', key: (l: PublicListing) => l.stats.max_drawdown_pct ?? Infinity },
    perLot: { label: 'Maior lucro por lote', key: (l: PublicListing) => -(l.stats.per_lot ?? -Infinity) },
    trades: { label: 'Mais operações', key: (l: PublicListing) => -l.stats.trades },
    recent: { label: 'Mais recentes', key: (l: PublicListing) => -new Date(l.published_at ?? 0).getTime() },
} as const;
type Sort = keyof typeof SORTS;
type ViewMode = 'cards' | 'list';

const pct = (v: number | null) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`);

function initialsOf(name: string) {
    const parts = name.trim().split(/\s+/).filter(Boolean);
    if (parts.length === 0) return 'TR';
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function priceHeadingOf(l: PublicListing) {
    const hasPrefix = (l.plans?.some(p => p.per_contract) || (l.plans?.length ?? 0) > 1) && l.price != null && l.price > 0;
    return hasPrefix ? 'A partir de' : (l.default_days === 30 ? 'Mensalidade' : 'Assinatura');
}

function CardPrice({ l }: { l: PublicListing }) {
    if (l.price == null) {
        return <span className="font-mono text-sm font-bold text-foreground">Sob consulta</span>;
    }
    if (l.price === 0) {
        return <span className="font-mono text-[15px] font-bold text-success">Gratuito</span>;
    }
    return (
        <p className="mt-0.5 whitespace-nowrap">
            <span className="font-mono text-[15px] font-bold tabular-nums text-foreground">
                {formatMoney(l.price, l.currency)}
            </span>
            <span className="ml-1 text-xs font-normal text-muted-foreground">
                /{periodLabel(l.default_days)}
            </span>
        </p>
    );
}

function ListingCard({ l, perLot = false }: { l: PublicListing; perLot?: boolean }) {
    const priceHeading = priceHeadingOf(l);
    const hasReturn = l.stats.return_pct != null && l.stats.return_pct !== 0;
    const hasDrawdown = l.stats.max_drawdown_pct != null && l.stats.max_drawdown_pct > 0;

    return (
        <Link
            to={`/marketplace/${l.slug}`}
            className="group flex cursor-pointer flex-col rounded-2xl border border-border/80 bg-card p-5 transition-all duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] hover:border-primary/45 hover:shadow-lg md:hover:-translate-y-0.5"
        >
            <div className="flex items-start justify-between gap-2">
                <div className="flex flex-wrap gap-1.5">
                    {l.markets.map((m, idx) => (
                        <Badge key={m} variant={idx === 0 ? 'primary' : 'muted'} className="px-2.5 py-0.5 text-[11px] font-medium">
                            {m}
                        </Badge>
                    ))}
                </div>
                <span
                    className="inline-flex items-center gap-1 font-mono text-xs font-medium tracking-wide text-muted-foreground transition-colors group-hover:text-foreground"
                    title={l.stats.assets.length > 0 ? 'Ativos negociados nos últimos 12 meses' : 'Ver portfólio'}
                >
                    {l.stats.assets.length > 0 && <span className="truncate">{l.stats.assets.join(' · ')}</span>}
                    <ArrowUpRight className="size-3.5 shrink-0 transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
                </span>
            </div>

            <h3 className="mt-3 font-spartan text-lg font-bold leading-snug tracking-tight text-foreground sm:text-xl">
                {l.title}
            </h3>
            <div className="mt-1 flex items-center gap-1.5 text-xs text-muted-foreground">
                <span
                    className="inline-flex size-[18px] shrink-0 items-center justify-center rounded-full border border-border/80 bg-muted text-[9px] font-semibold text-foreground/90"
                    aria-hidden="true"
                >
                    {initialsOf(l.manager.name)}
                </span>
                <span className="truncate">Por {l.manager.name}</span>
                <BadgeCheck className="size-3.5 shrink-0 fill-sky-500 text-card" aria-label="Trader verificado" />
            </div>
            <p className="mt-2.5 line-clamp-2 min-h-[2.25rem] text-[13px] leading-snug text-muted-foreground/90">
                {l.summary ?? ''}
            </p>

            <dl className="mt-3.5 grid grid-cols-2 gap-2.5">
                <div
                    title="Retorno acumulado nos últimos 12 meses"
                    className="rounded-xl border border-border/70 bg-background/45 px-3 py-2.5"
                >
                    <dt className="whitespace-nowrap text-[11px] text-muted-foreground">Retorno · 12 meses</dt>
                    <dd
                        className={cn(
                            'mt-1 inline-flex items-center gap-1.5 font-mono text-lg font-bold tracking-tight tabular-nums sm:text-xl',
                            (l.stats.return_pct ?? 0) > 0 && 'text-success',
                            (l.stats.return_pct ?? 0) < 0 && 'text-destructive',
                        )}
                    >
                        <span>{pct(l.stats.return_pct)}</span>
                        {hasReturn && ((l.stats.return_pct ?? 0) > 0
                            ? <TrendingUp className="size-3.5 shrink-0 opacity-85" />
                            : <TrendingDown className="size-3.5 shrink-0 opacity-85" />)}
                    </dd>
                </div>
                <div
                    title="Drawdown máximo: maior queda do topo ao fundo nos últimos 12 meses"
                    className="rounded-xl border border-border/70 bg-background/45 px-3 py-2.5"
                >
                    <dt className="whitespace-nowrap text-[11px] text-muted-foreground">Maior queda</dt>
                    <dd
                        className={cn(
                            'mt-1 inline-flex items-center gap-1.5 font-mono text-lg font-bold tracking-tight tabular-nums sm:text-xl',
                            hasDrawdown ? 'text-red-400 [.light_&]:text-red-600' : 'text-muted-foreground',
                        )}
                    >
                        <span>{l.stats.max_drawdown_pct == null ? '—' : pct(-l.stats.max_drawdown_pct)}</span>
                        {hasDrawdown && <TrendingDown className="size-3.5 shrink-0 opacity-85" />}
                    </dd>
                </div>
                {perLot && (
                    <div
                        title="O resultado médio de cada lote fechado: quanto maior, mais folga para slippage e custos"
                        className="col-span-2 flex items-center justify-between rounded-lg bg-muted/40 px-3 py-1.5 text-xs"
                    >
                        <dt className="text-muted-foreground">Lucro por lote</dt>
                        <dd
                            className={cn(
                                'font-mono font-medium tabular-nums',
                                (l.stats.per_lot ?? 0) > 0 && 'text-success',
                                (l.stats.per_lot ?? 0) < 0 && 'text-destructive',
                            )}
                        >
                            {l.stats.per_lot == null ? '—' : formatMoney(l.stats.per_lot, l.stats.currency)}
                        </dd>
                    </div>
                )}
            </dl>

            <div className="mt-4">
                <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="whitespace-nowrap text-[13px] font-semibold text-foreground">
                        Evolução do patrimônio
                    </span>
                    <span className="inline-flex items-center whitespace-nowrap rounded-full border border-primary/25 bg-primary/10 px-2.5 py-0.5 text-[11px] font-medium tabular-nums text-primary">
                        {l.stats.trades.toLocaleString('pt-BR')} {l.stats.trades === 1 ? 'operação' : 'operações'}
                    </span>
                </div>
                <Sparkline
                    values={l.stats.curve}
                    label={`Evolução do patrimônio de ${l.title} nos últimos 12 meses`}
                    height={60}
                    variant="area"
                    edgeLabels={['Início', 'Hoje']}
                />
            </div>

            <div className="mt-auto pt-3.5">
                <div className="flex items-end justify-between gap-3 pt-1">
                    <div className="min-w-0">
                        <p className="whitespace-nowrap text-[11px] text-muted-foreground">{priceHeading}</p>
                        <CardPrice l={l} />
                    </div>
                    {l.min_capital != null && l.min_capital > 0 && (
                        <div className="shrink-0 text-right">
                            <p className="whitespace-nowrap text-[11px] text-muted-foreground">Capital mínimo</p>
                            <p className="mt-0.5 whitespace-nowrap font-mono text-[15px] font-bold tabular-nums text-foreground">
                                {formatMoney(l.min_capital, l.currency)}
                            </p>
                        </div>
                    )}
                </div>
            </div>
        </Link>
    );
}

function ListingRow({ l, perLot = false }: { l: PublicListing; perLot?: boolean }) {
    const priceHeading = priceHeadingOf(l);
    const hasDrawdown = l.stats.max_drawdown_pct != null && l.stats.max_drawdown_pct > 0;

    return (
        <Link
            to={`/marketplace/${l.slug}`}
            className="group flex flex-col gap-4 rounded-2xl border border-border/80 bg-card p-4 transition-all duration-300 [transition-timing-function:cubic-bezier(0.22,1,0.36,1)] hover:border-primary/45 hover:shadow-md lg:flex-row lg:items-center lg:justify-between"
        >
            <div className="min-w-0 flex-1 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1.5">
                    {l.markets.map((m, idx) => (
                        <Badge key={m} variant={idx === 0 ? 'primary' : 'muted'} className="px-2 py-0.5 text-[11px] font-medium">
                            {m}
                        </Badge>
                    ))}
                    {l.stats.assets.length > 0 && (
                        <span className="ml-1 font-mono text-[11px] uppercase tracking-wider text-muted-foreground">
                            {l.stats.assets.join(' · ')}
                        </span>
                    )}
                </div>
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    <h3 className="font-spartan text-lg font-bold tracking-tight text-foreground">{l.title}</h3>
                    <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                        <span
                            className="inline-flex size-[16px] shrink-0 items-center justify-center rounded-full border border-border/80 bg-muted text-[8px] font-semibold text-foreground/90"
                            aria-hidden="true"
                        >
                            {initialsOf(l.manager.name)}
                        </span>
                        <span>Por {l.manager.name}</span>
                        <BadgeCheck className="size-3.5 shrink-0 fill-sky-500 text-card" aria-label="Trader verificado" />
                    </div>
                </div>
                {l.summary && <p className="line-clamp-1 text-xs text-muted-foreground/90">{l.summary}</p>}
            </div>

            <div className="flex flex-wrap items-center gap-5 sm:gap-6 lg:shrink-0">
                <div className="w-28 hidden xl:block">
                    <Sparkline
                        values={l.stats.curve}
                        label={`Evolução do patrimônio de ${l.title} nos últimos 12 meses`}
                        height={40}
                        variant="area"
                    />
                </div>
                <div className="min-w-[5.5rem]">
                    <p className="text-[11px] text-muted-foreground">Retorno · 12 meses</p>
                    <p className={cn('font-mono text-base font-bold tabular-nums', (l.stats.return_pct ?? 0) > 0 && 'text-success', (l.stats.return_pct ?? 0) < 0 && 'text-destructive')}>
                        {pct(l.stats.return_pct)}
                    </p>
                </div>
                <div className="min-w-[4.75rem]">
                    <p className="text-[11px] text-muted-foreground">Maior queda</p>
                    <p className={cn('font-mono text-base font-bold tabular-nums', hasDrawdown ? 'text-red-400 [.light_&]:text-red-600' : 'text-muted-foreground')}>
                        {l.stats.max_drawdown_pct == null ? '—' : pct(-l.stats.max_drawdown_pct)}
                    </p>
                </div>
                {perLot && (
                    <div className="min-w-[5.25rem]">
                        <p className="text-[11px] text-muted-foreground">Lucro/lote</p>
                        <p className={cn('font-mono text-sm font-semibold tabular-nums', (l.stats.per_lot ?? 0) > 0 && 'text-success', (l.stats.per_lot ?? 0) < 0 && 'text-destructive')}>
                            {l.stats.per_lot == null ? '—' : formatMoney(l.stats.per_lot, l.stats.currency)}
                        </p>
                    </div>
                )}
                <div className="min-w-[6.5rem]">
                    <p className="text-[11px] text-muted-foreground">{priceHeading}</p>
                    <CardPrice l={l} />
                </div>
                {l.min_capital != null && l.min_capital > 0 && (
                    <div className="min-w-[6rem]">
                        <p className="text-[11px] text-muted-foreground">Capital mínimo</p>
                        <p className="mt-0.5 font-mono text-sm font-bold tabular-nums text-foreground">
                            {formatMoney(l.min_capital, l.currency)}
                        </p>
                    </div>
                )}
                <ArrowUpRight className="ml-auto size-4 text-muted-foreground transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-foreground" />
            </div>
        </Link>
    );
}

// A filter as a crisp rounded button beside the title: the icon says what it does, the native picker opens over it,
// and it takes the primary color while it narrows the list
function PillSelect({ icon, label, active, children, ...props }: SelectHTMLAttributes<HTMLSelectElement> & { icon: ReactNode; label: string; active?: boolean }) {
    return (
        <label
            title={label}
            className={cn(
                'relative flex h-9 cursor-pointer items-center gap-2 rounded-lg border border-border/80 bg-card/80 pl-3.5 pr-8 text-sm font-medium text-foreground shadow-sm transition-colors hover:border-primary/40 focus-within:border-primary focus-within:ring-2 focus-within:ring-ring/30 [&>svg]:size-4 [&>svg]:shrink-0 [&>svg]:text-muted-foreground',
                active && 'border-primary/50 bg-primary/5 text-primary [&>svg]:text-primary',
            )}
        >
            {icon}
            <select aria-label={label} className="cursor-pointer appearance-none bg-transparent pr-0.5 outline-none [field-sizing:content]" {...props}>
                {children}
            </select>
            <ChevronDown className="pointer-events-none absolute right-3" />
        </label>
    );
}

// Horizontal sliding row: up to 3 items fill the row cleanly; 4+ items show 3 full cards + 25% of the 4th card
function Shelf({ title, count, children }: { title?: string; count: number; children: ReactNode }) {
    const row = useRef<HTMLDivElement>(null);
    const [edges, setEdges] = useState({ start: true, end: false });
    const update = () => {
        const el = row.current;
        if (el) setEdges({ start: el.scrollLeft <= 4, end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 4 });
    };
    // Again when the width changes: a rotated phone or a resized window shows more or fewer cards
    useEffect(() => {
        const el = row.current;
        if (!el) return;
        const observer = new ResizeObserver(update);
        observer.observe(el);
        return () => observer.disconnect();
    }, [count]);
    const scroll = (direction: number) => row.current?.scrollBy({ left: direction * row.current.clientWidth * 0.85, behavior: 'smooth' });
    const canScroll = !(edges.start && edges.end);

    return (
        <section className="space-y-3" aria-label={title ?? 'Portfólios para copiar'}>
            {(title || canScroll) && (
                <div className={cn('flex items-center gap-3', title ? 'justify-between' : 'justify-end')}>
                    {title && (
                        <h2 className="text-lg font-semibold">
                            {title} <span className="text-sm font-normal text-muted-foreground">{count}</span>
                        </h2>
                    )}
                    {canScroll && (
                        <div className="hidden gap-1 md:flex">
                            <Button type="button" size="icon" variant="outline" disabled={edges.start} onClick={() => scroll(-1)} aria-label={`Voltar em ${title ?? 'portfólios'}`}>
                                <ChevronLeft />
                            </Button>
                            <Button type="button" size="icon" variant="outline" disabled={edges.end} onClick={() => scroll(1)} aria-label={`Avançar em ${title ?? 'portfólios'}`}>
                                <ChevronRight />
                            </Button>
                        </div>
                    )}
                </div>
            )}
            <div
                ref={row}
                onScroll={update}
                className={cn(
                    '-mx-4 flex snap-x snap-mandatory scroll-px-4 gap-5 overflow-x-auto px-4 py-1.5 scrollbar-none lg:mx-0 lg:scroll-px-0 lg:px-0 [&>*]:shrink-0 [&>*]:snap-start [&>*]:w-[85%] sm:[&>*]:w-[62%]',
                    count <= 2 ? 'md:[&>*]:w-[calc((100%_-_1.25rem)/2)]' : 'md:[&>*]:w-[calc((100%_-_2.5rem)/2.25)]',
                    count <= 3 ? 'lg:[&>*]:w-[calc((100%_-_2.5rem)/3)]' : 'lg:[&>*]:w-[calc((100%_-_3.75rem)/3.25)]',
                )}
            >
                {children}
            </div>
        </section>
    );
}

export default function Catalog() {
    const [listings, setListings] = useState<PublicListing[] | null>(null);
    const [failed, setFailed] = useState(false);
    const [market, setMarket] = useState('');
    const [sort, setSort] = useState<Sort>('recommended');
    const [view, setView] = useState<ViewMode>('cards');
    const { user } = useAuth();

    useEffect(() => {
        api.get<PublicListing[]>('/api/marketplace')
            .then(res => setListings(res.data))
            .catch(e => { console.error(e); setFailed(true); });
    }, []);

    const shown = (listings ?? [])
        .filter(l => !market || l.markets.includes(market as PublicListing['markets'][number]))
        .sort((a, b) => SORTS[sort].key(a) - SORTS[sort].key(b));
    // Enough portfolios, in more than one market: one row per market, as in a streaming catalog. A portfolio
    // in two markets shows in both. Filtering a market goes back to the plain list
    const byMarket = MARKETS.map(m => ({ title: m as string, items: shown.filter(l => l.markets.includes(m)) })).filter(s => s.items.length > 0);
    // The result per lot only compares within an asset (a lot of WIN is not one of WDO): sorted by it, one row per
    // main asset, at any count. A portfolio goes in the row of the asset it traded the most lots of
    const assetRows = new Map<string, PublicListing[]>();
    for (const l of shown) {
        const title = l.stats.per_lot == null ? NO_TRADES : l.stats.assets[0] ?? NO_ASSET;
        assetRows.set(title, [...(assetRows.get(title) ?? []), l]);
    }
    const byAsset = [...assetRows].map(([title, items]) => ({ title, items }))
        .sort((a, b) => LAST.indexOf(a.title) - LAST.indexOf(b.title) || b.items.length - a.items.length || a.title.localeCompare(b.title));
    const shelves = sort === 'perLot'
        ? (byAsset.length > 1 ? byAsset : [])
        : !market && shown.length >= SHELF_MIN && byMarket.length > 1 ? byMarket : [];

    return (
        <div className="space-y-6 sm:space-y-8">
            {!user && <HowItWorks />}
            <div id="portfolios" className="flex scroll-mt-24 flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-3">
                    {user
                        ? <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Portfólios para copiar</h1>
                        : <h2 className="text-xl font-bold tracking-tight sm:text-2xl">Portfólios para copiar</h2>}
                    {listings !== null && (
                        <span className="inline-flex items-center rounded-full border border-border/80 bg-card/80 px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
                            {shown.length} {shown.length === 1 ? 'disponível' : 'disponíveis'}
                        </span>
                    )}
                </div>
                <div className="flex shrink-0 gap-2 sm:hidden">
                    <IconSelect icon={<Filter />} label="Mercado" active={!!market} value={market} onChange={e => setMarket(e.target.value)}>
                        <option value="">Todos os mercados</option>
                        {MARKETS.map(m => <option key={m} value={m}>{m}</option>)}
                    </IconSelect>
                    <IconSelect icon={<ArrowUpDown />} label="Ordenar" value={sort} onChange={e => setSort(e.target.value as Sort)}>
                        {(Object.keys(SORTS) as Sort[]).map(s => <option key={s} value={s}>{SORTS[s].label}</option>)}
                    </IconSelect>
                </div>
                <div className="hidden shrink-0 items-center gap-2 sm:flex">
                    <PillSelect icon={<Filter />} label="Mercado" active={!!market} value={market} onChange={e => setMarket(e.target.value)}>
                        <option value="">Todos os mercados</option>
                        {MARKETS.map(m => <option key={m} value={m}>{m}</option>)}
                    </PillSelect>
                    <PillSelect icon={<ArrowUpDown />} label="Ordenar" value={sort} onChange={e => setSort(e.target.value as Sort)}>
                        {(Object.keys(SORTS) as Sort[]).map(s => <option key={s} value={s}>{SORTS[s].label}</option>)}
                    </PillSelect>
                    <div
                        className="inline-flex h-9 items-center rounded-lg border border-border/80 bg-card/80 p-0.5 shadow-sm"
                        role="group"
                        aria-label="Modo de visualização"
                    >
                        <button
                            type="button"
                            onClick={() => setView('cards')}
                            aria-label="Visualizar em cartões"
                            aria-pressed={view === 'cards'}
                            className={cn(
                                'inline-flex size-7 items-center justify-center rounded-md transition-colors',
                                view === 'cards' ? 'bg-muted text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground',
                            )}
                        >
                            <LayoutGrid className="size-4" />
                        </button>
                        <button
                            type="button"
                            onClick={() => setView('list')}
                            aria-label="Visualizar em lista"
                            aria-pressed={view === 'list'}
                            className={cn(
                                'inline-flex size-7 items-center justify-center rounded-md transition-colors',
                                view === 'list' ? 'bg-muted text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground',
                            )}
                        >
                            <List className="size-4" />
                        </button>
                    </div>
                </div>
            </div>

            {sort === 'perLot' && (
                <p className="-mt-3 text-xs text-muted-foreground sm:-mt-5">
                    Lucro por lote comparado dentro de cada ativo: um lote de WIN não tem o tamanho de um de WDO, nem de um de EURUSD.
                </p>
            )}

            {listings === null ? (
                failed ? <p className="text-sm text-muted-foreground">Não foi possível carregar os portfólios.</p> : (
                    <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true" aria-label="Carregando os portfólios">
                        {[0, 1, 2].map(i => <Skeleton key={i} className="h-[360px] rounded-2xl" />)}
                    </div>
                )
            ) : shown.length === 0 ? (
                <div className="panel">
                    <EmptyState icon={<Store />} title="Nenhum portfólio aqui ainda" description="Volte em breve: novos portfólios estão a caminho." />
                </div>
            ) : shelves.length > 1 ? (
                <div className="space-y-8">
                    {shelves.map(shelf => (
                        view === 'list' ? (
                            <section key={shelf.title} className="space-y-3" aria-label={shelf.title}>
                                <h2 className="text-lg font-semibold">
                                    {shelf.title} <span className="text-sm font-normal text-muted-foreground">{shelf.items.length}</span>
                                </h2>
                                <div className="space-y-3">
                                    {shelf.items.map(l => <ListingRow key={l.slug} l={l} perLot={sort === 'perLot'} />)}
                                </div>
                            </section>
                        ) : (
                            <Shelf key={shelf.title} title={shelf.title} count={shelf.items.length}>
                                {shelf.items.map(l => <ListingCard key={l.slug} l={l} perLot={sort === 'perLot'} />)}
                            </Shelf>
                        )
                    ))}
                </div>
            ) : view === 'list' ? (
                <div className="space-y-3">
                    {shown.map(l => <ListingRow key={l.slug} l={l} perLot={sort === 'perLot'} />)}
                </div>
            ) : (
                <Shelf count={shown.length}>
                    {shown.map(l => <ListingCard key={l.slug} l={l} perLot={sort === 'perLot'} />)}
                </Shelf>
            )}

            {!user && <Faq />}
        </div>
    );
}
