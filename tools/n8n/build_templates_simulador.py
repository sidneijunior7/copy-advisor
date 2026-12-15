"""Builds "TDM Funil - Enviar templates do Ambiente de Testes para a Meta": run once by hand in n8n, it submits the three
WhatsApp templates of the Ambiente de Testes for Meta's approval (WhatsApp Manager shows their status). Nothing runs by
itself, and this script only creates the workflow: it does not submit anything.

    python tools/n8n/build_templates_simulador.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_regua import CRED_META, GRAPH, MIRROR, link, node  # noqa: E402
from n8n_api import call  # noqa: E402
from build_templates import WABA_ID  # noqa: E402

NAME = "TDM Funil - Enviar templates do Ambiente de Testes para a Meta"
PANEL = f"{MIRROR}/client/simulador"
LEAVE = "Para não receber mais mensagens, responda SAIR."
SIMULATION = "Simulação, sem dinheiro real; resultados passados não garantem resultados futuros."

TEMPLATES = [
    {"name": "sim_inicio", "language": "pt_BR", "category": "UTILITY", "components": [{"type": "BODY", "text": (
        "Oi, {{1}}! Sua simulação do portfólio {{2}} começou. Vamos avisar aqui no fechamento de cada dia em que o "
        f"robô operar.\n\nAcompanhe: {PANEL}\n\n{SIMULATION} {LEAVE}"),
        "example": {"body_text": [["Maria", "Tendência no Índice"]]}}]},
    {"name": "sim_fechamento_dia", "language": "pt_BR", "category": "MARKETING", "components": [{"type": "BODY", "text": (
        "Fechamento de hoje da sua simulação do portfólio {{1}}: {{2}} operações, resultado de {{3}}. "
        f"Saldo simulado: {{{{4}}}}.\n\nDetalhes: {PANEL}\n\n{SIMULATION} {LEAVE}"),
        "example": {"body_text": [["Tendência no Índice", "3", "R$ 120,00", "R$ 5.120,00"]]}}]},
    {"name": "sim_relatorio", "language": "pt_BR", "category": "UTILITY", "components": [{"type": "BODY", "text": (
        "Oi, {{1}}! Sua simulação do portfólio {{2}} terminou. O relatório com o seu resultado está pronto.\n\n"
        f"Veja aqui: {PANEL}\n\n{SIMULATION} {LEAVE}"),
        "example": {"body_text": [["Maria", "Tendência no Índice"]]}}]},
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
