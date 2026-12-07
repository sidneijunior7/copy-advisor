import { useEffect, useId, useState } from 'react';
import { Link } from 'react-router-dom';
import { Cookie } from 'lucide-react';
import { Button } from './ui/Button';
import { getConsent, MARKETING_OFFERED, onOpenCookiePreferences, openCookiePreferences, saveConsent, useConsent, type ConsentChoice } from '../lib/consent';
import { cn } from '../lib/utils';

export const COOKIES_PATH = '/cookies';

const link = 'font-medium text-primary underline-offset-4 hover:underline';

// In every footer, next to the Cookie Policy: the choice can be changed as easily as it was made
export function CookiePreferencesButton({ className }: { className?: string }) {
    return <button type="button" onClick={openCookiePreferences} className={cn('hover:text-foreground', className)}>Preferências de cookies</button>;
}

function Switch({ checked, onChange, disabled, labelledBy }: { checked: boolean; onChange?: (v: boolean) => void; disabled?: boolean; labelledBy: string }) {
    return (
        <button type="button" role="switch" aria-checked={checked} aria-labelledby={labelledBy} disabled={disabled}
            onClick={() => onChange?.(!checked)}
            className={cn('relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-60',
                checked ? 'bg-primary' : 'bg-muted')}>
            <span className={cn('inline-block size-5 rounded-full bg-white shadow transition-transform', checked ? 'translate-x-[22px]' : 'translate-x-0.5')} />
        </button>
    );
}

function Kind({ title, text, checked, onChange, locked }: { title: string; text: string; checked: boolean; onChange?: (v: boolean) => void; locked?: boolean }) {
    const id = useId();
    return (
        <div className="flex items-start justify-between gap-4 rounded-lg border border-border p-3">
            <div className="space-y-0.5">
                <p id={id} className="text-sm font-medium">{title}{locked && <span className="ml-2 text-xs font-normal text-muted-foreground">sempre ativos</span>}</p>
                <p className="text-xs leading-relaxed text-muted-foreground">{text}</p>
            </div>
            <Switch checked={checked} onChange={onChange} disabled={locked} labelledBy={id} />
        </div>
    );
}

// Asks once, on any page, until the visitor decides; the footer's "Preferências de cookies" brings it back. Refusing
// is as easy as accepting (ANPD, guia de cookies): same size, same place, one click
export default function CookieBanner() {
    const consent = useConsent();
    const [reopened, setReopened] = useState(false);
    const [details, setDetails] = useState(false);
    const [videos, setVideos] = useState(false);
    const [marketing, setMarketing] = useState(false);

    useEffect(() => onOpenCookiePreferences(() => {
        setVideos(getConsent()?.videos ?? false);
        setMarketing(getConsent()?.marketing ?? false);
        setDetails(true);
        setReopened(true);
    }), []);

    if (consent && !reopened) return null;

    const decide = (choice: ConsentChoice) => {
        saveConsent(choice);
        setReopened(false);
        setDetails(false);
    };

    return (
        <div role="dialog" aria-modal="false" aria-labelledby="cookie-title"
            className="fixed inset-x-3 bottom-3 z-[60] mx-auto max-w-2xl animate-fade-in rounded-xl border border-border bg-card p-4 text-card-foreground shadow-card sm:inset-x-4 sm:bottom-4 sm:p-5">
            <div className="flex items-start gap-3">
                <Cookie className="mt-0.5 hidden size-5 shrink-0 text-primary sm:block" />
                <div className="min-w-0 flex-1 space-y-3">
                    <div className="space-y-1">
                        <p id="cookie-title" className="font-semibold">Cookies e privacidade</p>
                        <p className="text-sm leading-relaxed text-muted-foreground">
                            Usamos apenas o necessário para o site funcionar, como manter você conectado. Os vídeos das aulas
                            vêm do YouTube, do Vimeo ou do Panda Video, que podem usar cookies próprios, e só carregam com a sua
                            permissão.{' '}
                            {MARKETING_OFFERED
                                ? 'Com a sua permissão, usamos também o Pixel da Meta para medir os nossos anúncios no Facebook e no Instagram.'
                                : 'Não usamos cookies de publicidade.'} Veja a <Link to={COOKIES_PATH} className={link}>Política de Cookies</Link>.
                        </p>
                    </div>

                    {details && (
                        <div className="space-y-2">
                            <Kind locked checked title="Necessários"
                                text="A sua sessão, o tema escolhido, o rascunho do checkout e esta escolha. Sem eles o site não funciona." />
                            <Kind checked={videos} onChange={setVideos} title="Vídeos de terceiros"
                                text="Carrega os vídeos das aulas pelos players do YouTube, do Vimeo ou do Panda Video, que podem guardar cookies próprios." />
                            {MARKETING_OFFERED && (
                                <Kind checked={marketing} onChange={setMarketing} title="Marketing"
                                    text="O Pixel da Meta conta as visitas e os cadastros vindos dos anúncios no Facebook e no Instagram, para medir e melhorar as campanhas. Os dados vão para a Meta." />
                            )}
                        </div>
                    )}

                    <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-end">
                        {details ? (
                            <Button variant="ghost" size="sm" onClick={() => decide({ videos, marketing })}>Salvar escolhas</Button>
                        ) : (
                            <Button variant="ghost" size="sm" onClick={() => setDetails(true)}>Personalizar</Button>
                        )}
                        <Button variant="secondary" size="sm" className="sm:min-w-36" onClick={() => decide({ videos: false, marketing: false })}>Recusar opcionais</Button>
                        <Button size="sm" className="sm:min-w-36" onClick={() => decide({ videos: true, marketing: true })}>Aceitar todos</Button>
                    </div>
                </div>
            </div>
        </div>
    );
}
