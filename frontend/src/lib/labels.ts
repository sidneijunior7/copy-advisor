// Words the dashboard shows for codes the API sends
import type { HostingState } from '../api';
import type { BadgeProps } from '../components/ui/Badge';

export const HOSTING_STATES: Record<HostingState, { label: string; variant: BadgeProps['variant'] }> = {
    pending: { label: 'Na fila', variant: 'muted' },
    starting: { label: 'Iniciando', variant: 'primary' },
    running: { label: 'Copiando', variant: 'success' },
    login_failed: { label: 'Login recusado', variant: 'destructive' },
    key_refused: { label: 'Chave recusada', variant: 'destructive' },
    error: { label: 'Erro', variant: 'destructive' },
    restarting: { label: 'Reiniciando', variant: 'warning' },
    stopped: { label: 'Parado', variant: 'muted' },
    disabled: { label: 'Desligado', variant: 'muted' },
    unpaid: { label: 'Hospedagem não paga', variant: 'warning' },
    pod_offline: { label: 'Pod fora do ar', variant: 'destructive' },
};

export const LOT_LIMIT = 10034; // TRADE_RETCODE_LIMIT_VOLUME: what the license's lot limit held back

// MT5 TRADE_RETCODE_* a Slave reports when a copy did not go through
export const REASONS: Record<number, string> = {
    [LOT_LIMIT]: 'Limite de lotes da licença',
    10019: 'Margem insuficiente',
    10018: 'Mercado fechado',
    10017: 'Negociação desabilitada no ativo',
    10027: 'AutoTrading desligado no terminal',
    10031: 'Sem conexão com a corretora',
    10014: 'Volume inválido para o ativo',
    10016: 'SL/TP inválidos',
    10030: 'Tipo de preenchimento recusado',
    10021: 'Sem cotação',
    10024: 'Ordens demais em pouco tempo',
    10040: 'Limite de posições da conta',
    10006: 'Recusada pela corretora',
    10004: 'Requote',
};

export const ISSUE_GUIDANCE: Record<number, string> = {
    [LOT_LIMIT]: 'Seu plano atingiu o limite de contratos simultâneos. Para copiar mais, altere seu plano em Assinaturas.',
    10019: 'Faltou saldo livre na corretora para abrir esta ordem. Deposite mais margem ou reduza o tamanho do plano em Assinaturas.',
    10018: 'Horário fora do pregão na sua corretora. Nenhuma ação necessária.',
    10017: 'Verifique na sua corretora se a negociação deste ativo está liberada para a sua conta.',
    10027: 'No MetaTrader 5 do seu computador, clique no botão "Negociação Algorítmica" no topo para ligá-lo.',
    10031: 'Sem internet ou conexão com a corretora. Considere ativar a hospedagem na nuvem para não depender do computador.',
    10014: 'O tamanho calculado ficou abaixo ou fora do lote mínimo do ativo. Verifique o tamanho do plano em Assinaturas.',
    10040: 'Sua conta atingiu o máximo de posições abertas permitido pela corretora.',
    10006: 'A corretora recusou a ordem naquele instante (liquidez ou regra da conta).',
};

export const ACTIONS: Record<string, string> = {
    OPEN: 'Abertura',
    ADD: 'Aumento',
    PARTIAL: 'Parcial',
    CLOSE: 'Fechamento',
    REVERSE: 'Reversão',
    MODIFY: 'SL/TP',
};

export const SIZING_LABELS = {
    factor: 'Fator fixo sobre o lote do trader',
    balance: 'Proporcional ao saldo',
    equity: 'Proporcional ao patrimônio',
} as const;

export const SLTP_LABELS = {
    distance: 'Mesma distância da entrada',
    price: 'Mesmo preço do trader',
} as const;

export const PERIODS = [
    { days: 30, label: 'Últimos 30 dias' },
    { days: 90, label: 'Últimos 90 dias' },
    { days: 180, label: 'Últimos 6 meses' },
    { days: 365, label: 'Último ano' },
];

export const SUBSCRIPTION_STATUS = {
    pending: { label: 'Esperando', variant: 'warning' },
    approved: { label: 'Aprovada', variant: 'success' },
    rejected: { label: 'Recusada', variant: 'destructive' },
    cancelled: { label: 'Cancelada', variant: 'muted' },
} as const;

const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];

// "2026-10" as "out/26"
export const formatMonth = (month: string) => `${MONTHS[Number(month.slice(5, 7)) - 1] ?? month}/${month.slice(2, 4)}`;
