// The Ambiente de Testes (Conta Simulação): the client follows a portfolio's real trades with fictional money for 30
// days. Never a promise of result: the notice goes on every screen of it.
export const SIMULATOR_MAX_ACTIVE = 5; // Simulations running at once (the same limit as the server)
export const SIMULATOR_DAYS = 30;

export const DISCLAIMER = 'Simulação com dinheiro fictício e operações reais do portfólio. Antes de custos (corretagem, emolumentos e slippage). Resultados passados não garantem resultados futuros.';

export const simulatorHref = (slug: string) => `/ambiente-de-testes/${slug}`;
export const panelHref = (id?: number) => (id ? `/client/simulador/${id}` : '/client/simulador');

// What the badges are for, shown to the client also before they are earned. They reward how the client behaves, never
// the profit
export const BADGE_INFO: Record<string, { name: string; hint: string }> = {
    first_trade: { name: 'Primeira operação', hint: 'Abra o simulador depois que o robô operar pela primeira vez.' },
    steady_hand: { name: 'Mão firme', hint: 'Volte em até 2 pregões depois do primeiro dia negativo. É isso que separa quem fica de quem desiste.' },
    bullseye: { name: 'Na mosca', hint: 'Seu palpite sobre a maior queda ficar a 3 pontos do número real.' },
    xray: { name: 'Raio-X', hint: 'Abra os detalhes de 3 operações.' },
    streak_5: { name: '5 pregões', hint: 'Acompanhe 5 pregões seguidos.' },
    streak_10: { name: '10 pregões', hint: 'Acompanhe 10 pregões seguidos.' },
    graduate: { name: 'Formado', hint: 'Complete os 30 dias com todas as missões.' },
};

// "Copiar de verdade": the checkout opens on the plan with the capital and the units of the simulation (it keeps its
// state in the tab's sessionStorage, checkout page)
export function copyForReal(slug: string, capital: number, quantity: number): string {
    try {
        sessionStorage.setItem(`tdm-checkout-${slug}`, JSON.stringify({
            tierIndex: Math.max(0, quantity - 1), customCapital: capital, startedAsGuest: false,
        }));
    } catch {
        // Storage unavailable: the checkout asks again
    }
    return `/assinar/${slug}?passo=contracts`;
}
