import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Cloud, FlaskConical, Lock, Ticket, Users, Wallet } from 'lucide-react';
import type { ClientLicense, PublicListing } from '../../../api';
import { useAuth } from '../../../context/AuthContext';
import { formatMoney, hostingPriceLabel, periodLabel, priceLabel } from '../../../lib/money';
import { checkoutHref } from '../../../lib/checkout';
import { SIMULATOR_DAYS, simulatorHref } from '../../../lib/simulator';
import { Button } from '../../ui/Button';
import { Input } from '../../ui/Field';
import SellerInfo from '../SellerInfo';

// A launch code typed here goes to the checkout, which makes the account and asks about the risk before using it
function CodeEntry({ slug }: { slug: string }) {
    const navigate = useNavigate();
    const [code, setCode] = useState('');
    const go = (e: FormEvent) => {
        e.preventDefault();
        if (code.trim()) navigate(checkoutHref(slug, code.trim()));
    };
    return (
        <form onSubmit={go} className="space-y-2 rounded-lg border border-primary/30 bg-primary/5 p-3" noValidate>
            <label htmlFor="promo-code" className="flex items-center gap-2 text-sm font-medium"><Ticket className="size-4 text-primary" /> Código de lançamento</label>
            <div className="flex gap-2">
                <Input id="promo-code" value={code} onChange={e => setCode(e.target.value)} placeholder="Digite o código"
                    className="font-mono uppercase" autoComplete="off" />
                <Button variant="outline" disabled={!code.trim()}>Usar</Button>
            </div>
            <p className="text-xs text-muted-foreground">Grátis por tempo limitado, sem cartão. Os dias começam quando você conecta sua conta MT5.</p>
        </form>
    );
}

function PromoEntry({ listing }: { listing: PublicListing }) {
    const [open, setOpen] = useState(false);
    if (!listing.has_promo) return null;
    return open
        ? <CodeEntry slug={listing.slug} />
        : <Button variant="ghost" className="w-full" onClick={() => setOpen(true)}><Ticket /> Tenho um código de lançamento</Button>;
}

function Subscribe({ listing, mine }: { listing: PublicListing; mine: ClientLicense | null }) {
    const { user } = useAuth();
    const [params] = useSearchParams();
    const urlCode = params.get('codigo')?.trim() ?? ''; // From a campaign's link
    const href = checkoutHref(listing.slug, urlCode);

    if (user && user.role !== 'CLIENT') {
        return <p className="text-sm text-muted-foreground">Entre com uma conta de cliente para assinar.</p>;
    }
    if (mine) {
        return (
            <div className="space-y-2">
                <p className="flex items-start gap-2 text-sm"><CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" />
                    Você já tem este portfólio{mine.mt5_login != null ? ` na conta ${mine.mt5_login}` : ''}.</p>
                <Link to={`/client/licenses/${mine.id}`} className="block"><Button size="lg" className="w-full">Ver minha cópia <ArrowRight /></Button></Link>
                <Link to={href} className="block"><Button variant="ghost" className="w-full">Assinar para outra conta MT5</Button></Link>
            </div>
        );
    }
    if (urlCode && listing.has_promo) {
        return (
            <div className="space-y-2.5">
                <p className="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-sm">
                    <Ticket className="mt-0.5 size-4 shrink-0 text-primary" />
                    <span>Você tem o código <strong className="font-mono">{urlCode.toUpperCase()}</strong>: copie grátis, sem cartão.</span>
                </p>
                <Link to={href} className="block"><Button size="lg" className="w-full">Ativar com o código <ArrowRight /></Button></Link>
                <p className="text-center text-xs text-muted-foreground">Leva 1 minuto: seu email, uma senha e o CPF.</p>
            </div>
        );
    }
    return (
        <div className="space-y-2">
            <Link to={href} className="block"><Button size="lg" className="w-full">Simular meu plano <ArrowRight /></Button></Link>
            <p className="text-center text-xs text-muted-foreground">Faça sua simulação antes de criar sua conta.</p>
            {listing.plans?.some(p => p.per_contract) && (
                <Link to={simulatorHref(listing.slug)} className="block">
                    <Button variant="outline" className="w-full"><FlaskConical /> Testar grátis por {SIMULATOR_DAYS} dias</Button>
                </Link>
            )}
            <PromoEntry listing={listing} />
        </div>
    );
}

function Price({ listing }: { listing: PublicListing }) {
    if (!listing.price) return <p className="text-2xl font-bold">{priceLabel(listing)}</p>;
    const perUnit = listing.plans?.some(p => p.per_contract);
    const from = perUnit || (listing.plans?.length ?? 0) > 1;
    return (
        <div>
            {from && <p className="text-xs text-muted-foreground">A partir de</p>}
            <p className="flex items-baseline gap-1.5">
                <span className="text-3xl font-bold tracking-tight tabular-nums">{formatMoney(listing.price, listing.currency)}</span>
                <span className="text-sm text-muted-foreground">/ {periodLabel(listing.default_days)}</span>
            </p>
            {perUnit && <p className="mt-0.5 text-xs text-muted-foreground">por unidade do portfólio</p>}
        </div>
    );
}

// What the subscription takes: the capital, how it copies, how it is paid
function Facts({ listing, copiers, withCapital = true, className }: { listing: PublicListing; copiers: string | null; withCapital?: boolean; className?: string }) {
    const cloud = listing.hosting_allowed && listing.hosting_room;
    return (
        <ul className={`space-y-2.5 text-sm [&_svg]:mt-0.5 [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-primary ${className ?? ''}`}>
                {withCapital && listing.min_capital != null && (
                    <li className="flex items-start gap-2.5"><Wallet />
                        <span>Capital recomendado: <strong className="font-semibold">{formatMoney(listing.min_capital, listing.currency)}</strong></span></li>
                )}
                <li className="flex items-start gap-2.5"><Cloud />
                    <span>
                        {cloud ? 'Copia na nuvem ou no seu computador' : 'Copia com o EA no seu computador'}
                        {listing.hosting_price && (
                            <span className="mt-0.5 block text-xs text-muted-foreground">
                                A nuvem é um serviço opcional da Trademetric: + {hostingPriceLabel(listing.hosting_price)}, contratado e cobrado
                                à parte depois que você assinar e conectar a conta.
                            </span>
                        )}
                    </span>
                </li>
                {listing.pay_online && (
                    <li className="flex items-start gap-2.5"><Lock /><span>Pagamento seguro pela Stripe. Cancele quando quiser, sem multa.</span></li>
                )}
                {copiers && <li className="flex items-start gap-2.5"><Users /><span>{copiers}</span></li>}
        </ul>
    );
}

export const DISCLAIMER = 'Resultados passados não garantem resultados futuros. Operar envolve risco de perda.';

// Everything the purchase needs, and nothing else: the price, the button, what it takes, and who sells it
export default function BuyBox({ listing, copiers, mine }: { listing: PublicListing; copiers: string | null; mine: ClientLicense | null }) {
    return (
        <div className="catalog-card space-y-5 rounded-2xl p-5 sm:p-6">
            <Price listing={listing} />
            <Subscribe listing={listing} mine={mine} />
            <Facts listing={listing} copiers={copiers} className="border-t border-[hsl(var(--catalog-line))] pt-5" />
            <div className="space-y-3 border-t border-[hsl(var(--catalog-line))] pt-5">
                <SellerInfo seller={listing.seller} fallbackName={listing.manager.name} />
                <p className="text-xs text-muted-foreground">{DISCLAIMER}</p>
            </div>
        </div>
    );
}

// On a phone there is no price box: the price, the capital and the warning ride in the bar at the bottom. What is
// left of the box (how it copies, how it is paid, the launch code, who sells it) sits here, in the page
export function PhoneTerms({ listing, copiers, mine }: { listing: PublicListing; copiers: string | null; mine: ClientLicense | null }) {
    const { user } = useAuth();
    const [params] = useSearchParams();
    const canCode = !mine && (!user || user.role === 'CLIENT') && !params.get('codigo')?.trim();
    return (
        <section aria-label="Condições da assinatura" className="space-y-5">
            <h2 className="text-lg font-semibold tracking-tight">Condições</h2>
            <Facts listing={listing} copiers={copiers} withCapital={false} />
            {canCode && <PromoEntry listing={listing} />}
            <SellerInfo seller={listing.seller} fallbackName={listing.manager.name} className="border-t border-border pt-5" />
        </section>
    );
}
