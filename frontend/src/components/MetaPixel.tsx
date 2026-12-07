import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { useConsent } from '../lib/consent';
import { pixel, syncPixel } from '../lib/metaPixel';

// Loads the Meta Pixel once marketing is allowed, and counts each page the visitor opens (the site changes pages
// without reloading, so the pixel would see only the first). Renders nothing
export default function MetaPixel() {
    const consent = useConsent();
    const { pathname } = useLocation();
    const allowed = consent?.marketing === true;

    useEffect(() => { syncPixel(); }, [allowed]);
    useEffect(() => { if (allowed) pixel('PageView'); }, [allowed, pathname]);
    return null;
}
