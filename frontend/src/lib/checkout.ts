// The checkout's address, carrying a campaign's launch code when the visitor came with one
export const checkoutHref = (slug: string, code: string) => `/assinar/${slug}${code ? `?codigo=${encodeURIComponent(code)}` : ''}`;
