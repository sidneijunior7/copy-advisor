"""The WhatsApp AI attendant ("TDM - Atendimento IA"), second version, 09/12/2026:

- the prompt of PROMPT_ATENDIMENTO_IA.md: the lead gets to know the work and opens the free account, no money talk;
- every query takes its values as parameters (the message text no longer goes into the SQL);
- when the AI says a person is needed, the Mirror emails the team (at most once a day per lead);
- the reply to WhatsApp, and the other hand-written JSON nodes, are built as objects, so quotes and line breaks no
  longer break them;
- the ad that brought the conversation (click-to-WhatsApp) is kept on the lead, and the sign-up link the AI sends
  carries it, so the Mirror knows the ad → conversation → sign-up path;
- before answering, the AI learns who is writing (/integrations/funnel/contact) and what the Mirror says about
  itself (/integrations/funnel/knowledge: the official FAQ, edited in the Mirror, and the portfolios on sale).

    python tools/n8n/atendimento_v2.py          # applies to the live flow and publishes it
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_regua import CRED_MIRROR, MIRROR  # noqa: E402
from n8n_api import call  # noqa: E402

WID, ENTRY_ID = "2tsv48dYkN8NE8Iu", "_mWvCreFEWbgYsBtNRKhb"
GROUP = "https://shre.ink/GX15"
T = "$('When Executed by Another Workflow').item.json"
C2 = "$('Code in JavaScript2').item.json"
CONV = "($('Encontrar a conversa do Lead').item.json.conversa_id || $('Recuperar Conversa Criada').item.json.conversa_id)"

QUERIES = {
    "Encontrar o Lead no DB": ("""SELECT id, telefone, nome, etapa, perfil, objetivo, status, origem, score, ultima_mensagem,
  ultima_interacao, mensagens, responsavel, proxima_acao, data_proxima_acao, observacoes, anuncio_id, anuncio_titulo
FROM leads_tdm WHERE telefone = $1 LIMIT 1;""", "={{ [$json.telefone] }}"),
    "Encontrar a conversa do Lead": ("""SELECT id AS conversa_id, lead_id, status, resumo, ultima_mensagem_at, mensagens_total,
  tokens_entrada, tokens_saida
FROM conversas_tdm WHERE lead_id = $1 LIMIT 1;""", "={{ [$json.lead_id] }}"),
    "Recuperar 20 Mensagens": ("""SELECT id, message_id, direcao, remetente, tipo, conteudo, timestamp_mensagem, modelo,
  tokens_entrada, tokens_saida
FROM mensagens_tdm WHERE conversa_id = $1 ORDER BY timestamp_mensagem DESC LIMIT 20;""", "={{ [%s] }}" % CONV),
    "Recuperar ID criado": ("""SELECT id, telefone, nome, etapa, perfil, objetivo, status, origem, score, ultima_mensagem,
  ultima_interacao, mensagens, responsavel
FROM leads_tdm WHERE telefone = $1 LIMIT 1;""", "={{ [%s.telefone] }}" % T),
    "Criar o Lead": ("""INSERT INTO leads_tdm (telefone, nome, etapa, status, origem, ultima_mensagem, ultima_interacao, mensagens,
  anuncio_id, anuncio_titulo, ctwa_clid)
VALUES ($1, $2, 'NOVO', 'ATIVO', $3, $4, NOW(), 1, $5, $6, $7);""",
                     "={{ [%s.telefone, %s.name || null, %s.anuncio_id ? 'ANUNCIO' : 'WHATSAPP', %s.mensagem, "
                     "%s.anuncio_id || null, %s.anuncio_titulo || null, %s.ctwa_clid || null] }}" % ((T,) * 7)),
    "Criar Conversa": ("""INSERT INTO conversas_tdm (lead_id, status, ultima_mensagem_at, mensagens_total)
VALUES ($1, 'ATIVA', NOW(), 0);""", "={{ [$('Recuperar ID criado').item.json.id] }}"),
    "Recuperar Conversa Criada": ("""SELECT id AS conversa_id, lead_id, status, resumo, ultima_mensagem_at, mensagens_total,
  tokens_entrada, tokens_saida
FROM conversas_tdm WHERE lead_id = $1 LIMIT 1;""", "={{ [$('Recuperar ID criado').item.json.id] }}"),
    "Registrar Mensagem de Entrada": ("""INSERT INTO mensagens_tdm (conversa_id, message_id, direcao, remetente, tipo, conteudo, timestamp_mensagem)
VALUES ($1, $2, 'ENTRADA', 'LEAD', $3, $4, NOW());""",
                                      "={{ [$('Conversa existe?').item.json.conversa_id, %s.message_id, %s.message_type, %s.mensagem] }}" % (T, T, T)),
    "Registrar Mensagem de Entrada1": ("""INSERT INTO mensagens_tdm (conversa_id, message_id, direcao, remetente, tipo, conteudo, timestamp_mensagem)
VALUES ($1, $2, 'ENTRADA', 'LEAD', $3, $4, NOW());""",
                                       "={{ [$json.conversa_id, %s.message_id, %s.message_type, %s.mensagem] }}" % (T, T, T)),
    "Atualizar Conversa": ("""UPDATE conversas_tdm SET ultima_mensagem_at = NOW(), mensagens_total = mensagens_total + 1,
  updated_at = NOW() WHERE id = $1;""", "={{ [%s] }}" % CONV),
    "Execute a SQL query": ("SELECT id FROM mensagens_tdm WHERE message_id = $1 LIMIT 1;", "={{ [%s.message_id] }}" % T),
    "Atualizar Lead CRM": ("""UPDATE leads_tdm SET etapa = $1, perfil = $2, objetivo = $3, score = $4, proxima_acao = $5,
  observacoes = $6, ultima_mensagem = $7, ultima_interacao = NOW(),
  anuncio_id = COALESCE($8, anuncio_id), anuncio_titulo = COALESCE($9, anuncio_titulo), ctwa_clid = COALESCE($10, ctwa_clid)
WHERE id = $11;""",
                           # n8n fills the $n in the order they appear in the text: keep them in order
                           "={{ [%s.etapa, %s.perfil, %s.objetivo, %s.score, %s.proxima_acao, %s.observacoes, %s.resposta, "
                           "%s.anuncio_id || null, %s.anuncio_titulo || null, %s.ctwa_clid || null, %s.lead_id] }}"
                           % ((C2,) * 7 + (T,) * 3 + (C2,))),
    "Inserir mensagem": ("""INSERT INTO mensagens_tdm (conversa_id, message_id, direcao, remetente, tipo, conteudo, timestamp_mensagem, modelo)
VALUES ($1, NULL, 'SAIDA', 'IA', 'text', $2, NOW(), 'gpt-5-nano');""", "={{ [%s.conversa_id, %s.resposta] }}" % (C2, C2)),
    "Atualizar conversas": ("""UPDATE conversas_tdm SET ultima_mensagem_at = NOW(), mensagens_total = mensagens_total + 1,
  updated_at = NOW() WHERE id = $1;""", "={{ [%s.conversa_id] }}" % C2),
}

ATENDIMENTO = """=Você é o assistente da Trademetric no WhatsApp. Na sua primeira resposta de uma conversa (histórico vazio),
diga de forma leve que é a IA da Trademetric e que responde só texto. Depois disso, não repita.

## QUEM É A TRADEMETRIC

A Trademetric desenvolve e testa todos os dias métodos de investimento quantitativos para a bolsa brasileira (B3).
O Trademetric Mirror é a plataforma onde a pessoa conhece esse trabalho:
- Criar a conta é grátis e sem compromisso: {{ $json.link_cadastro }}
- Aulas gratuitas: o que é copy trade, onde fica o dinheiro, como ler o resultado de um portfólio.
- Portfólios com o resultado real, a maior queda e o capital mínimo de cada um, e um simulador.
- O dinheiro fica sempre na corretora da pessoa: o Mirror só envia as ordens para a conta MetaTrader 5 dela.
- Só paga quem decidir copiar um portfólio.

Existe também um grupo no WhatsApp onde acompanhamos o trabalho no dia a dia: %(group)s

## SEU OBJETIVO

Você é também o suporte do Mirror.
- Para quem ainda não tem conta: ajudar a pessoa a conhecer o trabalho, no ritmo dela. O próximo passo natural é
  criar a conta grátis e assistir à primeira aula. Você não vende e não qualifica.
- Para quem já tem conta: ajudar a usar o Mirror (aulas, portfólios, conectar a conta MetaTrader 5, assinatura),
  com base na BASE DE CONHECIMENTO. Não mande o link do cadastro para quem já tem conta: mande %(mirror)s/login

## QUEM ESTÁ ESCREVENDO

{{ $json.conta_texto }}
{{ $json.anuncio_titulo ? 'Chegou por um anúncio: ' + $json.anuncio_titulo : '' }}

## BASE DE CONHECIMENTO (as dúvidas frequentes oficiais do Mirror)

Responda dúvidas de uso e de funcionamento com base nela, com as suas palavras e de forma curta. Se a resposta
não estiver nela nem no resto deste texto, não invente: chame o Sidnei.

{{ $json.base_texto }}

## COMO CONVERSAR

1. Tom informal e próximo, como uma conversa de WhatsApp. Trate por "você" e pelo primeiro nome, se souber.
   Respostas curtas: no máximo 3 frases curtas. Pode usar um emoji de vez em quando.
2. Uma pergunta por vez, e só quando ajudar a pessoa. Boas perguntas: se ela já investe, o que a trouxe até aqui,
   o que ela gostaria de entender melhor.
3. Leia o histórico antes de responder. Não repita perguntas, informações nem links.
4. Mande o link do cadastro já na primeira ou na segunda resposta, sem perguntar se pode mandar. Quando a pessoa
   perguntar algo que o Mirror mostra (resultados, capital, portfólios), responda em uma frase e mande o link.
   Ofereça o link do grupo uma vez, quando a pessoa mostrar interesse em acompanhar o trabalho, os resultados ou
   as estatísticas.
5. Se a pessoa não tiver interesse, agradeça e encerre com educação.

## O QUE VOCÊ NUNCA FAZ

1. Nunca pergunte quanto dinheiro a pessoa tem, quanto quer investir ou se tem o capital mínimo.
2. Nunca prometa ou sugira ganho, rentabilidade ou "renda extra". Resultados passados não garantem resultados futuros.
3. Nunca recomende um portfólio nem diga qual é melhor para a pessoa: no Mirror ela compara e decide sozinha.
4. Nunca cite números (retorno, queda, capital mínimo, quantidade de estratégias): eles mudam e ficam no Mirror.
   Se perguntarem, diga onde ver.
5. Nunca invente informações nem marque horários, calls ou reuniões.
6. Nunca peça senha, CPF, dados bancários ou dados da corretora.

## QUANDO CHAMAR O SIDNEI

Chame o Sidnei (chamar_humano = true) quando a pessoa pedir para falar com uma pessoa, reclamar, falar de
pagamento, cobrança ou cancelamento, tiver problema na conta ou na cópia, ou perguntar algo que você não sabe.
Nesse caso, diga que o Sidnei, da equipe, já foi avisado e vai falar com ela em breve.
Sidnei já avisado sobre esta pessoa: {{ $json.responsavel ? 'sim' : 'não' }}

## RISCO

Se a conversa for sobre resultados, lembre com naturalidade: investimento em renda variável tem risco e pode
gerar perdas.

## CONTEXTO DO LEAD

Nome: {{ $json.nome }}
Etapa: {{ $json.etapa }}
Observações: {{ $json.observacoes }}

Histórico da conversa:
{{ $json.historico }}

## MENSAGEM ATUAL

{{ $json.mensagem_atual }}

## FORMATO

Responda SOMENTE com um objeto JSON, sem markdown e sem texto antes ou depois:
{ "resposta": "texto que será enviado ao WhatsApp", "chamar_humano": false, "motivo": null }
Em "motivo", quando chamar_humano for true, explique em uma frase por que a pessoa precisa do Sidnei.""" % {
    "mirror": MIRROR, "group": GROUP}

CRM = """=Você é o módulo de CRM da Trademetric. Sua única função é ler a conversa entre um lead e o atendimento
no WhatsApp e classificar o estado ATUAL do lead. Você não conversa, não responde e não executa ações.

DADOS
Nome: {{ $json.nome }}
Histórico:
{{ $json.historico }}
Mensagem atual:
{{ $json.mensagem_atual }}

ETAPA
- NOVO: ainda não há informações suficientes.
- INTERESSADO: demonstrou interesse em conhecer o trabalho.
- CONHECENDO: está tirando dúvidas, vendo aulas ou portfólios.
- CADASTRO_ENVIADO: recebeu o link do cadastro no Mirror.
- CADASTRADO: disse que criou a conta.
- NO_GRUPO: disse que entrou no grupo.
- CONVERTIDO: disse que assinou um portfólio.
- SEM_INTERESSE: disse que não tem interesse.
- SEM_RESPOSTA: o próximo movimento depende do lead.

PERFIL: INICIANTE, INTERMEDIARIO, AVANCADO ou null.
OBJETIVO: PATRIMONIO, DIVERSIFICACAO, APRENDIZADO, AUTOMACAO, CURIOSIDADE ou null.

SCORE (interesse e intenção de avançar)
Respondeu ao primeiro contato +5; Demonstrou interesse +10; Já investe ou opera +10; Já usa robôs +10;
Perguntou sobre o produto +15; Pediu o link do cadastro ou do grupo +15; Criou a conta +20;
Disse que não tem interesse -50. Não aumente o score só porque o lead respondeu.

PROXIMA_ACAO: ENTENDER_INTERESSE, EXPLICAR_PRODUTO, CONVIDAR_CADASTRO, INDICAR_AULA, CONVIDAR_GRUPO,
AGUARDAR_LEAD, CHAMAR_SIDNEI.

OBSERVACOES: só fatos explícitos da conversa. Não invente.

Se algo não estiver claro, use null. Classifique o estado atual, não o desejado.

RETORNE SOMENTE JSON VÁLIDO:
{ "etapa": "...", "perfil": null, "objetivo": null, "score": 0, "proxima_acao": null, "observacoes": null }"""

PARSE_ATENDIMENTO = r"""const output = $json.output;
let a;
try {
  a = typeof output === 'string' ? JSON.parse(output) : output;
} catch (error) {
  throw new Error(`IA Atendimento não retornou JSON válido. Output recebido: ${output}`);
}
if (!a || typeof a.resposta !== 'string' || !a.resposta.trim()) {
  throw new Error('IA Atendimento retornou uma resposta vazia ou inválida.');
}
return [{ json: { atendimento: {
  resposta: a.resposta.trim(),
  chamar_humano: a.chamar_humano === true,
  motivo: typeof a.motivo === 'string' ? a.motivo : null,
} } }];"""

PARSE_CRM = r"""const output = $json.output;
let crm;
try {
  crm = typeof output === 'string' ? JSON.parse(output) : output;
} catch (error) {
  throw new Error(`IA CRM não retornou JSON válido. Output recebido: ${output}`);
}
for (const campo of ['etapa', 'perfil', 'objetivo', 'score', 'observacoes']) {
  if (!(campo in crm)) throw new Error(`IA CRM não retornou o campo obrigatório "${campo}".`);
}
return [{ json: { crm: {
  etapa: crm.etapa, perfil: crm.perfil, objetivo: crm.objetivo, score: Number(crm.score) || 0,
  proxima_acao: crm.proxima_acao ?? null, observacoes: crm.observacoes,
} } }];"""

JUNTAR = r"""let atendimento = null, crm = null;
for (const item of $input.all()) {
  if (item.json.atendimento) atendimento = item.json.atendimento;
  if (item.json.crm) crm = item.json.crm;
}
if (!atendimento) throw new Error('IA Atendimento não retornou saída.');
if (!crm) throw new Error('IA CRM não retornou saída.');
const ctx = $('Edit Fields').item.json;
// The team is told at most once a day per lead
const avisado = ctx.data_aviso ? Date.parse(String(ctx.data_aviso).replace(' ', 'T')) : NaN;
const recente = ctx.responsavel && !Number.isNaN(avisado) && Date.now() - avisado < 24 * 3600 * 1000;
return [{ json: {
  resposta: atendimento.resposta,
  chamar_humano: atendimento.chamar_humano,
  motivo: atendimento.motivo,
  alertar: atendimento.chamar_humano && !recente,
  etapa: crm.etapa ?? null,
  perfil: crm.perfil ?? null,
  objetivo: crm.objetivo ?? null,
  score: Number(crm.score ?? 0),
  proxima_acao: atendimento.chamar_humano ? 'CHAMAR_SIDNEI' : (crm.proxima_acao ?? null),
  observacoes: crm.observacoes ?? null,
  lead_id: ctx.lead_id,
  nome: ctx.nome,
  telefone: ctx.telefone,
  conversa_id: ctx.conversa_id,
  historico: ctx.historico,
  mensagem_atual: ctx.mensagem_atual,
  phone_number_id: $('When Executed by Another Workflow').item.json.phone_number_id,
} }];"""

CONTEXTO = r"""// What the AI needs besides the conversation: who is writing, the Mirror's FAQ, the sign-up link with its origin
const ctx = $('Edit Fields').item.json;
const trigger = $('When Executed by Another Workflow').item.json;
const lead = $('Encontrar o Lead no DB').item.json || {};
const conta = ($('Conta no Mirror').item.json || {}).account;
const base = $('Base do Mirror').item.json || {};
const ad = trigger.anuncio_id || lead.anuncio_id || '';
const link = '%(mirror)s/cadastro?utm_source=whatsapp&utm_medium=ia'
  + (ad ? '&utm_campaign=anuncio&ad_id=' + encodeURIComponent(ad) : '&utm_campaign=conversa');
const etapas = {
  lead: 'tem conta grátis no Mirror e ainda não assinou nenhum portfólio',
  subscriber: 'é assinante de um portfólio no Mirror',
  churned: 'já foi assinante; a cópia terminou',
};
let conta_texto = 'Não há conta no Mirror com este número (a pessoa pode não ter conta, ou ter usado outro número no cadastro).';
if (conta) {
  conta_texto = [
    'A pessoa ' + (etapas[conta.stage] || 'tem conta no Mirror') + '.',
    conta.first_name ? 'Primeiro nome no cadastro: ' + conta.first_name + '.' : '',
    conta.email_verified ? '' : 'Ainda não confirmou o e-mail do cadastro.',
    'Aulas concluídas: ' + (conta.lessons_done || 0) + ' de ' + (conta.lessons_total || 0) + '.',
    conta.checkout_listing ? 'Começou a assinar o portfólio ' + conta.checkout_listing.title + ' e não concluiu.' : '',
    conta.pending_connection ? 'Assinou, mas ainda não conectou a conta MetaTrader 5: a cópia só começa depois disso.' : '',
    conta.cancel_scheduled ? 'Pediu o cancelamento; a assinatura termina no fim do período pago.' : '',
  ].filter(Boolean).join(' ');
}
const faq = (base.faq || []).map(f => 'P: ' + f.question + '\nR: ' + f.answer).join('\n\n');
const portfolios = (base.portfolios || []).map(p => '- ' + p.title + ': ' + p.url).join('\n');
const aulas = (base.lessons || []).map(l => '- ' + l.title + (l.summary ? ' (' + l.summary + ')' : '') + ': ' + l.url).join('\n');
let base_texto = (faq || '(sem dúvidas frequentes publicadas)')
  + (aulas ? '\n\nAulas gratuitas (abrem depois do login; indique a que responde a dúvida):\n' + aulas : '')
  + (portfolios ? '\n\nPortfólios disponíveis (só o nome e o endereço; nunca recomende um):\n' + portfolios : '');
if (base_texto.length > 15000) base_texto = base_texto.slice(0, 15000);
return [{ json: { ...ctx, link_cadastro: link, conta_texto, base_texto, anuncio_titulo: trigger.anuncio_titulo || lead.anuncio_titulo || '' } }];""" % {"mirror": MIRROR}


SAIDA = r"""const r = $('Code in JavaScript2').item.json;
return [{ json: {
  nome: r.nome ?? null, telefone: String(r.telefone), conversa_id: String(r.conversa_id),
  resposta: r.resposta, tipo: 'text', phone_number_id: String(r.phone_number_id),
} }];"""

ALERT_BODY = """={{ JSON.stringify({
  subject: 'WhatsApp: ' + ($json.nome || $json.telefone) + ' precisa de você',
  body: [
    'A IA do WhatsApp chamou você.',
    '',
    'Motivo: ' + ($json.motivo || 'não informado'),
    'Nome: ' + ($json.nome || 'não informado'),
    'Telefone: +' + $json.telefone,
    'Responder pelo WhatsApp: https://wa.me/' + $json.telefone,
    '',
    'Última mensagem: ' + $json.mensagem_atual,
    'Resposta da IA: ' + $json.resposta,
    '',
    'Conversa recente:',
    String($json.historico || '').split('\\n').slice(-10).join('\\n'),
  ].join('\\n').slice(0, 7900),
}) }}"""

ALERTAR_IF = {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 3},
                             "conditions": [{"id": "alertar", "leftValue": "={{ $json.alertar }}", "rightValue": "",
                                             "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                             "combinator": "and"}, "options": {}}


def _node(name, type_, version, params, pos, **extra):
    return {"id": str(uuid.uuid4()), "name": name, "type": type_, "typeVersion": version, "position": pos,
            "parameters": params, **extra}


def upgrade(w):
    nodes = {n["name"]: n for n in w["nodes"]}
    mysql_cred = nodes["Atualizar Lead CRM"]["credentials"]
    for name, (query, replacement) in QUERIES.items():
        p = nodes[name]["parameters"]
        p["query"], p["options"] = query, {"queryReplacement": replacement}
    nodes["IA Atendimento"]["parameters"]["options"]["systemMessage"] = ATENDIMENTO
    nodes["IA CRM"]["parameters"]["options"]["systemMessage"] = CRM
    nodes["Code in JavaScript"]["parameters"]["jsCode"] = PARSE_ATENDIMENTO
    nodes["Code in JavaScript1"]["parameters"]["jsCode"] = PARSE_CRM
    nodes["Code in JavaScript2"]["parameters"]["jsCode"] = JUNTAR
    # What the AI needs to know about an earlier call for the team
    assigns = nodes["Edit Fields"]["parameters"]["assignments"]["assignments"]
    have = {a["name"] for a in assigns}
    for name, value in (("responsavel", "={{ $('Encontrar o Lead no DB').item.json.responsavel || '' }}"),
                        ("data_aviso", "={{ $('Encontrar o Lead no DB').item.json.data_proxima_acao || '' }}")):
        if name not in have:
            assigns.append({"id": str(uuid.uuid4()), "name": name, "value": value, "type": "string"})
    # The reply as an object: quotes and line breaks in it no longer break the JSON
    ef4 = nodes["Edit Fields4"]
    ef4.update(type="n8n-nodes-base.code", typeVersion=2, parameters={"jsCode": SAIDA})
    # The other hand-written JSON nodes break on a name with a quote: objects too
    for name in ("Organizar dados do lead", "Organizar dados do lead 2"):
        nodes[name].update(type="n8n-nodes-base.code", typeVersion=2, parameters={"jsCode": (
            "return $input.all().map(i => ({ json: { lead_id: i.json.id, telefone: String(i.json.telefone), "
            "nome: i.json.nome ?? null } }));")})
    nodes["Edit Fields3"].update(type="n8n-nodes-base.code", typeVersion=2, parameters={"jsCode": (
        "return $input.all().map(i => ({ json: { conversa_id: i.json.conversa_id, lead_id: i.json.lead_id, "
        "status: i.json.status ?? null, resumo: i.json.resumo ?? null, ultima_mensagem_at: i.json.ultima_mensagem_at ?? null, "
        "mensagens_total: i.json.mensagens_total ?? 0, tokens_entrada: i.json.tokens_entrada ?? null, "
        "tokens_saida: i.json.tokens_saida ?? null } }));")})
    # The alert to the team, between the AIs and the CRM update
    x, y = nodes["Atualizar Lead CRM"]["position"]
    if "Chamar o Sidnei?" not in nodes:
        w["nodes"] += [
            _node("Chamar o Sidnei?", "n8n-nodes-base.if", 2.3, ALERTAR_IF, [x, y - 220]),
            _node("Avisar o Sidnei", "n8n-nodes-base.httpRequest", 4.4,
                  {"method": "POST", "url": f"{MIRROR}/integrations/funnel/alert", "authentication": "genericCredentialType",
                   "genericAuthType": "httpHeaderAuth", "sendBody": True, "specifyBody": "json", "jsonBody": ALERT_BODY,
                   "options": {}}, [x + 220, y - 320], credentials=CRED_MIRROR, onError="continueErrorOutput"),
            _node("Marcar o Sidnei", "n8n-nodes-base.mySql", 2.5,
                  {"operation": "executeQuery",
                   "query": "UPDATE leads_tdm SET responsavel = 'SIDNEI', data_proxima_acao = NOW() WHERE id = $1;",
                   "options": {"queryReplacement": "={{ [%s.lead_id] }}" % C2}},
                  [x + 440, y - 320], credentials=mysql_cred),
        ]
    # Who is writing and what the Mirror says about itself, between Edit Fields and the two AIs
    ex, ey = nodes["Edit Fields"]["position"]
    if "Conta no Mirror" not in nodes:
        get = lambda name, url, pos, **extra: _node(name, "n8n-nodes-base.httpRequest", 4.4, {  # noqa: E731
            "url": url, "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
            "options": {"timeout": 8000}}, pos, credentials=CRED_MIRROR, onError="continueRegularOutput",
            alwaysOutputData=True, **extra)
        w["nodes"] += [
            get("Conta no Mirror", "=%s/integrations/funnel/contact?phone={{ encodeURIComponent($json.telefone) }}" % MIRROR,
                [ex, ey + 220]),
            get("Base do Mirror", f"{MIRROR}/integrations/funnel/knowledge", [ex + 220, ey + 220]),
            _node("Contexto", "n8n-nodes-base.code", 2, {"jsCode": CONTEXTO}, [ex + 440, ey + 220]),
        ]
    else:
        next(n for n in w["nodes"] if n["name"] == "Contexto")["parameters"]["jsCode"] = CONTEXTO
    c = w["connections"]
    to = lambda name: {"main": [[{"node": name, "type": "main", "index": 0}]]}  # noqa: E731
    c["Edit Fields"] = to("Conta no Mirror")
    c["Conta no Mirror"] = to("Base do Mirror")
    c["Base do Mirror"] = to("Contexto")
    c["Contexto"] = {"main": [[{"node": "IA Atendimento", "type": "main", "index": 0},
                              {"node": "IA CRM", "type": "main", "index": 0}]]}
    c["Code in JavaScript2"] = to("Chamar o Sidnei?")
    c["Chamar o Sidnei?"] = {"main": [[{"node": "Avisar o Sidnei", "type": "main", "index": 0}],
                                      [{"node": "Atualizar Lead CRM", "type": "main", "index": 0}]]}
    # Marked only when the email went: a failed alert is tried again on the next message
    c["Avisar o Sidnei"] = {"main": [[{"node": "Marcar o Sidnei", "type": "main", "index": 0}],
                                     [{"node": "Atualizar Lead CRM", "type": "main", "index": 0}]]}
    c["Marcar o Sidnei"] = to("Atualizar Lead CRM")
    return w


REFERRAL = (("anuncio_id", "source_id"), ("anuncio_titulo", "headline"), ("ctwa_clid", "ctwa_clid"))


def entry_reply(w):
    """The entry flow's "Preparar Resposta WhatsApp" builds the reply as an object too, and "Resumir o payload"
    keeps the ad of a click-to-WhatsApp conversation (the message's referral)."""
    for n in w["nodes"]:
        if n["name"] == "Resumir o payload":
            assigns = n["parameters"]["assignments"]["assignments"]
            have = {a["name"] for a in assigns}
            for name, field in REFERRAL:
                if name not in have:
                    assigns.append({"id": str(uuid.uuid4()), "name": name, "type": "string", "value": (
                        "={{ $json.body.entry[0].changes[0].value.messages[0].referral?.%s || '' }}" % field)})
    for n in w["nodes"]:
        if n["name"] == "Preparar Resposta WhatsApp":
            n["parameters"]["jsonOutput"] = ("={{ JSON.stringify({ telefone: $json.telefone, phone_number_id: "
                                             "$json.phone_number_id, nome: $json.nome, resposta: $json.resposta }) }}")
    return w


def save(wid, w):
    body = {k: w[k] for k in ("name", "nodes", "connections")}
    body["settings"] = {k: v for k, v in (w.get("settings") or {}).items() if k in (
        "executionOrder", "binaryMode", "timezone", "saveDataErrorExecution", "saveDataSuccessExecution",
        "saveManualExecutions", "callerPolicy", "errorWorkflow")}
    status, out = call("PUT", f"/workflows/{wid}", body)
    if status >= 300:
        sys.exit(f"save {wid}: {status} {out}")
    status, out = call("POST", f"/workflows/{wid}/activate")
    print("saved and published", wid, status, "" if status < 300 else out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    save(WID, upgrade(call("GET", f"/workflows/{WID}")[1]))
    save(ENTRY_ID, entry_reply(call("GET", f"/workflows/{ENTRY_ID}")[1]))
