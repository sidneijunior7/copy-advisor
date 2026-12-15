import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, FlaskConical } from 'lucide-react';
import api, { type SimulatorSummary } from '../../api';
import { panelHref } from '../../lib/simulator';

// A running Ambiente de Testes, on the client's home: the way back to it
export default function SimulatorBanner() {
    const [running, setRunning] = useState<SimulatorSummary | null>(null);
    useEffect(() => {
        api.get<SimulatorSummary[]>('/api/simulator').then(r => setRunning(r.data.find(s => s.status === 'active') ?? null)).catch(() => undefined);
    }, []);
    if (!running) return null;
    return (
        <Link to={panelHref(running.id)} className="flex items-center gap-3 rounded-2xl border border-primary/30 bg-primary/5 p-4 transition-colors hover:border-primary/60">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary"><FlaskConical className="size-5" /></span>
            <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold">Sua Conta Simulação está rodando</span>
                <span className="block truncate text-xs text-muted-foreground">{running.listing.title}: veja as operações e o saldo.</span>
            </span>
            <ArrowRight className="size-4 shrink-0 text-primary" />
        </Link>
    );
}
