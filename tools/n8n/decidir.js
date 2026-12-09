// TDM Funil - Régua: decide which message each client gets now. Runs in the n8n Code node "Decidir envios"
// (Run Once for All Items). Edit RULES and the texts here; the rest is plumbing.
//
// Input: the Mirror's snapshot (node "Buscar clientes") and what was already sent (node "Já enviados").
// Output: one item per message to send, at most one per client per run.

const MIRROR = 'https://mirror.trademetric.com.br';
const HOURS = { from: 8, to: 21 };     // Brasília time: nothing goes out at night
const MAX_PER_RUN = 100;

const H = 3600 * 1000, D = 24 * H;
// A date the Mirror once wrote as 2026-12-09T00:12:49+00:00Z is still read (the offset wins)
const parse = iso => Date.parse(String(iso).replace(/([+-]\d\d:\d\d)Z$/, '$1'));
const ago = (iso, now) => (iso ? now - parse(iso) : Infinity);
const hi = u => (u.first_name ? `Olá, ${u.first_name}!` : 'Olá!');
const RISK = 'Resultados passados não garantem resultados futuros. Operar na bolsa envolve risco de perda.';

// In order: a client gets the first rule that applies and was not sent yet
const RULES = [
    {
        step: 'boas_vindas', channel: 'email',
        when: (u, now) => u.stage === 'lead' && ago(u.created_at, now) >= 30 * 60 * 1000 && ago(u.created_at, now) < 2 * D,
        subject: () => 'Sua conta no Trademetric Mirror está pronta',
        body: u => `${hi(u)}

Sua conta no Trademetric Mirror está pronta. Você pode conhecer tudo sem compromisso e só paga se decidir copiar um portfólio.

Para começar bem:

1. Assista às aulas de primeiros passos: o que é copy trade, onde fica o seu dinheiro e como ler o resultado de um portfólio.
${MIRROR}/client/education

2. Compare os portfólios: o resultado real, a maior queda e o capital mínimo de cada um. Dá para simular com o seu capital.
${MIRROR}/marketplace

3. Ficou alguma dúvida? É só responder este email.

O seu dinheiro fica sempre na sua corretora: o Mirror só envia as ordens para a sua conta MetaTrader 5.

Equipe Trademetric`,
    },
    {
        step: 'boas_vindas', channel: 'whatsapp', template: 'tdm_boas_vindas',
        when: (u, now) => u.stage === 'lead' && u.whatsapp_opt_in && ago(u.created_at, now) >= 10 * 60 * 1000 && ago(u.created_at, now) < 2 * D,
        params: () => [],
    },
    {
        step: 'checkout_pendente', channel: 'whatsapp', template: 'tdm_checkout_pendente',
        when: (u, now) => u.whatsapp_opt_in && u.stage === 'lead' && u.checkout_listing
            && ago(u.checkout_started_at, now) >= 1 * H && ago(u.checkout_started_at, now) < 24 * H,
        params: u => [u.first_name || 'investidor', u.checkout_listing.title, u.checkout_listing.slug],
    },
    {
        step: 'aulas_d2', channel: 'email',
        when: (u, now) => u.stage === 'lead' && u.lessons_done === 0 && u.lessons_total > 0
            && ago(u.created_at, now) >= 2 * D && ago(u.created_at, now) < 4 * D,
        subject: () => 'Se eu copiar um trader, ele mexe no meu dinheiro?',
        body: u => `${hi(u)}

Essa é a dúvida mais comum de quem começa no copy trade. A resposta é não.

O seu dinheiro fica na sua corretora, na sua conta. O Mirror só envia para ela as mesmas ordens que o trader faz, no tamanho que você escolher. Ninguém aqui consegue sacar ou movimentar o seu saldo, e você pode pausar a cópia quando quiser.

A primeira aula explica isso em poucos minutos, com a tela da plataforma:
${MIRROR}/client/education

Vale assistir antes de escolher um portfólio.

Equipe Trademetric`,
    },
    {
        step: 'portfolios_d5', channel: 'email',
        when: (u, now) => u.stage === 'lead' && !u.checkout_started_at
            && ago(u.created_at, now) >= 5 * D && ago(u.created_at, now) < 8 * D,
        subject: () => 'Como ler o resultado de um portfólio',
        body: u => `${hi(u)}

Olhar só o retorno de um portfólio engana. Antes de escolher, vale conferir três números:

- A maior queda: o quanto o resultado já caiu do topo até o fundo. É o que você precisa aguentar sem desistir.
- O capital mínimo: quanto a conta precisa ter para copiar com folga.
- O período: um resultado de poucos meses diz menos que o de vários anos.

Na página de cada portfólio você vê os três e simula com o seu capital:
${MIRROR}/marketplace

${RISK}

Equipe Trademetric`,
    },
    {
        step: 'assinante_boas_vindas', channel: 'email',
        when: (u, now) => u.stage === 'subscriber' && ago(u.subscribed_at, now) < 3 * D,
        subject: u => (u.pending_connection ? 'Falta 1 passo para a cópia começar' : 'Sua cópia está ativa'),
        body: u => (u.pending_connection ? `${hi(u)}

Sua assinatura está confirmada. Falta só conectar a sua conta MetaTrader 5 para a cópia começar:
${MIRROR}/client/licenses

Na área educacional há uma aula mostrando o passo a passo:
${MIRROR}/client/education

Se travar em algum ponto, responda este email.

Equipe Trademetric` : `${hi(u)}

Sua cópia está ativa. Acompanhe as operações e o resultado na sua conta:
${MIRROR}/client

Você escolhe o tamanho das operações e pode pausar a cópia a qualquer momento. Se tiver dúvidas, responda este email.

${RISK}

Equipe Trademetric`),
    },
    {
        step: 'conectar_d2', channel: 'email',
        when: (u, now) => u.stage === 'subscriber' && u.pending_connection
            && ago(u.subscribed_at, now) >= 2 * D && ago(u.subscribed_at, now) < 10 * D,
        subject: () => 'Sua conta MetaTrader 5 ainda não está conectada',
        body: u => `${hi(u)}

Sua assinatura está ativa, mas a cópia ainda não começou: falta conectar a sua conta MetaTrader 5.
${MIRROR}/client/licenses

Leva poucos minutos. Se preferir, contrate a hospedagem na nuvem e não precisa deixar o computador ligado.

Se algo não funcionou, responda este email contando onde parou que a gente ajuda.

Equipe Trademetric`,
    },
    {
        step: 'cancelamento', channel: 'email',
        when: (u, now) => u.stage === 'churned' && ago(u.churned_at, now) < 7 * D,
        subject: () => 'Pode nos contar o motivo?',
        body: u => `${hi(u)}

Vimos que a sua cópia terminou. Pode nos contar, em uma linha, o motivo? Basta responder este email.

Preço, resultado, dificuldade com a plataforma ou outro motivo: tudo ajuda a melhorar.

Obrigado por ter usado o Trademetric Mirror.

Equipe Trademetric`,
    },
];

function brasiliaHour(date) {
    return Number(new Intl.DateTimeFormat('en-US', { timeZone: 'America/Sao_Paulo', hour: 'numeric', hourCycle: 'h23' }).format(date));
}

function decide(users, sent, now) {
    const hour = brasiliaHour(new Date(now));
    if (hour < HOURS.from || hour >= HOURS.to) return [];
    const done = new Set(sent.map(s => `${s.user_id}|${s.passo}|${s.canal}`));
    const out = [];
    for (const u of users) {
        if (out.length >= MAX_PER_RUN) break;
        for (const r of RULES) {
            if (done.has(`${u.id}|${r.step}|${r.channel}`)) continue;
            if (r.channel === 'email' && u.emails_stopped) continue;
            if (r.channel === 'whatsapp' && !(u.whatsapp_opt_in && u.phone)) continue;
            if (!r.when(u, now)) continue;
            const item = { user_id: u.id, passo: r.step, canal: r.channel };
            if (r.channel === 'email') Object.assign(item, { subject: r.subject(u), body: r.body(u) });
            else Object.assign(item, { phone: u.phone, template: r.template, params: r.params(u) });
            out.push(item);
            break;
        }
    }
    return out;
}

// --- n8n ---
if (typeof $ !== 'undefined') {
    const snapshot = $('Buscar clientes').first().json;
    const sent = $('Já enviados').all().map(i => i.json).filter(s => s.user_id);
    return decide(snapshot.users || [], sent, parse(snapshot.now) || Date.now()).map(json => ({ json }));
}
if (typeof module !== 'undefined') module.exports = { decide, RULES };
