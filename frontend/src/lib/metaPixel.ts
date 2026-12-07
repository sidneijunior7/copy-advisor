import { getConsent } from './consent';
import { META_PIXEL_ID } from './marketing';

// The Meta Pixel. Nothing reaches Meta before the visitor allows marketing (lib/consent.ts): the script is not even loaded. Events
// fired before that are dropped, not queued. Never anything that identifies a person (no advanced matching: no
// email, name, phone or CPF), only what was viewed and chosen

type Fbq = ((...args: unknown[]) => void) & { callMethod?: (...a: unknown[]) => void; queue: unknown[]; loaded: boolean; version: string; push: unknown };
declare global {
    interface Window { fbq?: Fbq; _fbq?: Fbq }
}

let started = false;

function allowed(): boolean {
    return META_PIXEL_ID !== '' && getConsent()?.marketing === true;
}

// Meta's own loader, as a function: the stub queues the calls until fbevents.js arrives
function load() {
    if (window.fbq) return;
    const fbq = function (...args: unknown[]) {
        if (fbq.callMethod) fbq.callMethod(...args);
        else fbq.queue.push(args);
    } as Fbq;
    fbq.push = fbq;
    fbq.loaded = true;
    fbq.version = '2.0';
    fbq.queue = [];
    window.fbq = fbq;
    window._fbq = fbq;
    const script = document.createElement('script');
    script.async = true;
    script.src = 'https://connect.facebook.net/en_US/fbevents.js';
    document.head.appendChild(script);
}

// Called whenever the choice may have changed: loads on the first yes, and tells Meta when it turns to no or back
export function syncPixel() {
    if (META_PIXEL_ID === '') return;
    if (allowed()) {
        if (!started) {
            load();
            window.fbq!('init', META_PIXEL_ID);
            started = true;
        } else {
            window.fbq?.('consent', 'grant');
        }
    } else {
        if (started) window.fbq?.('consent', 'revoke');
        dropCookies();
    }
}

// Withdrawn consent takes the pixel's own cookies away too. Meta sets them on the site's widest domain
// (.example.com.br), so every parent of the current host is tried
function dropCookies() {
    if (!/(^|;\s*)_fb[pc]=/.test(document.cookie)) return;
    const parts = location.hostname.split('.');
    const domains = [''];
    for (let i = 0; i < parts.length - 1; i++) domains.push(`; domain=.${parts.slice(i).join('.')}`);
    for (const name of ['_fbp', '_fbc']) {
        for (const d of domains) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/${d}`;
    }
}

type PixelValue = string | number | boolean | string[] | undefined;

export function pixel(event: string, params?: Record<string, PixelValue>) {
    if (!allowed() || !started) return;
    try {
        if (params) window.fbq?.('track', event, params);
        else window.fbq?.('track', event);
    } catch {
        // Tracking must never break the page
    }
}

// The purchase happens on Stripe's page: the price chosen is kept for the way back (MyLicenses, ?pagamento=ok)
const PURCHASE_KEY = 'tdm-pixel-purchase';

export function rememberPurchase(value: number | null | undefined, currency: string | null | undefined, slug: string) {
    if (!allowed() || value == null) return;
    try { sessionStorage.setItem(PURCHASE_KEY, JSON.stringify({ value, currency: currency ?? 'BRL', slug })); } catch { /* Storage unavailable */ }
}

export function trackPurchase() {
    try {
        const raw = sessionStorage.getItem(PURCHASE_KEY);
        sessionStorage.removeItem(PURCHASE_KEY);
        if (!raw) return;
        const { value, currency, slug } = JSON.parse(raw);
        pixel('Purchase', { value, currency, content_ids: [slug], content_type: 'product' });
    } catch {
        // Tracking must never break the page
    }
}
