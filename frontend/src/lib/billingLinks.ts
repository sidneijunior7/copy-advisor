import type { BillingFocus } from '../components/client/BillingCard';

// Minhas assinaturas, opened on one subscription with its upgrade or its cancellation in sight
export const billingLink = (subscriptionId: number, focus: BillingFocus) =>
    `/client/subscriptions?assinatura=${subscriptionId}&acao=${focus === 'upgrade' ? 'aumentar' : 'cancelar'}`;

export const billingFocusFrom = (params: URLSearchParams): { subscription: number; focus: BillingFocus } | null => {
    const subscription = Number(params.get('assinatura'));
    const acao = params.get('acao');
    if (!subscription || (acao !== 'aumentar' && acao !== 'cancelar')) return null;
    return { subscription, focus: acao === 'aumentar' ? 'upgrade' : 'cancel' };
};
