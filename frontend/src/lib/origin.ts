// Where the visitor came from, sent with the sign-up (server: funnel.clean_origin). The Meta Pixel can't carry it
// (the "Serviços Financeiros" category strips everything after the domain), so the Mirror keeps it itself.
// Only the campaign of the link: no personal data. The last link with a campaign wins; it lasts 30 days.

const KEY = 'tdm-origin';
const DAYS = 30;

export type Origin = Partial<Record<
    'source' | 'medium' | 'campaign' | 'content' | 'term' | 'fbclid' | 'ad_id' | 'landing' | 'referrer' | 'seen_at', string>>;

const PARAMS: [string, keyof Origin][] = [
    ['utm_source', 'source'], ['utm_medium', 'medium'], ['utm_campaign', 'campaign'], ['utm_content', 'content'],
    ['utm_term', 'term'], ['fbclid', 'fbclid'], ['ad_id', 'ad_id'],
];

function externalReferrer(): string | undefined {
    try {
        const host = document.referrer ? new URL(document.referrer).hostname : '';
        return host && host !== window.location.hostname ? host : undefined;
    } catch {
        return undefined;
    }
}

function stored(): Origin | undefined {
    try {
        const raw = localStorage.getItem(KEY);
        if (!raw) return undefined;
        const origin = JSON.parse(raw) as Origin;
        const seen = origin.seen_at ? Date.parse(origin.seen_at) : NaN;
        if (Number.isNaN(seen) || Date.now() - seen > DAYS * 86400000) {
            localStorage.removeItem(KEY);
            return undefined;
        }
        return origin;
    } catch {
        return undefined;
    }
}

// Called once when the site opens
export function captureOrigin() {
    try {
        const url = new URL(window.location.href);
        const origin: Origin = {};
        for (const [param, field] of PARAMS) {
            const value = url.searchParams.get(param);
            if (value) origin[field] = value.slice(0, 255);
        }
        const referrer = externalReferrer();
        const hasCampaign = Object.keys(origin).length > 0;
        // A visit from another site without a campaign counts only when nothing is known yet
        if (!hasCampaign && (!referrer || stored())) return;
        origin.landing = url.pathname.slice(0, 200);
        if (referrer) origin.referrer = referrer;
        origin.seen_at = new Date().toISOString();
        localStorage.setItem(KEY, JSON.stringify(origin));
    } catch {
        // Measuring must never break the page
    }
}

export function signupOrigin(): Origin | undefined {
    return stored();
}
