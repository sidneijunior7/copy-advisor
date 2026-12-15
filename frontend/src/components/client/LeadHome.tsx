import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, ChevronRight, GraduationCap, HelpCircle, Landmark, Play, ShieldCheck, Store, Ticket, ToggleRight, TrendingDown } from 'lucide-react';
import { toast } from 'sonner';
import api, { type ClientLicense, type EduLesson, type EduModule, type Me, type MyEducation, type PublicListing } from '../../api';
import Poster from '../education/Poster';
import Sparkline from '../charts/Sparkline';
import { EmailReminder } from './MySubscriptions';
import SimulatorBanner from '../simulator/SimulatorBanner';
import SlideRow from '../SlideRow';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Input } from '../ui/Field';
import { priceLabel } from '../../lib/money';
import { track } from '../../lib/track';
import { apiError, cn } from '../../lib/utils';

// The first screen of someone who signed up to look around: no copy yet. Three ways in (the lessons, the
// portfolios, the questions), the lessons to start with, the portfolios on show, why the money is safe, and the
// access code last, for who bought outside the site

const done = (m: EduModule) => m.lessons.filter(l => l.completed).length;
const nextIn = (m: EduModule): EduLesson | undefined => m.lessons.find(l => !l.completed) ?? m.lessons[0];
const shortcut = (target: string) => () => track('lead_shortcut', { target });

export default function LeadHome({ highlights, onClaimed }: { highlights: PublicListing[]; onClaimed: () => void }) {
    const [edu, setEdu] = useState<MyEducation | null>(null);
    const [name, setName] = useState<string | null>(null);

    useEffect(() => {
        api.get<MyEducation>('/me/education').then(res => setEdu(res.data)).catch(e => console.error(e));
        api.get<Me>('/me').then(res => setName(res.data.name?.trim().split(/\s+/)[0] || null)).catch(e => console.error(e));
    }, []);

    // The module to start with: the first one (Trademetric's come first) with a lesson still to watch
    const modules = (edu?.modules ?? []).filter(m => m.lessons.length > 0);
    const featured = modules.find(m => done(m) < m.lessons.length) ?? modules[0];
    const next = featured && nextIn(featured);
    const watched = featured ? done(featured) : 0;
    const total = featured?.lessons.length ?? 0;
    const lessonCta = !next ? null : watched === 0 ? 'Assistir à primeira aula' : watched === total ? 'Rever as aulas' : `Continuar: aula ${featured!.lessons.indexOf(next) + 1}`;

    return (
        <div className="space-y-8 animate-fade-in">
            {/* Who they are and the two ways in */}
            <section className="relative overflow-hidden rounded-2xl border border-primary/30 bg-gradient-to-br from-primary/10 via-card to-card p-6 shadow-card sm:p-8">
                <div className="max-w-2xl space-y-3">
                    <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
                        {name ? `Olá, ${name}! ` : ''}Conheça o copy trade sem compromisso
                    </h1>
                    <p className="text-sm leading-relaxed text-muted-foreground sm:text-base">
                        Assista às aulas, compare os portfólios e simule com o seu capital. Você só paga quando decidir copiar,
                        e o seu dinheiro continua na sua corretora.
                    </p>
                    <div className="flex flex-col gap-3 pt-2 sm:flex-row">
                        {next && lessonCta && (
                            <Link to={`/client/education/${next.id}`} onClick={shortcut('hero_lesson')} className="w-full sm:w-auto">
                                <Button size="lg" className="w-full shadow-lg shadow-primary/20">
                                    <Play className="size-4 fill-current" /> {lessonCta}
                                </Button>
                            </Link>
                        )}
                        <Link to="/marketplace" onClick={shortcut('hero_portfolios')} className="w-full sm:w-auto">
                            <Button size="lg" variant={next ? 'outline' : 'default'} className="w-full">
                                <Store className="size-4" /> Ver portfólios
                            </Button>
                        </Link>
                    </div>
                </div>
            </section>

            <EmailReminder />
            <SimulatorBanner />

            {/* The way, in three steps, each one a shortcut */}
            <section className="space-y-3">
                <div className="space-y-1">
                    <h2 className="text-xl font-bold tracking-tight">Comece por aqui</h2>
                    <p className="text-sm text-muted-foreground">
                        Você só precisa de uma conta MetaTrader 5 em uma corretora (como XP, Clear, Rico, Genial ou outra). Ainda não tem? Explicamos nas aulas.
                    </p>
                </div>
                <ol className="grid gap-3 md:grid-cols-3">
                    <Step n={1} to={next ? `/client/education/${next.id}` : '/client/education'} target="step_lessons"
                        icon={<GraduationCap />} title="Entenda como funciona" done={total > 0 && watched === total}
                        text="O que é copy trade, onde fica o seu dinheiro e como ler o resultado de um portfólio."
                        footer={total > 0 ? <Progress done={watched} total={total} /> : null} />
                    <Step n={2} to="/marketplace" target="step_portfolios" icon={<Store />} title="Compare e teste grátis"
                        text="Veja o resultado real e a maior queda de cada portfólio e teste por 30 dias, com dinheiro fictício e operações reais." />
                    <Step n={3} to="/client/education?aba=duvidas" target="step_faq" icon={<HelpCircle />} title="Tire suas dúvidas"
                        text="Precisa de conta na corretora? Pode pausar ou cancelar quando quiser? Veja as respostas diretas." />
                </ol>
            </section>

            {/* The lessons to start with */}
            {featured && (
                <section className="space-y-3">
                    <div className="flex items-end justify-between gap-3">
                        <div>
                            <h2 className="text-xl font-bold tracking-tight">{featured.title}</h2>
                            <p className="text-xs text-muted-foreground">{total} {total === 1 ? 'aula' : 'aulas'}{watched > 0 ? ` · ${watched} assistidas` : ''}</p>
                        </div>
                        <Link to="/client/education" onClick={shortcut('all_lessons')} className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-primary hover:underline">
                            Todas as aulas <ArrowRight className="size-4" />
                        </Link>
                    </div>
                    <div className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-1 scrollbar-none sm:mx-0 sm:grid sm:grid-cols-3 sm:px-0 lg:grid-cols-4">
                        {featured.lessons.slice(0, 4).map((l, i) => (
                            <Link key={l.id} to={`/client/education/${l.id}`} onClick={shortcut('lesson_card')}
                                className="group w-[62%] shrink-0 snap-start space-y-2 sm:w-auto">
                                <Poster src={l.thumbnail} seed={featured.id} number={i + 1}>
                                    {l.completed && <CheckCircle2 className="absolute right-2 top-2 size-5 fill-primary text-primary-foreground" aria-label="Assistida" />}
                                    {l.id === next?.id && !l.completed && (
                                        <span className="absolute inset-0 flex items-center justify-center bg-black/20">
                                            <span className="flex size-10 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-lg">
                                                <Play className="size-4 fill-current" />
                                            </span>
                                        </span>
                                    )}
                                </Poster>
                                <p className="line-clamp-2 text-sm font-medium leading-snug group-hover:text-primary">{i + 1}. {l.title}</p>
                            </Link>
                        ))}
                    </div>
                </section>
            )}

            {/* The portfolios on show */}
            {highlights.length > 0 && (
                <section className="space-y-3">
                    <div className="flex items-end justify-between gap-3">
                        <div>
                            <h2 className="text-xl font-bold tracking-tight">Portfólios disponíveis</h2>
                            <p className="text-xs text-muted-foreground">O resultado real dos últimos 12 meses</p>
                        </div>
                        <Link to="/marketplace" onClick={shortcut('all_portfolios')} className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-primary hover:underline">
                            Ver todos <ArrowRight className="size-4" />
                        </Link>
                    </div>
                    <SlideRow wide className="md:grid-cols-2 md:gap-4 lg:grid-cols-4">
                        {highlights.map(l => (
                            <Link key={l.slug} to={`/marketplace/${l.slug}`} onClick={shortcut('portfolio_card')}
                                className="panel group flex flex-col p-5 transition-all hover:border-primary/50 hover:shadow-glow">
                                <div className="flex flex-wrap gap-1">
                                    {l.markets.slice(0, 2).map(m => <Badge key={m} variant="primary" className="text-[10px]">{m}</Badge>)}
                                </div>
                                <h3 className="mt-3 line-clamp-1 text-base font-semibold leading-tight">{l.title}</h3>
                                <p className="text-xs text-muted-foreground">por {l.manager.name}</p>
                                <div className="my-3 space-y-2 border-y border-border py-2 text-xs">
                                    <div className="flex justify-between">
                                        <span className="text-muted-foreground">Retorno 12m</span>
                                        <span className={cn('font-semibold', (l.stats.return_pct ?? 0) >= 0 ? 'text-success' : 'text-destructive')}>
                                            {(l.stats.return_pct ?? 0) > 0 ? '+' : ''}{l.stats.return_pct?.toFixed(1) ?? '—'}%
                                        </span>
                                    </div>
                                    <div className="flex justify-between">
                                        <span className="text-muted-foreground">Maior queda</span>
                                        <span className="font-semibold">{l.stats.max_drawdown_pct ? `-${l.stats.max_drawdown_pct.toFixed(1)}%` : '—'}</span>
                                    </div>
                                </div>
                                <Sparkline values={l.stats.curve} label={`Resultado de ${l.title}`} height={36} />
                                <div className="mt-auto flex items-center justify-between pt-3 text-xs">
                                    <span className="font-medium">{priceLabel(l)}</span>
                                    <span className="inline-flex items-center gap-0.5 font-semibold text-primary transition-transform group-hover:translate-x-0.5">
                                        Simular <ChevronRight className="size-3.5" />
                                    </span>
                                </div>
                            </Link>
                        ))}
                    </SlideRow>
                    <p className="text-xs text-muted-foreground">Resultados passados não garantem resultados futuros. Toda estratégia tem períodos de perda.</p>
                </section>
            )}

            {/* The fear number one, answered */}
            <section className="grid gap-3 md:grid-cols-3">
                <Fact icon={<Landmark />} title="O dinheiro fica na sua corretora">
                    O Mirror só envia as ordens para a sua conta MT5. Ninguém aqui consegue sacar ou movimentar o seu saldo.
                </Fact>
                <Fact icon={<ToggleRight />} title="Você no controle">
                    Escolha o tamanho das operações, pause a cópia a qualquer momento e cancele a assinatura quando quiser.
                </Fact>
                <Fact icon={<TrendingDown />} title="Risco às claras">
                    Cada portfólio mostra a maior queda que já teve. Veja antes de assinar e use só o capital que você aceita arriscar.
                </Fact>
            </section>

            <ClaimCode onClaimed={onClaimed} />
        </div>
    );
}

function Step({ n, to, target, icon, title, text, done, footer }: {
    n: number; to: string; target: string; icon: React.ReactNode; title: string; text: string; done?: boolean; footer?: React.ReactNode;
}) {
    return (
        <li>
            <Link to={to} onClick={shortcut(target)}
                className="panel group flex h-full flex-col gap-3 p-5 transition-all hover:border-primary/50 hover:shadow-glow">
                <div className="flex items-center gap-3">
                    <span className={cn('flex size-9 shrink-0 items-center justify-center rounded-full text-sm font-bold',
                        done ? 'bg-success/15 text-success' : 'bg-primary/10 text-primary')}>
                        {done ? <CheckCircle2 className="size-5" /> : n}
                    </span>
                    <span className="text-primary [&>svg]:size-5" aria-hidden="true">{icon}</span>
                    <ChevronRight className="ml-auto size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-primary" />
                </div>
                <div className="space-y-1">
                    <h3 className="font-semibold leading-tight">{title}</h3>
                    <p className="text-sm leading-relaxed text-muted-foreground">{text}</p>
                </div>
                {footer && <div className="mt-auto">{footer}</div>}
            </Link>
        </li>
    );
}

function Progress({ done, total }: { done: number; total: number }) {
    const pct = total ? Math.round((done / total) * 100) : 0;
    return (
        <div className="space-y-1">
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}
                aria-label={`${done} de ${total} aulas assistidas`}>
                <div className="h-full rounded-full bg-primary transition-all duration-500" style={{ width: `${pct}%` }} />
            </div>
            <p className="text-xs text-muted-foreground">{done} de {total} aulas assistidas</p>
        </div>
    );
}

function Fact({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
    return (
        <div className="flex gap-3 rounded-xl border border-border bg-card/50 p-4">
            <span className="mt-0.5 text-success [&>svg]:size-5" aria-hidden="true">{icon}</span>
            <div className="space-y-1">
                <h3 className="text-sm font-semibold">{title}</h3>
                <p className="text-xs leading-relaxed text-muted-foreground">{children}</p>
            </div>
        </div>
    );
}

// For who bought outside the site: closed by default, it is not the way in for most
function ClaimCode({ onClaimed }: { onClaimed: () => void }) {
    const [code, setCode] = useState('');
    const [claiming, setClaiming] = useState(false);

    const claim = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!code.trim() || claiming) return;
        setClaiming(true);
        try {
            const res = await api.post<ClientLicense>('/me/licenses/claim', { code: code.trim() });
            toast.success(`Portfólio ${res.data.portfolio.name ?? ''} ativado!`, {
                description: `Conta MT5 ${res.data.mt5_login ?? 'conectada'}.`,
            });
            setCode('');
            onClaimed();
        } catch (err) {
            toast.error(apiError(err, 'Código inválido ou expirado.'));
        } finally {
            setClaiming(false);
        }
    };

    return (
        <details className="group rounded-xl border border-border bg-card/50">
            <summary className="flex cursor-pointer list-none items-center gap-2 p-4 text-sm font-medium [&::-webkit-details-marker]:hidden">
                <Ticket className="size-4 text-muted-foreground" /> Recebeu um código de acesso?
                <ChevronRight className="ml-auto size-4 text-muted-foreground transition-transform group-open:rotate-90" />
            </summary>
            <form onSubmit={claim} className="flex flex-col gap-3 border-t border-border p-4 sm:flex-row sm:items-start" noValidate>
                <p className="text-xs text-muted-foreground sm:hidden">Se você assinou fora do site, informe o código que recebeu.</p>
                <Input value={code} onChange={e => setCode(e.target.value.toUpperCase())} placeholder="Ex.: ABCD-EFGH-JKLM"
                    className="flex-1 font-mono uppercase tracking-wider" autoComplete="off" aria-label="Código de acesso" />
                <Button type="submit" loading={claiming} disabled={!code.trim()}>
                    {!claiming && <ShieldCheck />} Ativar
                </Button>
            </form>
        </details>
    );
}
