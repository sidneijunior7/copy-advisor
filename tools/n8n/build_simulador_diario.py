"""Builds the n8n workflow "TDM Funil - Fechamento do Ambiente de Testes" and creates it (or updates it, by name) in the
n8n of N8N_URL, always INACTIVE: whoever turns it on does it in n8n, after Meta approves the template sim_fechamento_dia.

    python tools/n8n/build_simulador_diario.py            # create or update in n8n
    python tools/n8n/build_simulador_diario.py --dry-run  # only write simulador_diario.json

Monday to Friday at 18h (Brasília): reads from the Mirror the running simulations of clients who agreed to WhatsApp and
had trades closed that day, sends each one the template sim_fechamento_dia through Meta and logs it in funil_envios, so
a second run on the same day never repeats it. A client with several simulations gets one message per simulation.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_regua import (CRED_META, CRED_MIRROR, GRAPH, MIRROR, PHONE_NUMBER_ID, REGISTRAR, REGISTRO_WPP_JS, WPP_BODY,  # noqa: E402
                         code, link, mysql, node)
from n8n_api import call  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "TDM Funil - Fechamento do Ambiente de Testes"
TEMPLATE = "sim_fechamento_dia"

# The day's message of each simulation: portfolio, trades, result and balance, in the simulation's own currency
DECIDIR_JS = r"""// One WhatsApp per running simulation with trades closed today, once a day
const sims = $('Buscar fechamentos').first().json.simulations || [];
const done = new Set($('Já enviados hoje').all().map(i => i.json.passo).filter(Boolean));
const today = new Date(Date.now() - 3 * 3600 * 1000).toISOString().slice(2, 10).replace(/-/g, '');  // Brasília, YYMMDD
const money = (v, currency) => {
  try { return new Intl.NumberFormat('pt-BR', { style: 'currency', currency }).format(v).replace(/\u00a0/g, ' '); }
  catch (e) { return `${currency} ${v.toFixed(2)}`; }
};
const out = [];
for (const s of sims) {
  const passo = `simdia_${s.simulation_id}_${today}`;
  if (!s.phone || done.has(passo)) continue;
  out.push({ json: {
    user_id: s.user_id, passo, canal: 'whatsapp', phone: s.phone, template: 'sim_fechamento_dia',
    params: [s.portfolio, s.trades, money(s.net, s.currency), money(s.balance, s.currency)],
  } });
}
return out;"""

SENT_TODAY = "SELECT passo FROM funil_envios WHERE passo LIKE 'simdia\\_%' AND enviado_em > NOW() - INTERVAL 2 DAY"


def build():
    nodes = [
        node("Seg a sex, 18h", "n8n-nodes-base.scheduleTrigger", 1.2,
             {"rule": {"interval": [{"field": "cronExpression", "expression": "0 18 * * 1-5"}]}}, [0, 0]),
        node("Executar à mão", "n8n-nodes-base.manualTrigger", 1, {}, [0, 200]),
        node("Buscar fechamentos", "n8n-nodes-base.httpRequest", 4.4,
             {"url": f"{MIRROR}/integrations/funnel/simulations/daily", "authentication": "genericCredentialType",
              "genericAuthType": "httpHeaderAuth", "options": {}}, [240, 100], CRED_MIRROR),
        mysql("Já enviados hoje", SENT_TODAY, [480, 100], executeOnce=True, alwaysOutputData=True),
        code("Decidir envios", DECIDIR_JS, [720, 100]),
        node("Enviar WhatsApp (template)", "n8n-nodes-base.httpRequest", 4.4,
             {"method": "POST", "url": f"{GRAPH}/{PHONE_NUMBER_ID}/messages", "authentication": "genericCredentialType",
              "genericAuthType": "httpBearerAuth", "sendBody": True, "specifyBody": "json", "jsonBody": WPP_BODY,
              "options": {"batching": {"batch": {"batchSize": 5, "batchInterval": 1000}}}},
             [960, 100], CRED_META, onError="continueRegularOutput"),
        code("Resultado do WhatsApp", REGISTRO_WPP_JS, [1200, 100]),
        mysql("Registrar envio", REGISTRAR, [1440, 100], replacement="={{ $json.row }}"),
    ]
    connections = {
        "Seg a sex, 18h": link("Buscar fechamentos"),
        "Executar à mão": link("Buscar fechamentos"),
        "Buscar fechamentos": link("Já enviados hoje"),
        "Já enviados hoje": link("Decidir envios"),
        "Decidir envios": link("Enviar WhatsApp (template)"),
        "Enviar WhatsApp (template)": link("Resultado do WhatsApp"),
        "Resultado do WhatsApp": link("Registrar envio"),
    }
    return {"name": NAME, "nodes": nodes, "connections": connections,
            "settings": {"executionOrder": "v1", "timezone": "America/Sao_Paulo", "saveDataSuccessExecution": "all"}}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wf = build()
    json.dump(wf, open(os.path.join(HERE, "simulador_diario.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if "--dry-run" in sys.argv:
        print("simulador_diario.json written")
        sys.exit()
    status, existing = call("GET", "/workflows?limit=250")
    match = next((w for w in (existing or {}).get("data", []) if w["name"] == NAME), None)
    if match and match.get("active"):
        sys.exit("The workflow is active: turn it off in n8n before updating it")
    status, out = call("PUT", f"/workflows/{match['id']}", wf) if match else call("POST", "/workflows", wf)
    print(status, out.get("id") if isinstance(out, dict) else out)
