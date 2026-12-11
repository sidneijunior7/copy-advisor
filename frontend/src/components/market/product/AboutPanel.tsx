import { useEffect, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import type { PublicListing } from '../../../api';
import { AuthorLinks } from '../../AboutAuthor';
import { Avatar, Section, Verified } from './parts';

// The trader behind it, folded: the name and a photo (their initials) to open the presentation. The byline's link
// to #trader opens it too
function Manager({ listing }: { listing: PublicListing }) {
    const { manager } = listing;
    const [open, setOpen] = useState(false);
    useEffect(() => {
        const reveal = () => { if (window.location.hash === '#trader') setOpen(true); };
        const onClick = (e: MouseEvent) => { if ((e.target as Element).closest('a[href="#trader"]')) setOpen(true); };
        reveal();
        window.addEventListener('hashchange', reveal);
        document.addEventListener('click', onClick);
        return () => { window.removeEventListener('hashchange', reveal); document.removeEventListener('click', onClick); };
    }, []);
    return (
        <div id="trader" className="scroll-mt-24 rounded-xl border border-border">
            <button
                type="button"
                aria-expanded={open}
                aria-controls="trader-about"
                onClick={() => setOpen(o => !o)}
                className="flex w-full items-center gap-3 rounded-xl p-4 text-left transition-colors hover:bg-foreground/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
                <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5 font-semibold leading-tight">
                        <span>{manager.name}</span>
                        {listing.seller?.credential_verified && <Verified className="size-4" />}
                    </span>
                    <span className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                        Clique para saber mais do gestor
                        <ChevronDown className={`size-3.5 transition-transform ${open ? 'rotate-180' : ''}`} />
                    </span>
                </span>
                <Avatar name={manager.name} className="size-11 text-sm" />
            </button>
            {open && (
                <div id="trader-about" className="space-y-3 border-t border-border p-4">
                    {manager.bio
                        ? <p className="max-w-prose whitespace-pre-line text-sm leading-relaxed text-muted-foreground">{manager.bio}</p>
                        : <p className="text-sm text-muted-foreground">O trader ainda não escreveu uma apresentação.</p>}
                    <AuthorLinks manager={manager} />
                </div>
            )}
        </div>
    );
}

// What the portfolio is and who runs it
export function About({ listing }: { listing: PublicListing }) {
    const { description, strategies } = listing;
    return (
        <Section id="sobre" title="Sobre o portfólio">
            {description && <p className="max-w-prose whitespace-pre-line text-sm leading-relaxed text-muted-foreground sm:text-base">{description}</p>}
            {strategies.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                    <span className="mr-1 text-sm font-medium">{strategies.length} {strategies.length === 1 ? 'estratégia' : 'estratégias'}</span>
                    {[...strategies].sort((a, b) => a.localeCompare(b, 'pt-BR', { numeric: true })).map(name => (
                        <span key={name} className="rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground">{name}</span>
                    ))}
                </div>
            )}
            <Manager listing={listing} />
        </Section>
    );
}

// For someone who never copied anyone: three steps, a line each
export function Steps({ listing }: { listing: PublicListing }) {
    const cloud = listing.hosting_allowed && listing.hosting_room;
    const steps = [
        { title: 'Assine', text: 'Simule o seu plano e escolha quanto quer copiar.' },
        { title: 'Conecte sua conta MT5', text: cloud ? 'Na nossa nuvem, sem instalar nada, ou no seu computador.' : 'Instale o EA no MetaTrader 5 do seu computador.' },
        { title: 'Copie automaticamente', text: 'Cada ordem do trader se repete na sua conta. O dinheiro fica na sua corretora.' },
    ];
    return (
        <Section title="Como funciona">
            <ol className="grid gap-5 sm:grid-cols-3">
                {steps.map((s, i) => (
                    <li key={s.title} className="flex gap-3 sm:flex-col">
                        <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-primary/15 text-xs font-bold text-primary">{i + 1}</span>
                        <div>
                            <p className="text-sm font-semibold">{s.title}</p>
                            <p className="mt-1 text-sm text-muted-foreground">{s.text}</p>
                        </div>
                    </li>
                ))}
            </ol>
        </Section>
    );
}
