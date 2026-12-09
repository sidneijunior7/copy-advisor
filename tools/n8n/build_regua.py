"""Builds the n8n workflow "TDM Funil - Régua" from decidir.js and creates it (or updates it, by name) in the n8n
of N8N_URL, always INACTIVE: whoever reviews the texts turns it on in n8n.

    python tools/n8n/build_regua.py            # create or update in n8n
    python tools/n8n/build_regua.py --dry-run  # only write regua.json

Every half hour (8h-21h Brasília, the rule is in decidir.js): reads the Mirror's snapshot, refreshes funil_contatos
(what the WhatsApp attendant may look up by phone), picks the due messages and sends them, the emails through the
Mirror and the WhatsApp templates through Meta, logging each one in funil_envios so it never goes twice.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from n8n_api import call  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "TDM Funil - Régua"
MIRROR = "https://mirror.trademetric.com.br"
PHONE_NUMBER_ID = "1283153511542330"  # The WhatsApp number of the TDM Atendimento IA
GRAPH = "https://graph.facebook.com/v26.0"
CRED_MIRROR = {"httpHeaderAuth": {"id": "kwdIPc63AhRyl7TC", "name": "Mirror Funil (X-Funnel-Key)"}}
CRED_META = {"httpBearerAuth": {"id": "tCOsDnDvUljNcpuV", "name": "Bearer - Meta Access Token"}}
CRED_MYSQL = {"mySql": {"id": "rYZRVLn3mWKCRYBA", "name": "MySQL account"}}


def node(name, typ, ver, params, pos, cred=None, **extra):
    n = {"name": name, "type": typ, "typeVersion": ver, "position": pos, "parameters": params, **extra}
    if cred:
        n["credentials"] = cred
    return n


def code(name, js, pos, mode="runOnceForAllItems"):
    params = {"jsCode": js} if mode == "runOnceForAllItems" else {"mode": mode, "jsCode": js}
    return node(name, "n8n-nodes-base.code", 2, params, pos)


def mysql(name, query, pos, replacement=None, **extra):
    options = {"queryReplacement": replacement} if replacement else {}
    return node(name, "n8n-nodes-base.mySql", 2.5, {"operation": "executeQuery", "query": query, "options": options},
                pos, CRED_MYSQL, **extra)


def link(*names):
    return {"main": [[{"node": n, "type": "main", "index": 0} for n in names]]}


CONTATOS_JS = r"""// The snapshot as rows of funil_contatos (MySQL DATETIME in UTC)
const dt = iso => (iso ? iso.replace('T', ' ').replace('Z', '').slice(0, 19) : null);
const users = $('Buscar clientes').first().json.users || [];
const o = (u, a, b) => {
  const x = u.origin || {};
  return [x[a], b ? x[b] : null].filter(Boolean).join(' / ').slice(0, 150) || null;
};
return users.map(u => ({ json: { row: [
  u.id, u.first_name || null, u.phone || null, u.whatsapp_opt_in ? 1 : 0, u.emails_stopped ? 1 : 0, u.stage,
  u.lessons_done || 0, u.lessons_total || 0, dt(u.checkout_started_at), u.checkout_listing ? u.checkout_listing.title : null,
  dt(u.subscribed_at), u.pending_connection ? 1 : 0, dt(u.churned_at), dt(u.created_at),
  // Where the client came from (the Mirror keeps the campaign of the sign-up link)
  o(u, 'source', 'medium'), o(u, 'campaign'), o(u, 'ad_id', 'content'),
] } }));"""

UPSERT = """INSERT INTO funil_contatos (user_id, nome, telefone, whatsapp_opt_in, emails_parados, etapa, aulas_feitas,
  aulas_total, checkout_em, checkout_portfolio, assinou_em, falta_conectar, cancelou_em, cadastro_em, origem,
  origem_campanha, origem_anuncio)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17)
ON DUPLICATE KEY UPDATE nome = VALUES(nome), telefone = VALUES(telefone), whatsapp_opt_in = VALUES(whatsapp_opt_in),
  emails_parados = VALUES(emails_parados), etapa = VALUES(etapa), aulas_feitas = VALUES(aulas_feitas),
  aulas_total = VALUES(aulas_total), checkout_em = VALUES(checkout_em), checkout_portfolio = VALUES(checkout_portfolio),
  assinou_em = VALUES(assinou_em), falta_conectar = VALUES(falta_conectar), cancelou_em = VALUES(cancelou_em),
  cadastro_em = VALUES(cadastro_em), origem = VALUES(origem), origem_campanha = VALUES(origem_campanha),
  origem_anuncio = VALUES(origem_anuncio), atualizado_em = NOW()"""

LIMPEZA = """DELETE FROM funil_contatos WHERE atualizado_em < NOW() - INTERVAL 120 DAY"""

REGISTRO_EMAIL_JS = r"""// The Mirror's answer: sent, or a reason that makes trying again useless (stopped, no_user). Anything else
// (email off, the Mirror down) is not logged, so the next run tries again
const rows = [];
$input.all().forEach((item, i) => {
  const src = $('Decidir envios').itemMatching(i).json;
  const r = item.json;
  if (r.sent === true) rows.push([src.user_id, src.passo, src.canal, 'enviado', null]);
  else if (r.reason === 'stopped' || r.reason === 'no_user') rows.push([src.user_id, src.passo, src.canal, r.reason, null]);
});
return rows.map(row => ({ json: { row } }));"""

REGISTRO_WPP_JS = r"""// Meta's answer: the message id when it took it. An error is not logged (the next run tries again inside the
// rule's window); it shows in the execution
const rows = [];
$input.all().forEach((item, i) => {
  const src = $('Decidir envios').itemMatching(i).json;
  const m = item.json.messages;
  if (m && m[0] && m[0].id) rows.push([src.user_id, src.passo, src.canal, 'enviado', String(m[0].id).slice(0, 255)]);
});
return rows.map(row => ({ json: { row } }));"""

REGISTRAR = """INSERT INTO funil_envios (user_id, passo, canal, status, detalhe) VALUES ($1, $2, $3, $4, $5)
ON DUPLICATE KEY UPDATE status = VALUES(status), detalhe = VALUES(detalhe), enviado_em = NOW()"""

WPP_BODY = """={{ JSON.stringify({
  messaging_product: 'whatsapp',
  to: $json.phone,
  type: 'template',
  template: {
    name: $json.template,
    language: { code: 'pt_BR' },
    components: $json.params.length ? [{ type: 'body', parameters: $json.params.map(t => ({ type: 'text', text: String(t) })) }] : []
  }
}) }}"""

IF_EMAIL = {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 3},
                           "conditions": [{"id": "canal-email", "leftValue": "={{ $json.canal }}", "rightValue": "email",
                                           "operator": {"type": "string", "operation": "equals"}}],
                           "combinator": "and"}, "options": {}}


def build():
    decidir = open(os.path.join(HERE, "decidir.js"), encoding="utf-8").read()
    nodes = [
        node("A cada 30 minutos", "n8n-nodes-base.scheduleTrigger", 1.2,
             {"rule": {"interval": [{"field": "minutes", "minutesInterval": 30}]}}, [0, 0]),
        node("Testar agora", "n8n-nodes-base.manualTrigger", 1, {}, [0, 200]),
        node("Buscar clientes", "n8n-nodes-base.httpRequest", 4.4,
             {"url": f"{MIRROR}/integrations/funnel/users", "authentication": "genericCredentialType",
              "genericAuthType": "httpHeaderAuth", "sendQuery": True,
              "queryParameters": {"parameters": [{"name": "days", "value": "30"}]}, "options": {}},
             [240, 100], CRED_MIRROR),
        code("Linhas de contato", CONTATOS_JS, [480, -100]),
        mysql("Atualizar funil_contatos", UPSERT, [720, -100], replacement="={{ $json.row }}"),
        mysql("Limpar contatos antigos", LIMPEZA, [960, -100], executeOnce=True),
        mysql("Já enviados", "SELECT user_id, passo, canal FROM funil_envios", [480, 200],
              executeOnce=True, alwaysOutputData=True),
        code("Decidir envios", decidir, [720, 200]),
        node("É email?", "n8n-nodes-base.if", 2.3, IF_EMAIL, [960, 200]),
        node("Enviar email pelo Mirror", "n8n-nodes-base.httpRequest", 4.4,
             {"method": "POST", "url": f"{MIRROR}/integrations/funnel/email", "authentication": "genericCredentialType",
              "genericAuthType": "httpHeaderAuth", "sendBody": True, "specifyBody": "json",
              "jsonBody": "={{ JSON.stringify({ user_id: $json.user_id, subject: $json.subject, body: $json.body }) }}",
              "options": {"batching": {"batch": {"batchSize": 5, "batchInterval": 1000}}}},
             [1200, 100], CRED_MIRROR, onError="continueRegularOutput"),
        node("Enviar WhatsApp (template)", "n8n-nodes-base.httpRequest", 4.4,
             {"method": "POST", "url": f"{GRAPH}/{PHONE_NUMBER_ID}/messages", "authentication": "genericCredentialType",
              "genericAuthType": "httpBearerAuth", "sendBody": True, "specifyBody": "json", "jsonBody": WPP_BODY,
              "options": {"batching": {"batch": {"batchSize": 5, "batchInterval": 1000}}}},
             [1200, 300], CRED_META, onError="continueRegularOutput"),
        code("Resultado do email", REGISTRO_EMAIL_JS, [1440, 100]),
        code("Resultado do WhatsApp", REGISTRO_WPP_JS, [1440, 300]),
        mysql("Registrar envio", REGISTRAR, [1680, 200], replacement="={{ $json.row }}"),
    ]
    connections = {
        "A cada 30 minutos": link("Buscar clientes"),
        "Testar agora": link("Buscar clientes"),
        "Buscar clientes": link("Linhas de contato", "Já enviados"),
        "Linhas de contato": link("Atualizar funil_contatos"),
        "Atualizar funil_contatos": link("Limpar contatos antigos"),
        "Já enviados": link("Decidir envios"),
        "Decidir envios": link("É email?"),
        "É email?": {"main": [[{"node": "Enviar email pelo Mirror", "type": "main", "index": 0}],
                              [{"node": "Enviar WhatsApp (template)", "type": "main", "index": 0}]]},
        "Enviar email pelo Mirror": link("Resultado do email"),
        "Enviar WhatsApp (template)": link("Resultado do WhatsApp"),
        "Resultado do email": link("Registrar envio"),
        "Resultado do WhatsApp": link("Registrar envio"),
    }
    return {"name": NAME, "nodes": nodes, "connections": connections,
            "settings": {"executionOrder": "v1", "timezone": "America/Sao_Paulo", "saveDataSuccessExecution": "all"}}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wf = build()
    json.dump(wf, open(os.path.join(HERE, "regua.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if "--dry-run" in sys.argv:
        print("regua.json written")
        sys.exit()
    status, existing = call("GET", "/workflows?limit=250")
    match = next((w for w in (existing or {}).get("data", []) if w["name"] == NAME), None)
    if match:
        if match.get("active") and "--publish" not in sys.argv:
            sys.exit("The workflow is active: pass --publish to update and publish it")
        status, out = call("PUT", f"/workflows/{match['id']}", wf)
        if status < 300 and match.get("active"):
            status, out = call("POST", f"/workflows/{match['id']}/activate")
            print("published", status)
    else:
        status, out = call("POST", "/workflows", wf)
    print(status, out.get("id") if isinstance(out, dict) else out)
