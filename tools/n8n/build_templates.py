"""Builds "TDM Funil - Enviar templates para a Meta": run once by hand in n8n, it submits the funnel's two WhatsApp
templates for Meta's approval (WhatsApp Manager shows their status). Nothing runs by itself.

    python tools/n8n/build_templates.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_regua import CRED_META, GRAPH, MIRROR, link, node  # noqa: E402
from n8n_api import call  # noqa: E402

NAME = "TDM Funil - Enviar templates para a Meta"
WABA_ID = "1431361915509418"

TEMPLATES = [
    {"name": "tdm_boas_vindas", "language": "pt_BR", "category": "UTILITY", "components": [{"type": "BODY", "text": (
        "Olá! Sua conta no Trademetric Mirror foi criada.\n\n"
        "Para começar, assista à primeira aula da área educacional: ela mostra como o copy trade funciona e onde fica "
        f"o seu dinheiro.\n{MIRROR}/client/education\n\n"
        "Para não receber mais mensagens por aqui, responda SAIR.")}]},
    {"name": "tdm_checkout_pendente", "language": "pt_BR", "category": "MARKETING", "components": [{"type": "BODY", "text": (
        "Olá, {{1}}! Você começou a contratação do portfólio {{2}} e não concluiu. "
        "Se ficou alguma dúvida, é só responder esta mensagem.\n\n"
        f"Para retomar de onde parou: {MIRROR}/assinar/{{{{3}}}}\n\n"
        "Resultados passados não garantem resultados futuros. Para não receber mais mensagens, responda SAIR."),
        "example": {"body_text": [["Maria", "Tendência no Índice", "tendencia-no-indice"]]}}]},
]


def build():
    nodes = [
        node("Executar à mão", "n8n-nodes-base.manualTrigger", 1, {}, [0, 0]),
        node("Templates", "n8n-nodes-base.code", 2,
             {"jsCode": "return %s.map(t => ({ json: t }));" % json.dumps(TEMPLATES, ensure_ascii=False)}, [220, 0]),
        node("Enviar para aprovação", "n8n-nodes-base.httpRequest", 4.4,
             {"method": "POST", "url": f"{GRAPH}/{WABA_ID}/message_templates", "authentication": "genericCredentialType",
              "genericAuthType": "httpBearerAuth", "sendBody": True, "specifyBody": "json",
              "jsonBody": "={{ JSON.stringify($json) }}", "options": {"response": {"response": {"neverError": True}}}},
             [440, 0], CRED_META),
    ]
    return {"name": NAME, "nodes": nodes, "settings": {"executionOrder": "v1"},
            "connections": {"Executar à mão": link("Templates"), "Templates": link("Enviar para aprovação")}}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wf = build()
    status, existing = call("GET", "/workflows?limit=250")
    match = next((w for w in (existing or {}).get("data", []) if w["name"] == NAME), None)
    status, out = call("PUT", f"/workflows/{match['id']}", wf) if match else call("POST", "/workflows", wf)
    print(status, out.get("id") if isinstance(out, dict) else out)
    for t in TEMPLATES:
        print("\n---", t["name"], t["category"], "\n" + t["components"][0]["text"])
