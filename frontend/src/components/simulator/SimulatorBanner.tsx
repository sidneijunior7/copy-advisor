import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, FlaskConical } from 'lucide-react';
import api, { type SimulatorSummary } from '../../api';
import { panelHref } from '../../lib/simulator';

// A running Ambiente de Testes, on the client's home: the way back to it
export default function SimulatorBanner() {
    const [running, setRunning] = useState<SimulatorSummary[]>([]);
    useEffect(() => {
        api.get<SimulatorSummary[]>('/api/simulator').then(r => setRunning(r.data.filter(s => s.status === 'active'))).catch(() => undefined);
    }, []);
    if (running.length === 0) return null;
    const several = running.length > 1;
    return (
        <Link to={panelHref(running[0].id)} className="flex items-center gap-3 rounded-2xl border border-primary/30 bg-primary/5 p-4 transition-colors hover:border-primary/60">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary"><FlaskConical className="size-5" /></span>
            <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold">{several ? `Suas ${running.length} Contas Simulação estão rodando` : 'Sua Conta Simulação está rodando'}</span>
                <span className="block truncate text-xs text-muted-foreground">{several ? running.map(s => s.listing.title).join(', ') : running[0].listing.title}: veja as operações e o saldo.</span>
            </span>
            <ArrowRight className="size-4 shrink-0 text-primary" />
        </Link>
    );
}
