import { Users } from 'lucide-react';
import type { FollowerStats, PublicFollowerStats } from '../../../api';
import { FollowerSymbols } from '../../FollowerStatsView';
import { Disclosure, Figure, Section } from './parts';

const pct = (v: number | null) => (v == null ? '—' : `${v.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`);

// How the clients' accounts copied. Below the minimum of followers there is nothing to show, so it takes one line
export default function FollowersPanel({ stats }: { stats: PublicFollowerStats }) {
    const empty = !stats.enough
        ? `Os resultados de quem copia aparecem a partir de ${stats.min_followers} seguidores e ${stats.min_copies} cópias fechadas no período, para que ninguém seja identificado.`
        : !stats.copies ? 'Nenhuma cópia fechada no período.' : null;
    if (empty) {
        return (
            <p className="flex items-start gap-2.5 text-sm text-muted-foreground">
                <Users className="mt-0.5 size-4 shrink-0" /> {empty}
            </p>
        );
    }
    const s = stats as FollowerStats;
    return (
        <Section title="Como os seguidores copiaram" hint="Nas mesmas operações. Corretora, horário e tamanho mudam o preço de cada cópia.">
            <div className="catalog-card rounded-2xl p-4 sm:p-6">
                <dl className="grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-4">
                    <Figure label="Seguidores" value={s.followers.toLocaleString('pt-BR')} hint={`${s.copies.toLocaleString('pt-BR')} cópias fechadas`} />
                    <Figure label="Captura" value={pct(s.capture)} hint={s.capture == null ? 'o trader não ganhou pontos' : 'do resultado do trader'} />
                    <Figure label="Taxa de cópia" value={pct(s.copy_rate)} hint="das ordens abriram" />
                    <Figure label="Tempo de cópia" value={s.latency_ms == null ? '—' : `${s.latency_ms.toLocaleString('pt-BR')} ms`} hint="mediana" />
                </dl>
                <Disclosure summary="Por ativo" className="mt-4 border-t border-[hsl(var(--catalog-line))] pt-3">
                    <p className="text-xs text-muted-foreground">
                        Média por operação, em pontos (diferença de preço). Custo positivo é um preço pior que o do trader; negativo, melhor.
                    </p>
                    <div className="text-xs lg:[&_td]:px-2 lg:[&_th]:px-2"><FollowerSymbols symbols={s.symbols} /></div>
                </Disclosure>
            </div>
        </Section>
    );
}
