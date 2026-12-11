import { Instagram, Youtube } from 'lucide-react';
import type { PublicListing } from '../api';

type Manager = PublicListing['manager'];

// The manager's networks as icons; the API only accepts YouTube and Instagram addresses
export function AuthorLinks({ manager }: { manager: Manager }) {
    const links = [
        { url: manager.youtube_url, label: 'YouTube', icon: <Youtube /> },
        { url: manager.instagram_url, label: 'Instagram', icon: <Instagram /> },
    ].filter(l => l.url);
    if (links.length === 0) return null;
    return (
        <div className="flex gap-2">
            {links.map(l => (
                <a
                    key={l.label}
                    href={l.url!}
                    target="_blank"
                    rel="noopener noreferrer nofollow"
                    aria-label={`${l.label} de ${manager.name}`}
                    title={l.label}
                    className="flex size-10 items-center justify-center rounded-md border border-border bg-secondary text-muted-foreground transition-colors hover:border-primary/40 hover:text-primary [&_svg]:size-4"
                >
                    {l.icon}
                </a>
            ))}
        </div>
    );
}
