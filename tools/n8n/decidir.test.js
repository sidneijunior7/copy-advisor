const path = process.argv[2] || "./decidir.js";
const { decide } = require(path);
const assert = require('assert');
// 14:00 Brasília = 17:00 UTC
const now = Date.parse('2026-12-09T17:00:00Z');
const iso = ms => new Date(ms).toISOString();
const H = 3600e3, D = 24 * H;
const base = { emails_stopped: false, whatsapp_opt_in: false, phone: null, stage: 'lead', lessons_done: 0, lessons_total: 5,
  checkout_started_at: null, checkout_listing: null, subscribed_at: null, pending_connection: false, churned_at: null, first_name: null };
const users = [
  { ...base, id: 1, created_at: iso(now - 15 * 60e3), whatsapp_opt_in: true, phone: '5511912345678' }, // whatsapp welcome first
  { ...base, id: 2, created_at: iso(now - 2 * H), first_name: 'Maria' },                                // email welcome
  { ...base, id: 3, created_at: iso(now - 3 * D) },                                                     // aulas_d2
  { ...base, id: 4, created_at: iso(now - 3 * D), lessons_done: 1 },                                    // nothing
  { ...base, id: 5, created_at: iso(now - 6 * D) },                                                     // portfolios_d5
  { ...base, id: 6, created_at: iso(now - 6 * D), whatsapp_opt_in: true, phone: '5511900000000', first_name: 'João',
    checkout_started_at: iso(now - 2 * H), checkout_listing: { title: 'Índice Tendência', slug: 'indice' } }, // checkout whatsapp
  { ...base, id: 7, created_at: iso(now - 20 * D), stage: 'subscriber', subscribed_at: iso(now - 1 * D), pending_connection: true },
  { ...base, id: 8, created_at: iso(now - 20 * D), stage: 'subscriber', subscribed_at: iso(now - 4 * D), pending_connection: true },
  { ...base, id: 9, created_at: iso(now - 60 * D), stage: 'churned', churned_at: iso(now - 1 * D) },
  { ...base, id: 10, created_at: iso(now - 2 * H), emails_stopped: true },                              // stopped: nothing
];
let out = decide(users, [], now);
const by = Object.fromEntries(out.map(o => [o.user_id, o]));
assert.equal(by[1].canal, 'whatsapp'); assert.equal(by[1].template, 'tdm_boas_vindas');
assert.equal(by[2].passo, 'boas_vindas'); assert.ok(by[2].body.startsWith('Olá, Maria!'));
assert.equal(by[3].passo, 'aulas_d2');
assert.ok(!by[4]);
assert.equal(by[5].passo, 'portfolios_d5');
assert.equal(by[6].template, 'tdm_checkout_pendente'); assert.deepEqual(by[6].params, ['João', 'Índice Tendência', 'indice']);
assert.equal(by[7].subject, 'Falta 1 passo para a cópia começar');
assert.equal(by[8].passo, 'conectar_d2');
assert.equal(by[9].passo, 'cancelamento');
assert.ok(!by[10]);
// Already sent: next rule
out = decide(users, [{ user_id: 1, passo: 'boas_vindas', canal: 'whatsapp' }], now);
assert.equal(out.find(o => o.user_id === 1), undefined, 'email welcome waits 30 min');
// Night: nothing
assert.equal(decide(users, [], Date.parse('2026-12-10T02:00:00Z')).length, 0);
// The production snapshot once wrote zoned dates with a Z after the offset
const odd = { ...base, id: 11, created_at: iso(now - 2 * H).replace('Z', '+00:00Z') };
assert.equal(decide([odd], [], now)[0].passo, 'boas_vindas');
// Who subscribed on the day of sign-up gets the subscriber's welcome, not the lead's
const quick = { ...base, id: 12, created_at: iso(now - 15 * H), stage: 'subscriber', subscribed_at: iso(now - 15 * H), pending_connection: true };
assert.equal(decide([quick], [], now)[0].passo, 'assinante_boas_vindas');
console.log('ok', decide(users, [], now).length, 'messages');
