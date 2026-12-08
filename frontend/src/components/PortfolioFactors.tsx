import { useState } from 'react';
import { Check, Layers, Pencil } from 'lucide-react';
import { toast } from 'sonner';
import api, { type Portfolio } from '../api';
import { Button } from './ui/Button';
import { Input } from './ui/Field';
import { apiError } from '../lib/utils';

type Strategy = Portfolio['strategies'][number];

const times = (f: number) => `${f.toLocaleString('pt-BR', { maximumFractionDigits: 4 })}×`;

// How many times the Master's lots each strategy takes in this portfolio: one Master account at 1 lot can make a
// portfolio of 3, 4 and 3 lots, and another of 1 lot of the same strategies. That is one unit of the portfolio
export default function PortfolioFactors({ portfolio, onSaved }: {
    portfolio: Portfolio;
    onSaved: (strategyId: number, factor: number) => void;
}) {
    const [editing, setEditing] = useState(false);
    const [drafts, setDrafts] = useState<Record<number, string>>({});
    const [saving, setSaving] = useState<number | null>(null);
    if (portfolio.strategies.length === 0) return null;
    const weighted = portfolio.strategies.some(s => s.lot_factor !== 1);

    const save = async (s: Strategy) => {
        const value = Number((drafts[s.id] ?? String(s.lot_factor)).replace(',', '.'));
        if (!(value > 0 && value <= 100)) { toast.error('Use um fator entre 0,01 e 100.'); return; }
        setSaving(s.id);
        try {
            const res = await api.put<{ lot_factor: number }>(`/portfolios/${portfolio.id}/strategies/${s.id}/factor`, { lot_factor: value });
            onSaved(s.id, res.data.lot_factor);
            toast.success(`${s.name}: ${times(res.data.lot_factor)} o lote do Master em ${portfolio.name}`);
        } catch (e) {
            console.error(e);
            toast.error(apiError(e, 'Não foi possível salvar o fator.'));
        } finally {
            setSaving(null);
        }
    };

    if (!editing) {
        return (
            <div className="mt-4 flex items-start justify-between gap-3 border-t border-border pt-3 text-xs text-muted-foreground">
                <p className="flex items-start gap-1.5">
                    <Layers className="mt-0.5 size-3.5 shrink-0" />
                    <span>
                        {weighted
                            ? `Lotes em 1 unidade: ${portfolio.strategies.map(s => `${s.name} ${times(s.lot_factor)}`).join(', ')} o lote do Master.`
                            : 'Cada estratégia copia o mesmo lote do Master (1×).'}
                    </span>
                </p>
                <Button size="sm" variant="ghost" className="h-7 shrink-0 px-2 text-xs" onClick={() => setEditing(true)}>
                    <Pencil /> Editar
                </Button>
            </div>
        );
    }

    return (
        <div className="mt-4 space-y-3 border-t border-border pt-3">
            <div>
                <p className="text-sm font-medium">Fator de cada estratégia</p>
                <p className="text-xs text-muted-foreground">
                    Quantas vezes o lote do Master cada estratégia leva neste portfólio. Com o Master em 1 contrato e a recomendação
                    do Dash de 3, 4 e 3, use 3, 4 e 3. Isso é 1 unidade: quem compra 2 unidades copia o dobro. O histórico do
                    portfólio passa a contar o fator. Só dá para mudar sem posição aberta na estratégia.
                </p>
            </div>
            <div className="space-y-2">
                {portfolio.strategies.map(s => {
                    const draft = drafts[s.id] ?? String(s.lot_factor).replace('.', ',');
                    const changed = Number(draft.replace(',', '.')) !== s.lot_factor;
                    return (
                        <div key={s.id} className="flex flex-wrap items-center gap-2 text-sm">
                            <span className="min-w-40 flex-1">{s.name} <span className="font-mono text-xs opacity-70">#{s.magic_number}</span></span>
                            <Input aria-label={`Fator de ${s.name}`} inputMode="decimal" className="h-9 w-24 font-mono" value={draft}
                                onChange={e => setDrafts(d => ({ ...d, [s.id]: e.target.value }))} />
                            <span className="text-xs text-muted-foreground">× o lote do Master</span>
                            <Button size="sm" variant="outline" className="h-9" disabled={!changed} loading={saving === s.id} onClick={() => save(s)}>
                                {saving !== s.id && <Check />} Salvar
                            </Button>
                        </div>
                    );
                })}
            </div>
            <Button size="sm" variant="ghost" onClick={() => { setEditing(false); setDrafts({}); }}>Fechar</Button>
        </div>
    );
}
