import { useSyncExternalStore } from 'react';
import { META_PIXEL_ID } from './marketing';

// The visitor's choice on cookies (pages/Legal.tsx, CookiePolicyPage). What the site needs to work never asks: only
// the optional kinds are here: the lessons' videos, played by YouTube, Vimeo or Panda Video, which may set cookies of
// their own, and marketing (the Meta Pixel, lib/metaPixel.ts), offered only when a pixel is set. A new kind is a new
// key here, a switch in CookieBanner and a section in the policy, and loads nothing until it is true
export type Consent = { videos: boolean; marketing: boolean; decided_at: string; version: number };
export type ConsentChoice = Pick<Consent, 'videos' | 'marketing'>;

export const MARKETING_OFFERED = META_PIXEL_ID !== '';

const KEY = 'tdm-cookie-consent';
// Bump when a new optional kind comes: everybody is asked again. Turning the pixel on asks again too
const VERSION = MARKETING_OFFERED ? 2 : 1;
const OPEN_EVENT = 'tdm-cookie-preferences';

let cached: Consent | null | undefined;
const listeners = new Set<() => void>();

function read(): Consent | null {
    try {
        const raw = JSON.parse(localStorage.getItem(KEY) ?? 'null');
        if (!raw || raw.version !== VERSION || typeof raw.videos !== 'boolean') return null;
        return { ...raw, marketing: MARKETING_OFFERED && raw.marketing === true };
    } catch {
        return null;
    }
}

export function getConsent(): Consent | null {
    if (cached === undefined) cached = read();
    return cached;
}

export function saveConsent(choice: ConsentChoice) {
    cached = { ...choice, marketing: MARKETING_OFFERED && choice.marketing, decided_at: new Date().toISOString(), version: VERSION };
    try { localStorage.setItem(KEY, JSON.stringify(cached)); } catch { /* Storage unavailable: holds for this visit */ }
    listeners.forEach(l => l());
}

function subscribe(listener: () => void) {
    listeners.add(listener);
    const onStorage = (e: StorageEvent) => {
        if (e.key === KEY) { cached = read(); listener(); }
    };
    window.addEventListener('storage', onStorage); // Another tab decided
    return () => { listeners.delete(listener); window.removeEventListener('storage', onStorage); };
}

// null until the visitor decides
export function useConsent(): Consent | null {
    return useSyncExternalStore(subscribe, getConsent, () => null);
}

// The footer's "Preferências de cookies" opens the banner again, from anywhere
export function openCookiePreferences() {
    window.dispatchEvent(new Event(OPEN_EVENT));
}

export function onOpenCookiePreferences(handler: () => void) {
    window.addEventListener(OPEN_EVENT, handler);
    return () => window.removeEventListener(OPEN_EVENT, handler);
}
