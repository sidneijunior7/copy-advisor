import { MessageCircle } from 'lucide-react';
import { Field, Input } from './ui/Field';
import { formatPhone } from '../lib/phone';

// The WhatsApp at sign-up, optional, and its own box: the number alone is no consent (funnel.py)
export default function WhatsAppOptIn({ phone, onPhone, optIn, onOptIn, error, id = 'whatsapp' }: {
    phone: string; onPhone: (v: string) => void; optIn: boolean; onOptIn: (v: boolean) => void; error?: string; id?: string;
}) {
    const hasPhone = phone.replace(/\D/g, '').length > 0;
    return (
        <div className="space-y-3">
            <Field label="WhatsApp (opcional)" htmlFor={id} error={error}>
                <Input id={id} type="tel" inputMode="tel" autoComplete="tel" placeholder="(11) 91234-5678" icon={<MessageCircle />}
                    value={phone} onChange={e => onPhone(formatPhone(e.target.value))} className="h-12" />
            </Field>
            <label className="flex cursor-pointer items-start gap-2.5 text-sm text-muted-foreground">
                <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" checked={optIn && hasPhone} disabled={!hasPhone}
                    onChange={e => onOptIn(e.target.checked)} />
                <span>Quero receber orientações sobre a plataforma pelo WhatsApp. Posso parar quando quiser, respondendo SAIR.</span>
            </label>
        </div>
    );
}
