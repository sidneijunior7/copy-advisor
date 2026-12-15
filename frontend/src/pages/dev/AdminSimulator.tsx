import { useEffect, useState } from 'react';
import { BadgeCheck, FlaskConical, MessageCircle, Target, Users } from 'lucide-react';
import { Link } from 'react-router-dom';
import api, { type AdminSimulations } from '../../api';
import Card from '../../components/Card';
import EmptyState from '../../components/EmptyState';
import KPICard from '../../components/KPICard';
import PageHeader from '../../components/PageHeader';
import SlideRow from '../../components/SlideRow';
import { Badge } from '../../components/ui/Badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../../components/ui/Table';
import { formatMoney } from '../../lib/money';
import { formatDateTime } from '../../lib/utils';

const POLL_MS = 60_000;
const pct = (v: number | null | undefined) => (v == null ? '—' : `${v.toLocaleString('pt-BR')}%`);
const num = (v: number) => v.toLocaleString('pt-BR');

// The Ambiente de Testes across the platform: how many start, how far they go and who buys afterwards
export default function AdminSimulator() {
    const [data, setData] = useState<AdminSimulations | null>(null);
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        const load = () => api.get<AdminSimulations>('/admin/simulations')
            .then(res => { setData(res.data); setFailed(false); })
            .catch(e => { console.error(e); setFailed(true); });
        load();
        const timer = window.setInterval(load, POLL_MS);
        return () => window.clearInterval(timer);
    }, []);

    const t = data?.totals;
    const widest = Math.max(1, ...(data?.funnel.map(f => f.count) ?? [1]));

    return (
        <div className="space-y-6">
            <PageHeader title="Ambiente de Testes" description="A Conta Simulação: quem começa, até onde vai e quem assina depois."
                icon={<FlaskConical />} />

            {data === null && <p className="text-sm text-muted-foreground">{failed ? 'Não foi possível carregar.' : 'Carregando...'}</p>}

            {data && t && (
                <>
                    <SlideRow className="md:grid-cols-2 md:gap-4 lg:grid-cols-4">
                        <KPICard label="Simulações" value={num(t.started)} subValue={`${num(t.started_7d)} nos últimos 7 dias · ${num(t.started_30d)} em 30`}
                            icon={<FlaskConical />} />
                        <KPICard label="Em andamento" value={num(t.active)} subValue={`${num(t.finished)} terminadas · ${num(t.clients)} clientes`}
                            icon={<Users />} />
                        <KPICard label="Assinaram o portfólio" value={num(t.converted)}
                            subValue={`${pct(t.conversion_pct)} de quem começou · ${pct(t.finished_conversion_pct)} de quem terminou`}
                            icon={<BadgeCheck />} />
                        <KPICard label="Aceitaram WhatsApp" value={`${num(data.whatsapp.opted_in)} de ${num(data.whatsapp.clients)}`}
                            subValue={pct(data.whatsapp.clients ? Math.round(data.whatsapp.opted_in / data.whatsapp.clients * 1000) / 10 : null)}
                            icon={<MessageCircle />} />
                    </SlideRow>

                    <Card title="Funil" description={`Do começo à assinatura, sobre quem começou. A simulação dura ${data.days} dias.`} icon={<FlaskConical />}>
                        {t.started === 0 ? <EmptyState icon={<FlaskConical />} title="Ninguém começou ainda" /> : (
                            <ul className="space-y-3">
                                {data.funnel.map(f => (
                                    <li key={f.code}>
                                        <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
                                            <span>{f.label}</span>
                                            <span className="tabular-nums"><strong>{num(f.count)}</strong> <span className="text-muted-foreground">· {pct(f.pct)}</span></span>
                                        </div>
                                        <div className="h-2 overflow-hidden rounded-full bg-muted">
                                            <div className="h-full rounded-full bg-primary" style={{ width: `${f.count / widest * 100}%` }} />
                                        </div>
                                    </li>
                                ))}
                            </ul>
                        )}
                    </Card>

                    <div className="grid gap-6 lg:grid-cols-2">
                        <Card title="Termômetro de risco" description="O palpite do cliente sobre a maior queda, contra o histórico real." icon={<Target />}>
                            {data.thermometer.answered === 0 ? <p className="text-sm text-muted-foreground">Sem palpites ainda.</p> : (
                                <dl className="grid grid-cols-3 gap-3 text-sm">
                                    <div><dt className="text-xs text-muted-foreground">Palpite médio</dt><dd className="text-lg font-semibold tabular-nums">{pct(data.thermometer.avg_guess_pct)}</dd></div>
                                    <div><dt className="text-xs text-muted-foreground">Real médio</dt><dd className="text-lg font-semibold tabular-nums">{pct(data.thermometer.avg_real_pct)}</dd></div>
                                    <div><dt className="text-xs text-muted-foreground">Erro médio</dt><dd className="text-lg font-semibold tabular-nums">{data.thermometer.avg_error_pp?.toLocaleString('pt-BR')} p.p.</dd></div>
                                </dl>
                            )}
                        </Card>
                        <Card title="Conquistas" description="Premiam o comportamento, nunca o lucro." icon={<BadgeCheck />}>
                            <ul className="space-y-1.5 text-sm">
                                {data.badges.map(b => (
                                    <li key={b.code} className="flex justify-between gap-3"><span>{b.label}</span><span className="tabular-nums font-medium">{num(b.count)}</span></li>
                                ))}
                            </ul>
                        </Card>
                    </div>

                    <Card title="Por portfólio" icon={<FlaskConical />} flush>
                        {data.portfolios.length === 0 ? <EmptyState icon={<FlaskConical />} title="Nenhuma simulação ainda" /> : (
                            <Table stack>
                                <TableHeader>
                                    <TableRow>
                                        <TableHead>Portfólio</TableHead><TableHead>Começaram</TableHead><TableHead>Em andamento</TableHead>
                                        <TableHead>Terminaram</TableHead><TableHead>Assinaram</TableHead><TableHead>Dias seguidos (média)</TableHead>
                                    </TableRow>
                                </TableHeader>
                                <TableBody>
                                    {data.portfolios.map(p => (
                                        <TableRow key={p.listing_id}>
                                            <TableCell><span className="font-medium">{p.title}</span></TableCell>
                                            <TableCell label="Começaram">{num(p.started)}</TableCell>
                                            <TableCell label="Em andamento">{num(p.active)}</TableCell>
                                            <TableCell label="Terminaram">{num(p.finished)}</TableCell>
                                            <TableCell label="Assinaram">{num(p.converted)} <span className="text-xs text-muted-foreground">({pct(p.conversion_pct)})</span></TableCell>
                                            <TableCell label="Dias seguidos (média)">{p.avg_best_streak.toLocaleString('pt-BR')}</TableCell>
                                        </TableRow>
                                    ))}
                                </TableBody>
                            </Table>
                        )}
                    </Card>

                    <Card title="Últimas simulações" description="As 30 mais recentes." icon={<Users />} flush>
                        {data.recent.length === 0 ? <EmptyState icon={<FlaskConical />} title="Nenhuma simulação ainda" /> : (
                            <Table stack>
                                <TableHeader>
                                    <TableRow>
                                        <TableHead>Cliente</TableHead><TableHead>Portfólio</TableHead><TableHead>Começou</TableHead>
                                        <TableHead>Dia</TableHead><TableHead>Capital</TableHead><TableHead>Situação</TableHead>
                                    </TableRow>
                                </TableHeader>
                                <TableBody>
                                    {data.recent.map(r => (
                                        <TableRow key={r.id}>
                                            <TableCell>
                                                <span className="font-medium">{r.client?.name ?? r.client?.email ?? '—'}</span>
                                                {r.client?.name && <p className="text-xs text-muted-foreground">{r.client.email}</p>}
                                            </TableCell>
                                            <TableCell label="Portfólio">{r.listing}</TableCell>
                                            <TableCell label="Começou">{formatDateTime(r.started_at + 'Z')}</TableCell>
                                            <TableCell label="Dia">{r.day} de {data.days}</TableCell>
                                            <TableCell label="Capital">{formatMoney(r.capital, r.currency)} <span className="text-xs text-muted-foreground">· {r.quantity} un.</span></TableCell>
                                            <TableCell label="Situação">
                                                <div className="flex flex-wrap gap-1">
                                                    {r.converted && <Badge variant="success">Assinou</Badge>}
                                                    <Badge variant={r.status === 'active' ? 'warning' : 'muted'}>{r.status === 'active' ? 'Em andamento' : 'Terminou'}</Badge>
                                                    {!r.replay_done && <Badge variant="muted">Sem replay</Badge>}
                                                </div>
                                            </TableCell>
                                        </TableRow>
                                    ))}
                                </TableBody>
                            </Table>
                        )}
                    </Card>
                    <p className="text-xs text-muted-foreground">Os valores ficam na moeda de cada simulação e não são somados. Veja os portfólios na <Link to="/dev/marketplace" className="text-primary hover:underline">Vitrine</Link>.</p>
                </>
            )}
        </div>
    );
}
