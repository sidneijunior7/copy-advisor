import { useEffect, useState } from 'react';
import { BellRing } from 'lucide-react';
import { toast } from 'sonner';
import api, { type Me } from '../../api';
import Card from '../Card';
import WhatsAppOptIn from '../WhatsAppOptIn';
import { formatPhone, phoneOut } from '../../lib/phone';
import { Button } from '../ui/Button';
import { apiError } from '../../lib/utils';

// What the client agrees to receive (funnel.py): the WhatsApp and its consent, and the guidance emails. The account's
// own emails (confirmation, password, payments) always go
export default function ContactCard() {
    const [me, setMe] = useState<Me | null>(null);
    const [phone, setPhone] = useState('');
    const [optIn, setOptIn] = useState(false);
    const [emails, setEmails] = useState(true);
    const [error, setError] = useState<string | undefined>();
    const [saving, setSaving] = useState(false);

    const load = (data: Me) => {
        setMe(data);
        setPhone(data.phone ? formatPhone(data.phone.startsWith('55') ? data.phone.slice(2) : `+${data.phone}`) : '');
        setOptIn(Boolean(data.whatsapp_opt_in));
        setEmails(data.funnel_emails !== false);
    };

    useEffect(() => {
        api.get<Me>('/me').then(res => load(res.data)).catch(e => console.error(e));
    }, []);

    if (!me || me.role !== 'CLIENT') return null;

    const save = async () => {
        setSaving(true);
        setError(undefined);
        try {
            const whatsapp = phoneOut(phone);
            const res = await api.put<Me>('/me/contact', { phone: whatsapp, whatsapp_opt_in: Boolean(whatsapp) && optIn, funnel_emails: emails });
            load(res.data);
            toast.success('Preferências salvas');
        } catch (e) {
            const message = apiError(e, 'Não foi possível salvar. Tente de novo.');
            if (message.includes('WhatsApp')) setError(message);
            else toast.error(message);
        } finally {
            setSaving(false);
        }
    };

    return (
        <Card title="Comunicações" description="Escolha como quer receber orientações sobre a plataforma." icon={<BellRing />}>
            <div className="max-w-xl space-y-4">
                <WhatsAppOptIn id="contact-whatsapp" phone={phone} onPhone={setPhone} optIn={optIn} onOptIn={setOptIn} error={error} />
                <label className="flex cursor-pointer items-start gap-2.5 text-sm text-muted-foreground">
                    <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" checked={emails} onChange={e => setEmails(e.target.checked)} />
                    <span>Quero receber por email dicas para começar e novidades da plataforma. Os emails da sua conta, como pagamentos e senha, chegam sempre.</span>
                </label>
                <Button onClick={save} loading={saving} variant="outline">Salvar preferências</Button>
            </div>
        </Card>
    );
}
