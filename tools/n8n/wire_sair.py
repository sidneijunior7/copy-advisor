"""Puts "TDM Funil - SAIR" in the live WhatsApp entry ("Workflow de Validação API WhatsApp"), between "Resumir o
payload" and the AI attendant: SAIR is answered there; any other message goes on to the AI as before. Idempotent.

    python tools/n8n/wire_sair.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_regua import node  # noqa: E402
from n8n_api import call  # noqa: E402

ENTRY_ID = "_mWvCreFEWbgYsBtNRKhb"
SAIR_ID = "WEpuBKdf1CYCpbt2"
CALL_SAIR, GO_ON = "Call 'TDM Funil - SAIR'", "Seguir para a IA?"
AI = "Call 'TDM - Atendimento IA'"

GO_ON_PARAMS = {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 3},
                               "conditions": [{"id": "nao-tratado", "leftValue": "={{ $json.handled }}", "rightValue": "",
                                               "operator": {"type": "boolean", "operation": "false", "singleValue": True}}],
                               "combinator": "and"}, "options": {}}


def wire(wf):
    names = {n["name"] for n in wf["nodes"]}
    if CALL_SAIR in names:
        return False
    x, y = next(n["position"] for n in wf["nodes"] if n["name"] == "Resumir o payload")
    wf["nodes"].append(node(CALL_SAIR, "n8n-nodes-base.executeWorkflow", 1.3, {
        "workflowId": {"__rl": True, "value": SAIR_ID, "mode": "list", "cachedResultName": "TDM Funil - SAIR"},
        "workflowInputs": {"mappingMode": "defineBelow", "value": {}, "matchingColumns": [], "schema": [],
                           "attemptToConvertTypes": False, "convertFieldsToString": True}, "options": {}}, [x, y + 200]))
    wf["nodes"].append(node(GO_ON, "n8n-nodes-base.if", 2.3, GO_ON_PARAMS, [x + 208, y + 200]))
    c = wf["connections"]
    c["Resumir o payload"] = {"main": [[{"node": CALL_SAIR, "type": "main", "index": 0}]]}
    c[CALL_SAIR] = {"main": [[{"node": GO_ON, "type": "main", "index": 0}]]}
    c[GO_ON] = {"main": [[{"node": AI, "type": "main", "index": 0}], []]}
    return True


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    status, wf = call("GET", f"/workflows/{ENTRY_ID}")
    if not wire(wf):
        sys.exit("Already wired")
    body = {k: wf[k] for k in ("name", "nodes", "connections")}
    body["settings"] = {k: v for k, v in (wf.get("settings") or {}).items() if k in ("executionOrder", "binaryMode", "timezone",
                        "saveDataErrorExecution", "saveDataSuccessExecution", "saveManualExecutions", "callerPolicy", "errorWorkflow")}
    status, out = call("PUT", f"/workflows/{ENTRY_ID}", body)
    print(status, "" if status < 300 else out)
    st, w = call("GET", f"/workflows/{ENTRY_ID}")
    print("active:", w.get("active"), "| Resumir ->", [c["node"] for c in w["connections"]["Resumir o payload"]["main"][0]])
