// The Meta Pixel's id (Facebook/Instagram ads). It is public: it is in the page of every site that uses it. Empty =
// no pixel: the cookie banner does not offer marketing, the Cookie Policy leaves its section out and nothing loads.
// VITE_META_PIXEL_ID at build time overrides it
export const META_PIXEL_ID: string = import.meta.env.VITE_META_PIXEL_ID || '';
