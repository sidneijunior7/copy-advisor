"""Small client for the n8n public API, reading N8N_URL and N8N_API_KEY from the environment (the .env).

    python tools/n8n/n8n_api.py GET /workflows
    python tools/n8n/n8n_api.py POST /workflows file.json
"""
import json
import os
import sys
import urllib.error
import urllib.request


def call(method, path, body=None):
    url = os.environ["N8N_URL"].rstrip("/") + "/api/v1" + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"X-N8N-API-KEY": os.environ["N8N_API_KEY"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:1000]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    body = json.load(open(sys.argv[3], encoding="utf-8")) if len(sys.argv) > 3 else None
    status, out = call(sys.argv[1], sys.argv[2], body)
    print(status)
    print(json.dumps(out, ensure_ascii=False, indent=1)[:4000] if not isinstance(out, str) else out)
