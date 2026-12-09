"""Builds "TDM Funil - SAIR": a sub-workflow for the WhatsApp entry (Workflow de Validação API WhatsApp) to call
before the AI attendant. When the message is SAIR (or PARAR, STOP, CANCELAR), it takes the consent back in the
Mirror, answers that it is done, and returns handled = true so the caller skips the AI; otherwise it returns the
message's fields as they came, with handled = false.

    python tools/n8n/build_sair.py

Input (passthrough, the same fields "Resumir o payload" sets): telefone, mensagem, phone_number_id.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_regua import CRED_META, CRED_MIRROR, GRAPH, MIRROR, link, node  # noqa: E402
from n8n_api import call  # noqa: E402

NAME = "TDM Funil - SAIR"
WORDS = ["sair", "parar", "stop", "cancelar", "descadastrar"]

IS_SAIR = {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 3},
                          "conditions": [{"id": "e-sair", "leftValue":
                                          "={{ %s.includes(($json.mensagem || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').trim().toLowerCase().replace(/[^a-z]/g, '')) }}" % str(WORDS).replace("'", '"'),
                                          "rightValue": "", "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                          "combinator": "and"}, "options": {}}

REPLY = ("={{ JSON.stringify({ messaging_product: 'whatsapp', to: $('Entrada').item.json.telefone, type: 'text', text: { body: "
         "'Pronto: você não vai mais receber nossas mensagens automáticas por aqui. Se quiser falar com a gente, é só escrever.' } }) }}")


def build():
    nodes = [
        node("Entrada", "n8n-nodes-base.executeWorkflowTrigger", 1.2, {"inputSource": "passthrough"}, [0, 0]),
        node("É SAIR?", "n8n-nodes-base.if", 2.3, IS_SAIR, [220, 0]),
        node("Tirar consentimento no Mirror", "n8n-nodes-base.httpRequest", 4.4,
             {"method": "POST", "url": f"{MIRROR}/integrations/funnel/whatsapp-optout", "authentication": "genericCredentialType",
              "genericAuthType": "httpHeaderAuth", "sendBody": True, "specifyBody": "json",
              "jsonBody": "={{ JSON.stringify({ phone: $json.telefone }) }}", "options": {}},
             [460, -100], CRED_MIRROR, onError="continueRegularOutput"),
        node("Confirmar ao lead", "n8n-nodes-base.httpRequest", 4.4,
             {"method": "POST", "url": f"={GRAPH}/{{{{ $('Entrada').item.json.phone_number_id }}}}/messages",
              "authentication": "genericCredentialType", "genericAuthType": "httpBearerAuth", "sendBody": True,
              "specifyBody": "json", "jsonBody": REPLY, "options": {}},
             [700, -100], CRED_META, onError="continueRegularOutput"),
        node("Tratado", "n8n-nodes-base.set", 3.4, {"mode": "raw", "jsonOutput": '={ "handled": true }', "options": {}}, [940, -100]),
        # The message as it came, so the caller hands it on to the AI attendant unchanged
        node("Não é SAIR", "n8n-nodes-base.code", 2,
             {"jsCode": "return $input.all().map(i => ({ json: { ...i.json, handled: false } }));"}, [460, 120]),
    ]
    connections = {
        "Entrada": link("É SAIR?"),
        "É SAIR?": {"main": [[{"node": "Tirar consentimento no Mirror", "type": "main", "index": 0}],
                            [{"node": "Não é SAIR", "type": "main", "index": 0}]]},
        "Tirar consentimento no Mirror": link("Confirmar ao lead"),
        "Confirmar ao lead": link("Tratado"),
    }
    return {"name": NAME, "nodes": nodes, "connections": connections, "settings": {"executionOrder": "v1"}}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wf = build()
    status, existing = call("GET", "/workflows?limit=250")
    match = next((w for w in (existing or {}).get("data", []) if w["name"] == NAME), None)
    status, out = call("PUT", f"/workflows/{match['id']}", wf) if match else call("POST", "/workflows", wf)
    print(status, out.get("id") if isinstance(out, dict) else out)
