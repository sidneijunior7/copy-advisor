// The WhatsApp as people write it: (11) 91234-5678 for a Brazilian number; a foreign one starts with +
export function formatPhone(raw: string): string {
    if (raw.trim().startsWith('+')) return raw;
    const d = raw.replace(/\D/g, '').slice(0, 11);
    if (d.length <= 2) return d.length ? `(${d}` : '';
    if (d.length <= 6) return `(${d.slice(0, 2)}) ${d.slice(2)}`;
    if (d.length <= 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
    return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
}

// What the API takes: the digits, or the + form as typed
export const phoneOut = (phone: string) => (phone.replace(/\D/g, '') ? phone.trim() : null);
