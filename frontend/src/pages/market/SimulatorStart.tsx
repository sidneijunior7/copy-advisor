import { useEffect, useMemo, useState } from 'react';
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom';
import { ArrowRight, FlaskConical, MessageCircle, Minus, Plus, ShieldCheck } from 'lucide-react';
import api, { type Me, type PortfolioSimulation, type PublicListing, type SimulatorReplay, type SimulatorState, type SimulatorSummary } from '../../api';
import Replay from '../../components/simulator/Replay';
import { Button } from '../../components/ui/Button';
import { Field, Input } from '../../components/ui/Field';
import { useAuth } from '../../context/AuthContext';
import { cleanCpf, formatCpf, isValidCpf } from '../../lib/cpf';
import { formatMoney } from '../../lib/money';
import { formatPhone, phoneOut } from '../../lib/phone';
import { DISCLAIMER, SIMULATOR_DAYS, SIMULATOR_MAX_ACTIVE, panelHref, simulatorHref } from '../../lib/simulator';
import { track } from '../../lib/track';
import { apiError, cn } from '../../lib/utils';
import { maskCapital, parseCapital } from './checkout/format';

type Phase = 'setup' | 'guess' | 'reveal' | 'replay';

// The Ambiente de Testes begins here: the capital and the units, the thermometer of risk (a guess of the worst fall,
// then the real number), and the replay of the last month. The Conta Simulação starts when the guess is given
export default function SimulatorStart() {
    const { slug = '' } = useParams();
    const { user } = useAuth();
    const navigate = useNavigate();
    const [listing, setListing] = useState<PublicListing | null>(null);
    const [simulation, setSimulation] = useState<PortfolioSimulation | null>(null);
    const [me, setMe] = useState<Me | null>(null);
    const [mine, setMine] = useState<SimulatorSummary[] | null>(null);
    const [missing, setMissing] = useState(false);

    const [phase, setPhase] = useState<Phase>('setup');
    const [capitalText, setCapitalText] = useState('');
    const [units, setUnits] = useState<number | null>(null);
    const [cpf, setCpf] = useState('');
    const [phone, setPhone] = useState('');
    const [optIn, setOptIn] = useState(true);
    const [guess, setGuess] = useState(15);
    const [state, setState] = useState<SimulatorState | null>(null);
    const [replay, setReplay] = useState<SimulatorReplay | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    const isClient = user?.role === 'CLIENT';
    useEffect(() => {
        if (!isClient) return;
        api.get<PublicListing>(`/api/marketplace/${slug}`).then(r => setListing(r.data)).catch(() => setMissing(true));
        api.get<PortfolioSimulation>(`/api/marketplace/${slug}/simulation`).then(r => setSimulation(r.data)).catch(() => undefined);
        api.get<Me>('/me').then(r => setMe(r.data)).catch(e => console.error(e));
        api.get<SimulatorSummary[]>('/api/simulator').then(r => setMine(r.data)).catch(() => setMine([]));
    }, [slug, isClient]);

    const steps = useMemo(() => (simulation?.steps ?? []).filter(s => s.per_contract && s.quantity), [simulation]);
    const currency = simulation?.currency ?? listing?.currency ?? 'BRL';
    const capital = parseCapital(capitalText);
    // Starts at the capital the trader recommends for one unit, and follows what is typed until the client picks
    useEffect(() => {
        if (simulation && capitalText === '') setCapitalText(maskCapital(String(Math.round(listing?.min_capital ?? simulation.base_capital ?? 0))));
    }, [simulation, listing, capitalText]);
    const suggested = useMemo(() => {
        const fit = steps.filter(s => s.recommended_capital <= capital);
        return fit.length ? fit[fit.length - 1].quantity! : 1;
    }, [steps, capital]);
    const quantity = units ?? suggested;
    const unitCapital = simulation?.unit_capital ?? 0;

    if (!user) return <Navigate to={`/cadastro?next=${encodeURIComponent(simulatorHref(slug))}`} replace />;
    if (!isClient) return <Notice title="Ambiente de Testes é para contas de cliente" text="Entre com uma conta de cliente para testar." />;
    if (missing) return <Notice title="Portfólio não encontrado" text="Esse portfólio não está mais na vitrine." link={['/marketplace', 'Ver portfólios']} />;
    if (!listing || !simulation || !me || !mine) return <div className="mx-auto max-w-2xl p-6 text-sm text-muted-foreground">Carregando…</div>;

    const here = mine.find(s => s.listing.slug === slug);
    if (here && !state) return <Navigate to={panelHref(here.id)} replace />;
    const running = mine.filter(s => s.status === 'active');
    if (running.length >= SIMULATOR_MAX_ACTIVE && !state) {
        const soonest = running.reduce((a, b) => (a.ends_at < b.ends_at ? a : b));
        return <Notice title={`Você já tem ${SIMULATOR_MAX_ACTIVE} Ambientes de Testes em andamento`}
            text={`${soonest.listing.title} é o primeiro a terminar, em ${new Date(soonest.ends_at + 'Z').toLocaleDateString('pt-BR')}. Depois disso abre um lugar para começar outro.`}
            link={[panelHref(soonest.id), 'Ver os meus']} />;
    }
    if (!listing.plans.some(p => p.per_contract)) {
        return <Notice title="Este portfólio ainda não tem Ambiente de Testes" text="Você pode simular o plano e ver o resultado dos últimos meses na página dele."
            link={[`/marketplace/${slug}`, 'Ver o portfólio']} />;
    }

    const needCpf = !me.cpf;
    const needPhone = !me.phone;

    const toGuess = () => {
        if (!(capital > 0)) { setError('Digite quanto você pretende investir.'); return; }
        if (needCpf && !isValidCpf(cpf)) { setError('Informe um CPF válido.'); return; }
        if (needPhone && cleanCpf(phone).length < 10) { setError('Informe o seu WhatsApp com DDD.'); return; }
        setError(null);
        setPhase('guess');
    };

    const begin = async () => {
        setBusy(true);
        setError(null);
        try {
            const res = await api.post<SimulatorState>('/api/simulator', {
                slug, capital, quantity, dd_guess_pct: guess,
                ...(needCpf ? { cpf: cleanCpf(cpf) } : {}),
                ...(needPhone ? { phone: phoneOut(phone) } : {}),
                whatsapp_opt_in: optIn,
            });
            setState(res.data);
            track('simulator_start', { slug });
            api.get<SimulatorReplay>(`/api/marketplace/${slug}/replay`).then(r => setReplay(r.data)).catch(() => undefined);
            setPhase('reveal');
        } catch (e) {
            setError(apiError(e, 'Não foi possível começar. Tente de novo.'));
        } finally {
            setBusy(false);
        }
    };

    const finishReplay = async () => {
        if (state) await api.post(`/api/simulator/${state.id}/replay-done`).catch(() => undefined);
        navigate(panelHref(state?.id), { replace: true });
    };

    return (
        <div className="mx-auto max-w-2xl space-y-6 p-4 sm:p-6">
            <header className="space-y-2">
                <p className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-primary"><FlaskConical className="size-4" /> Ambiente de Testes</p>
                <h1 className="text-2xl font-bold tracking-tight">{listing.title}</h1>
                <p className="text-sm text-muted-foreground">
                    Uma Conta Simulação com dinheiro fictício acompanha as operações reais do portfólio por {SIMULATOR_DAYS} dias. Sem assinar, sem cartão.
                </p>
            </header>

            {phase === 'setup' && (
                <section className="space-y-5">
                    <Field label="Quanto você pretende investir?" htmlFor="sim-capital" hint={`O valor que você deixaria na corretora. Recomendado por unidade: ${formatMoney(unitCapital, currency)}.`}>
                        <div className="relative max-w-sm">
                            <span className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 font-semibold text-muted-foreground">{currency === 'USD' ? 'US$' : 'R$'}</span>
                            <Input id="sim-capital" inputMode="numeric" autoComplete="off" value={capitalText} className="h-14 pl-14 text-2xl font-bold"
                                onChange={e => { setCapitalText(maskCapital(e.target.value)); setUnits(null); setError(null); }} />
                        </div>
                    </Field>

                    <div className="space-y-2">
                        <p className="text-sm font-medium">Unidades do portfólio</p>
                        <div className="flex items-center gap-3">
                            <Button type="button" variant="outline" size="icon" aria-label="Menos uma unidade" disabled={quantity <= 1} onClick={() => setUnits(Math.max(1, quantity - 1))}><Minus /></Button>
                            <span className="min-w-16 text-center text-2xl font-bold tabular-nums">{quantity}×</span>
                            <Button type="button" variant="outline" size="icon" aria-label="Mais uma unidade" disabled={quantity >= 100} onClick={() => setUnits(Math.min(100, quantity + 1))}><Plus /></Button>
                        </div>
                        <p className="text-xs text-muted-foreground">
                            Com este capital cabem {suggested} {suggested === 1 ? 'unidade' : 'unidades'}. Cada unidade é o portfólio como o trader opera, cada estratégia no seu tamanho.
                        </p>
                    </div>

                    {(needCpf || needPhone) && (
                        <div className="space-y-4 rounded-xl border border-border bg-card p-4">
                            <p className="flex items-start gap-2 text-sm text-muted-foreground"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" />
                                Para garantir um Ambiente de Testes por pessoa e te avisar quando o robô operar.
                                O CPF não é mostrado a ninguém.</p>
                            {needCpf && (
                                <Field label="CPF" htmlFor="sim-cpf">
                                    <Input id="sim-cpf" inputMode="numeric" autoComplete="off" value={cpf} placeholder="000.000.000-00"
                                        onChange={e => { setCpf(formatCpf(e.target.value)); setError(null); }} />
                                </Field>
                            )}
                            {needPhone && (
                                <Field label="WhatsApp" htmlFor="sim-phone">
                                    <Input id="sim-phone" type="tel" inputMode="tel" autoComplete="tel" value={phone} placeholder="(11) 91234-5678"
                                        icon={<MessageCircle />} onChange={e => { setPhone(formatPhone(e.target.value)); setError(null); }} />
                                </Field>
                            )}
                            {(needPhone || !me.whatsapp_opt_in) && (
                                <label className="flex cursor-pointer items-start gap-2.5 text-sm text-muted-foreground">
                                    <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" checked={optIn} onChange={e => setOptIn(e.target.checked)} />
                                    <span>Quero receber pelo WhatsApp o aviso da primeira operação e o fechamento dos dias de operação. Posso parar respondendo SAIR.</span>
                                </label>
                            )}
                        </div>
                    )}

                    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
                    <Button size="lg" className="w-full sm:w-auto" onClick={toGuess}>Continuar <ArrowRight /></Button>
                </section>
            )}

            {phase === 'guess' && (
                <section className="space-y-5">
                    <h2 className="text-lg font-semibold">Quanto você acha que esse portfólio já caiu no pior momento?</h2>
                    <p className="text-sm text-muted-foreground">
                        Toda estratégia tem quedas. Antes de ver o número real, diga o que você espera: é assim que se aprende a lidar com elas.
                    </p>
                    <div className="space-y-2">
                        <p className="text-4xl font-bold tabular-nums">{guess}%</p>
                        <input type="range" min={0} max={100} step={1} value={guess} onChange={e => setGuess(Number(e.target.value))}
                            aria-label="Maior queda esperada, em porcentagem do capital" className="w-full accent-primary" />
                        <div className="flex justify-between text-xs text-muted-foreground"><span>0%</span><span>100%</span></div>
                        <p className="text-sm text-muted-foreground">
                            Com {formatMoney(capital, currency)}, {guess}% seriam {formatMoney(capital * guess / 100, currency)} de queda.
                        </p>
                    </div>
                    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
                    <div className="flex flex-wrap gap-2">
                        <Button variant="outline" onClick={() => { setPhase('setup'); setError(null); }}>Voltar</Button>
                        <Button size="lg" loading={busy} onClick={begin}>Ver o número real e começar <ArrowRight /></Button>
                    </div>
                </section>
            )}

            {phase === 'reveal' && state && (
                <section className="space-y-5">
                    <div className="rounded-xl border border-primary/30 bg-primary/5 p-5">
                        <p className="text-sm text-muted-foreground">Sua Conta Simulação começou com {formatMoney(state.capital, state.currency)}.</p>
                        <p className="mt-3 text-sm">Você achou que cairia <strong>{state.thermometer.guess_pct}%</strong>. No pior momento do histórico, esse capital teria caído:</p>
                        <p className="text-4xl font-bold tabular-nums text-destructive">{state.thermometer.real_pct?.toLocaleString('pt-BR')}%</p>
                        <p className="text-sm text-muted-foreground">
                            Com {formatMoney(state.capital, state.currency)}, isso são {formatMoney(state.capital * (state.thermometer.real_pct ?? 0) / 100, state.currency)}.
                            Passado não garante o futuro: pode cair mais ou menos.
                        </p>
                    </div>
                    <p className="text-sm text-muted-foreground">Agora veja como foi o último mês do portfólio, operação por operação, com o seu capital.</p>
                    <Button size="lg" onClick={() => setPhase('replay')}>Ver o replay <ArrowRight /></Button>
                    <button type="button" onClick={() => navigate(panelHref(state.id), { replace: true })} className="block text-sm text-muted-foreground underline underline-offset-4">Pular para o painel</button>
                </section>
            )}

            {phase === 'replay' && state && (
                replay
                    ? <Replay data={replay} capital={state.capital} quantity={state.quantity} onDone={finishReplay}
                        onSkip={() => navigate(panelHref(state.id), { replace: true })} />
                    : <p className="text-sm text-muted-foreground">Carregando o replay…</p>
            )}

            <p className={cn('text-xs leading-snug text-muted-foreground')}>{DISCLAIMER}</p>
        </div>
    );
}

function Notice({ title, text, link }: { title: string; text: string; link?: [string, string] }) {
    return (
        <div className="mx-auto max-w-lg space-y-3 p-8 text-center">
            <h1 className="text-xl font-bold">{title}</h1>
            <p className="text-sm text-muted-foreground">{text}</p>
            {link && <Link to={link[0]}><Button>{link[1]}</Button></Link>}
        </div>
    );
}
