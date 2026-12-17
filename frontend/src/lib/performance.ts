import type { BacktestView } from '../api';
import { formatMoney } from './money';
import { parseUtc } from './utils';

const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];

// "2026-10" as "out/26"
export const monthLabel = (month: string) => `${MONTHS[Number(month.slice(5, 7)) - 1]}/${month.slice(2, 4)}`;

// What the return is over, after the amount
export const CAPITAL_SOURCE: Record<string, string> = {
    listing: 'capital recomendado',
    'dash-mc': 'DD máx. +3σ do Dash',
    dash: 'capital do Dash',
    account: 'saldo da conta',
};
export const NO_CAPITAL: Record<string, string> = {
    accounts: 'operações de mais de uma conta Master',
    'currency-mismatch': 'capital do Dash em outra moeda',
};

// "2023–2025", or "2025" when the backtest fits in one year
export const years = (from: string | null, to: string | null) => {
    if (!from) return '—';
    const a = parseUtc(from).getFullYear(), b = to ? parseUtc(to).getFullYear() : a;
    return a === b ? String(a) : `${a}–${b}`;
};

type Available = Extract<BacktestView, { available: true }>;

// What the percentages are over: the portfolio's Monte Carlo on the Dash, or the balance declared there
export const capitalHint = (s: Pick<Available['backtest'], 'initial_balance' | 'capital_basis' | 'currency'>) =>
    s.initial_balance == null
        ? 'sem o capital declarado'
        : `sobre ${formatMoney(s.initial_balance, s.currency)}${s.capital_basis === 'monte_carlo' ? ' (DD máx. +3σ)' : ''}`;

// Why there is no cone, in the words the page shows
export const CONE_MISSING: Record<string, string> = {
    capital: 'O backtest não tem o capital inicial declarado no Dash. Sem ele, não dá para comparar em % da conta.',
    accounts: 'O portfólio opera em mais de uma conta Master. A comparação em % da conta precisa de uma só.',
    balance: 'Ainda sem o saldo da conta Master. Ele vem do EA Master 4.01 ou mais novo.',
    currency: 'O capital do backtest está numa moeda e a conta Master em outra. A comparação precisa das duas na mesma moeda.',
    'no-trades': 'Sem operações fechadas no período, na homologação ou na cópia, para comparar com o backtest.',
    'few-trades': 'A comparação aparece a partir de 5 operações fechadas no período, contando a homologação.',
};

export const VERDICT: Record<string, string> = {
    inside: 'O resultado ao vivo está dentro do que o backtest previa: entre os 5% piores e os 5% melhores cenários.',
    below: 'O resultado ao vivo está abaixo do que o backtest previa: pior que 95% dos cenários.',
    above: 'O resultado ao vivo está acima do que o backtest previa: melhor que 95% dos cenários.',
};
