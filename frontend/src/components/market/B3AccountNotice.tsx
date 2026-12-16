import { TriangleAlert } from 'lucide-react';
import { cn } from '../../lib/utils';

// A B3 portfolio copies only into a B3 account: said before the client pays and again before they type the account,
// as a forex account is accepted and then copies nothing (the Slave doesn't find the symbols)
export default function B3AccountNotice({ markets, className }: { markets: string[]; className?: string }) {
    if (!markets.includes('B3')) return null;
    return (
        <div role="note" className={cn('flex items-start gap-3 rounded-xl bg-warning/10 p-4 text-sm', className)}>
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
            <p>
                <strong>Este portfólio opera na B3.</strong> Você precisa de uma conta MetaTrader 5 do tipo hedging, numa
                corretora brasileira com acesso à B3 (por exemplo XP, Clear, Rico ou Genial). Contas de forex ou de
                corretoras do exterior não têm esses contratos e não vão copiar.
            </p>
        </div>
    );
}
