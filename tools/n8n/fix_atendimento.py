"""Fixes in "TDM - Atendimento IA" so a message gets through it end to end (it had never run before 09/12/2026):
the look-ups that find nothing (a new lead, a new conversation, a new message) let the flow go on instead of
stopping it, the two Ifs read an absent id as empty, and the incoming message is logged under the conversation found
earlier (the duplicate check had replaced the item). Idempotent.

    python tools/n8n/fix_atendimento.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from n8n_api import call  # noqa: E402

WID = "2tsv48dYkN8NE8Iu"
LOOKUPS = ("Encontrar o Lead no DB", "Encontrar a conversa do Lead", "Execute a SQL query")
IFS = {"Encontrou o Lead?": ("={{ $json.id.toString() }}", "={{ String($json.id ?? '') }}"),
       "Conversa existe?": ("={{ $json.conversa_id.toString() }}", "={{ String($json.conversa_id ?? '') }}")}


def fix(w):
    for n in w["nodes"]:
        if n["name"] in LOOKUPS:
            n["alwaysOutputData"] = True
        if n["name"] in IFS:
            old, new = IFS[n["name"]]
            for c in n["parameters"]["conditions"]["conditions"]:
                if c["leftValue"] == old:
                    c["leftValue"] = new
        if n["name"] == "Registrar Mensagem de Entrada":
            n["parameters"]["query"] = n["parameters"]["query"].replace(
                "{{ $json.conversa_id }}", "{{ $('Conversa existe?').item.json.conversa_id }}")
    return w


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    status, w = call("GET", f"/workflows/{WID}")
    fix(w)
    body = {k: w[k] for k in ("name", "nodes", "connections")}
    body["settings"] = {k: v for k, v in (w.get("settings") or {}).items() if k in ("executionOrder", "binaryMode", "timezone",
                        "saveDataErrorExecution", "saveDataSuccessExecution", "saveManualExecutions", "callerPolicy", "errorWorkflow")}
    print("save", call("PUT", f"/workflows/{WID}", body)[0], "| publish", call("POST", f"/workflows/{WID}/activate")[0])
