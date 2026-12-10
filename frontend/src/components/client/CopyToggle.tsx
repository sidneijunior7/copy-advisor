import { useEffect, useRef, useState } from 'react';
import { CreditCard, Loader2, Pause, Play, ShieldCheck, Ban } from 'lucide-react';
import { toast } from 'sonner';
import api from '../../api';
import { apiError, cn } from '../../lib/utils';
import { Button } from '../ui/Button';

const PAUSE_EXPLAINED_KEY = 'mirror:pause-explained';

interface CopyToggleProps {
    licenseId: number;
    isPaused: boolean;
    disabled?: boolean;
    traderName?: string;
    onChanged?: (newPaused: boolean) => void;
    size?: 'sm' | 'md';
    showLabel?: boolean;
    variant?: 'switch' | 'button';
    confirmFirstPause?: boolean;
    className?: string;
}

const isExplained = () => {
    try {
        return localStorage.getItem(PAUSE_EXPLAINED_KEY) === '1';
    } catch {
        return false;
    }
};

export default function CopyToggle({
    licenseId,
    isPaused,
    disabled = false,
    traderName,
    onChanged,
    size = 'md',
    showLabel = true,
    variant = 'switch',
    confirmFirstPause = true,
    className,
}: CopyToggleProps) {
    const [loading, setLoading] = useState(false);
    const [modalOpen, setModalOpen] = useState(false);
    const [dontShowAgain, setDontShowAgain] = useState(true);
    const dialogRef = useRef<HTMLDialogElement>(null);
    const active = !isPaused;

    useEffect(() => {
        const d = dialogRef.current;
        if (!d) return;
        if (modalOpen && !d.open) d.showModal();
        if (!modalOpen && d.open) d.close();
    }, [modalOpen]);

    const runToggle = async (nextPaused: boolean) => {
        setLoading(true);
        try {
            await api.put(`/me/licenses/${licenseId}/pause`, { paused: nextPaused });
            onChanged?.(nextPaused);
            if (nextPaused) {
                toast.warning(`Cópia pausada${traderName ? ` de ${traderName}` : ''}`, {
                    description: 'Pausa suave ativa: nenhuma nova posição será aberta. Posições abertas seguem o trader até fechar.',
                });
            } else {
                toast.success(`Cópia reativada${traderName ? ` de ${traderName}` : ''}`, {
                    description: 'Sua conta está sincronizada e copiando novas operações em tempo real.',
                });
            }
        } catch (err) {
            toast.error(apiError(err, 'Não foi possível alterar o estado da cópia.'));
        } finally {
            setLoading(false);
        }
    };

    const handleClick = (e: React.MouseEvent) => {
        e.preventDefault();
        e.stopPropagation();
        if (disabled || loading) return;

        const nextPaused = !isPaused;
        if (nextPaused && confirmFirstPause && !isExplained()) {
            setModalOpen(true);
            return;
        }
        void runToggle(nextPaused);
    };

    const confirmModalPause = () => {
        if (dontShowAgain) {
            try {
                localStorage.setItem(PAUSE_EXPLAINED_KEY, '1');
            } catch {
                /* private mode */
            }
        }
        setModalOpen(false);
        void runToggle(true);
    };

    const isSmall = size === 'sm';

    return (
        <>
            {variant === 'button' ? (
                <Button
                    type="button"
                    size={isSmall ? 'sm' : 'default'}
                    variant={active ? 'outline' : 'default'}
                    disabled={disabled}
                    loading={loading}
                    onClick={handleClick}
                    className={cn(
                        active
                            ? 'hover:border-warning/60 hover:bg-warning/10 hover:text-warning'
                            : 'bg-success text-success-foreground shadow-none hover:bg-success/90',
                        className,
                    )}
                    title={active ? 'Clique para pausar novas entradas da cópia' : 'Clique para retomar a cópia'}
                >
                    {!loading && (active ? <Pause className="size-3.5 fill-current" /> : <Play className="size-3.5 fill-current" />)}
                    {active ? 'Pausar cópia' : 'Retomar cópia'}
                </Button>
            ) : (
                <div className={cn('inline-flex items-center gap-2.5 select-none', className)}>
                    <button
                        type="button"
                        role="switch"
                        aria-checked={active}
                        disabled={disabled || loading}
                        onClick={handleClick}
                        className={cn(
                            'relative inline-flex shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-all duration-300 ease-in-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed disabled:opacity-50',
                            isSmall ? 'h-5 w-9' : 'h-6 w-11',
                            active
                                ? 'bg-success shadow-[0_0_12px_rgba(16,185,129,0.35)]'
                                : 'bg-muted-foreground/30 hover:bg-muted-foreground/40',
                        )}
                        title={active ? 'Clique para pausar a cópia' : 'Clique para ligar a cópia'}
                    >
                        <span
                            className={cn(
                                'pointer-events-none inline-flex items-center justify-center rounded-full bg-card shadow-md transition-transform duration-300 ease-in-out',
                                isSmall ? 'size-4' : 'size-5',
                                active
                                    ? isSmall ? 'translate-x-4 text-success' : 'translate-x-5 text-success'
                                    : 'translate-x-0 text-muted-foreground',
                            )}
                        >
                            {loading ? (
                                <Loader2 className={cn('animate-spin', isSmall ? 'size-2.5' : 'size-3')} />
                            ) : active ? (
                                <Play className={cn('fill-current', isSmall ? 'size-2' : 'size-2.5')} />
                            ) : (
                                <Pause className={cn('fill-current', isSmall ? 'size-2' : 'size-2.5')} />
                            )}
                        </span>
                    </button>

                    {showLabel && (
                        <div className="flex flex-col text-left">
                            <span className={cn('text-xs font-semibold tracking-wide', active ? 'text-success' : 'text-muted-foreground')}>
                                {active ? 'Cópia Ativa' : 'Cópia Pausada'}
                            </span>
                            <span className="text-xs leading-tight text-muted-foreground">
                                {active ? 'Copiando novas e abertas' : 'Pausada (abertas seguem)'}
                            </span>
                        </div>
                    )}
                </div>
            )}

            <dialog
                ref={dialogRef}
                onClose={() => setModalOpen(false)}
                onClick={e => { if (e.target === dialogRef.current) dialogRef.current.close(); }}
                aria-labelledby={`pause-dialog-${licenseId}`}
                className="m-auto w-[calc(100%-2rem)] max-w-md rounded-xl border border-border bg-card p-5 text-foreground shadow-xl backdrop:bg-black/60"
            >
                <div className="space-y-4">
                    <div className="space-y-1">
                        <h3 id={`pause-dialog-${licenseId}`} className="text-lg font-bold">
                            Pausar cópia{traderName ? ` de ${traderName}` : ''}?
                        </h3>
                        <p className="text-sm text-muted-foreground">Entenda como a pausa funciona antes de confirmar:</p>
                    </div>
                    <ul className="space-y-3 text-sm">
                        <li className="flex items-start gap-2.5">
                            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-success" />
                            <span><strong>Ordens abertas continuam protegidas:</strong> as posições já abertas seguem o trader normalmente até fechar.</span>
                        </li>
                        <li className="flex items-start gap-2.5">
                            <Ban className="mt-0.5 size-4 shrink-0 text-warning" />
                            <span><strong>Nenhuma nova ordem será aberta</strong> enquanto a cópia estiver pausada.</span>
                        </li>
                        <li className="flex items-start gap-2.5">
                            <CreditCard className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                            <span><strong>Sua assinatura continua ativa:</strong> pausar não cancela cobranças. Para cancelar, acesse <em>Assinaturas</em>.</span>
                        </li>
                    </ul>
                    <label className="flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
                        <input
                            type="checkbox"
                            checked={dontShowAgain}
                            onChange={e => setDontShowAgain(e.target.checked)}
                            className="size-4 accent-primary"
                        />
                        Não mostrar este aviso novamente
                    </label>
                    <div className="flex flex-col-reverse gap-2 pt-1 sm:flex-row sm:justify-end">
                        <Button type="button" variant="ghost" onClick={() => setModalOpen(false)}>Voltar</Button>
                        <Button type="button" variant="warning" loading={loading} onClick={confirmModalPause}>
                            <Pause className="size-4" /> Pausar cópia
                        </Button>
                    </div>
                </div>
            </dialog>
        </>
    );
}
