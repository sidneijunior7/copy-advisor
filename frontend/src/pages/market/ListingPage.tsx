import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Store } from 'lucide-react';
import api, {
    type BacktestView, type ClientLicense, type MyLicenses, type PortfolioPerformance, type PublicFollowerStats, type PublicListing,
} from '../../api';
import EmptyState from '../../components/EmptyState';
import { Faq } from '../../components/market/HowItWorks';
import { About, Steps } from '../../components/market/product/AboutPanel';
import BacktestPanel from '../../components/market/product/BacktestPanel';
import BuyBox, { DISCLAIMER, PhoneTerms } from '../../components/market/product/BuyBox';
import FollowersPanel from '../../components/market/product/FollowersPanel';
import { Avatar, Verified } from '../../components/market/product/parts';
import PerformancePanel from '../../components/market/product/PerformancePanel';
import { Button } from '../../components/ui/Button';
import { useAuth } from '../../context/AuthContext';
import { checkoutHref } from '../../lib/checkout';
import { PERIODS } from '../../lib/labels';
import { formatMoney, periodLabel, priceLabel } from '../../lib/money';
import { track } from '../../lib/track';
import { cn } from '../../lib/utils';
import { Skeleton } from './checkout/parts';

const GRID = 'grid grid-cols-1 gap-x-8 gap-y-8 lg:grid-cols-[minmax(0,1fr)_340px] xl:gap-x-10';

function Header({ listing }: { listing: PublicListing }) {
    const assets = listing.stats.assets ?? [];
    return (
        <header>
            <div className="flex flex-wrap items-center gap-2">
                {listing.markets.map((m, i) => (
                    <span key={m} className={cn('rounded-full border px-3 py-1 text-xs font-semibold',
                        i === 0 ? 'border-primary/40 bg-primary/10 text-primary' : 'border-border bg-foreground/5')}>{m}</span>
                ))}
                {assets.length > 0 && <span className="ml-1 font-mono text-xs font-semibold text-muted-foreground">{assets.slice(0, 3).join(' · ')}</span>}
            </div>
            <h1 className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">{listing.title}</h1>
            <a href="#trader" className="mt-2 flex w-fit max-w-full items-center gap-2 text-sm text-muted-foreground transition-colors hover:text-foreground">
                <Avatar name={listing.manager.name} className="size-6 text-[10px]" />
                <span className="truncate">Por {listing.manager.name}</span>
                {listing.seller?.credential_verified && <Verified className="size-[18px]" />}
            </a>
            {listing.summary && <p className="mt-3 max-w-prose text-base text-muted-foreground">{listing.summary}</p>}
        </header>
    );
}

export default function ListingPage() {
    const { slug } = useParams();
    const [params] = useSearchParams();
    const { user } = useAuth();
    const [listing, setListing] = useState<PublicListing | null>(null);
    const [mine, setMine] = useState<ClientLicense | null>(null);
    const [missing, setMissing] = useState(false);
    const [days, setDays] = useState(365);
    const [stats, setStats] = useState<PortfolioPerformance | null>(null);
    const [followers, setFollowers] = useState<PublicFollowerStats | null>(null);
    const [backtestView, setBacktestView] = useState<BacktestView | null>(null);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        if (slug) track('listing_view', { slug });
        api.get<PublicListing>(`/api/marketplace/${slug}`)
            .then(res => setListing(res.data))
            .catch(e => { console.error(e); setMissing(true); });
    }, [slug]);

    useEffect(() => {
        if (user?.role !== 'CLIENT' || !slug) return;
        api.get<MyLicenses>('/me/licenses')
            .then(res => setMine(res.data.licenses.find(l => l.listing_slug === slug) ?? null))
            .catch(e => console.error(e));
    }, [user, slug]);

    const changeDays = (value: number) => {
        if (value === days) return;
        setLoading(true);
        setDays(value);
    };

    useEffect(() => {
        let cancelled = false;
        Promise.all([
            api.get<PortfolioPerformance>(`/api/marketplace/${slug}/performance`, { params: { days } })
                .then(res => { if (!cancelled) setStats(res.data); }),
            api.get<PublicFollowerStats>(`/api/marketplace/${slug}/followers`, { params: { days } })
                .then(res => { if (!cancelled) setFollowers(res.data); }),
            api.get<BacktestView>(`/api/marketplace/${slug}/backtest`, { params: { days } })
                .then(res => { if (!cancelled) setBacktestView(res.data); }),
        ])
            .catch(e => console.error(e))
            .finally(() => { if (!cancelled) setLoading(false); });
        return () => { cancelled = true; };
    }, [slug, days]);

    if (missing) {
        return (
            <div className="panel">
                <EmptyState icon={<Store />} title="Portfólio não encontrado" description="Ele pode ter saído do ar." />
            </div>
        );
    }
    if (!listing) {
        return (
            <div className={cn(GRID, 'mx-auto max-w-6xl')} aria-busy="true" aria-label="Carregando o portfólio">
                <div className="space-y-4">
                    <Skeleton className="h-6 w-32" /><Skeleton className="h-10 w-2/3" /><Skeleton className="h-5 w-1/2" /><Skeleton className="h-96 rounded-2xl" />
                </div>
                <Skeleton className="h-96 rounded-2xl" />
            </div>
        );
    }
    const href = checkoutHref(listing.slug, params.get('codigo')?.trim() ?? '');
    const periodName = PERIODS.find(p => p.days === days)?.label.toLowerCase();
    const copiers = followers?.enough && followers.followers
        ? `${followers.followers.toLocaleString('pt-BR')} ${followers.followers === 1 ? 'conta copiou' : 'contas copiaram'}${periodName ? ` (${periodName})` : ''}`
        : null;

    const isClient = user?.role === 'CLIENT';
    return (
        <div className={cn('mx-auto max-w-6xl space-y-5', isClient ? 'pb-52 md:pb-36 lg:pb-0' : 'pb-36 lg:pb-0')}>
            <Link to="/marketplace" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
                <ArrowLeft className="size-4" /> Portfólios
            </Link>

            {/* On a phone: what it is and how it did, then the rest; the price is in the bar at the bottom. From lg up the
                price box starts level with the chart's card and follows along */}
            <div className={cn(GRID, 'lg:grid-rows-[auto_auto_1fr]')}>
                <div className="min-w-0 lg:col-span-2"><Header listing={listing} /></div>
                <div className="min-w-0 lg:col-start-1">
                    <PerformancePanel listing={listing} stats={stats} days={days} onDays={changeDays} loading={loading} />
                </div>
                <aside className="hidden min-w-0 lg:col-start-2 lg:row-span-2 lg:row-start-2 lg:block">
                    <div id="assinar" className="scroll-mt-24 lg:sticky lg:top-24">
                        <BuyBox listing={listing} copiers={copiers} mine={mine} />
                    </div>
                </aside>
                <div className="min-w-0 space-y-10 lg:col-start-1">
                    <About listing={listing} />
                    <Steps listing={listing} />
                    <div className="lg:hidden"><PhoneTerms listing={listing} copiers={copiers} mine={mine} /></div>
                    {backtestView?.available && <BacktestPanel view={backtestView} />}
                    {followers && <FollowersPanel stats={followers} />}
                    {!user && <Faq cta={<><Link to={href} className="font-medium text-primary underline-offset-4 hover:underline">Simule o seu plano</Link> antes de criar a conta.</>} />}
                </div>
            </div>

            {/* The phone's price box: the price and the button, the capital and the warning */}
            <div className={cn(
                'fixed inset-x-0 z-30 !mt-0 border-t border-border bg-card/95 px-4 pb-3 pt-3 backdrop-blur lg:hidden',
                isClient ? 'bottom-[calc(3.75rem+env(safe-area-inset-bottom))] md:bottom-0' : 'bottom-0',
            )}>
                <div className="mx-auto max-w-6xl space-y-2">
                    <div className="flex items-center justify-between gap-3">
                        {mine ? (
                            <>
                                <p className="min-w-0 text-sm font-semibold leading-tight">Você já copia este portfólio</p>
                                <Link to={`/client/licenses/${mine.id}`} className="shrink-0"><Button>Ver minha cópia <ArrowRight /></Button></Link>
                            </>
                        ) : (
                            <>
                                <p className="min-w-0 leading-tight">
                                    {listing.price ? (
                                        <>
                                            <span className="block text-xs text-muted-foreground">{listing.plans?.some(p => p.per_contract) || (listing.plans?.length ?? 0) > 1 ? 'A partir de' : 'Assinatura'}</span>
                                            <span className="text-lg font-bold tabular-nums">{formatMoney(listing.price, listing.currency)}</span>
                                            <span className="text-xs text-muted-foreground"> / {periodLabel(listing.default_days)}</span>
                                        </>
                                    ) : <span className="text-sm font-semibold">{priceLabel(listing)}</span>}
                                </p>
                                <Link to={href} className="shrink-0"><Button>{params.get('codigo') && listing.has_promo ? 'Ativar com o código' : 'Simular meu plano'} <ArrowRight /></Button></Link>
                            </>
                        )}
                    </div>
                    <p className="text-[11px] leading-snug text-muted-foreground">
                        {!mine && listing.min_capital != null && <><strong className="font-semibold text-foreground">Capital recomendado: {formatMoney(listing.min_capital, listing.currency)}.</strong>{' '}</>}
                        {DISCLAIMER}
                    </p>
                </div>
            </div>
        </div>
    );
}
