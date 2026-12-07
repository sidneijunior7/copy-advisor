import { Link } from 'react-router-dom';
import { PlayCircle } from 'lucide-react';
import { type EduVideo } from '../../api';
import { saveConsent, useConsent } from '../../lib/consent';
import { COOKIES_PATH } from '../CookieBanner';
import { Button } from '../ui/Button';

const PROVIDERS: Record<EduVideo['provider'], string> = { youtube: 'YouTube', vimeo: 'Vimeo', panda: 'Panda Video' };

// The lesson's video in its own player (YouTube, Vimeo or Panda Video), 16:9 at any width. The player may set cookies
// of its own, so it loads only once the visitor allowed third-party videos (lib/consent.ts)
export default function VideoPlayer({ video, title }: { video: EduVideo; title: string }) {
    const consent = useConsent();
    return (
        <div className="relative aspect-video w-full overflow-hidden rounded-xl border border-border bg-black">
            {consent?.videos ? (
                <iframe
                    src={video.embed_url}
                    title={title}
                    className="absolute inset-0 h-full w-full"
                    allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; fullscreen"
                    allowFullScreen
                    referrerPolicy="strict-origin-when-cross-origin"
                    loading="lazy"
                />
            ) : (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 p-6 text-center text-white">
                    <PlayCircle className="size-10 text-white/70" />
                    <p className="max-w-md text-sm text-white/80">
                        Este vídeo é exibido pelo {PROVIDERS[video.provider]}, que pode usar cookies próprios.{' '}
                        <Link to={COOKIES_PATH} className="underline underline-offset-4 hover:text-white">Saiba mais</Link>
                    </p>
                    <Button size="sm" onClick={() => saveConsent({ videos: true, marketing: consent?.marketing ?? false })}>Permitir vídeos e assistir</Button>
                </div>
            )}
        </div>
    );
}
