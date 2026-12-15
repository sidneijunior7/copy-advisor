import { pixel } from './metaPixel';

// The funnel's events for Google Tag Manager, and their Meta Pixel counterparts (sent only with the visitor's consent,
// lib/metaPixel.ts). Never anything that identifies a person (email, name, CPF): only what was chosen. Without GTM on
// the page the events just pile up in an array nobody reads, and nothing breaks
type TrackValue = string | number | boolean | null | undefined;

declare global {
    interface Window { dataLayer?: Record<string, unknown>[] }
}

const checkoutsStarted = new Set<string>();

// The funnel in Meta's standard events: the portfolio seen, the checkout begun (once per portfolio and visit), the
// account created in it and the move to payment
function toPixel(event: string, params: Record<string, TrackValue>) {
    const product = { content_ids: [String(params.slug)], content_type: 'product' };
    if (event === 'listing_view') pixel('ViewContent', product);
    else if (event === 'simulator_start') pixel('StartTrial', product); // The Ambiente de Testes begun
    else if (event === 'checkout_step_view' && !checkoutsStarted.has(String(params.slug))) {
        checkoutsStarted.add(String(params.slug));
        pixel('InitiateCheckout', product);
    } else if (event === 'checkout_step_complete' && params.step === 'register') pixel('CompleteRegistration', product);
    else if (event === 'checkout_submit') pixel('AddPaymentInfo', product);
}

export function track(event: string, params: Record<string, TrackValue> = {}) {
    try {
        window.dataLayer = window.dataLayer ?? [];
        window.dataLayer.push({ event, ...params });
        toPixel(event, params);
    } catch {
        // Tracking must never break the page
    }
}
