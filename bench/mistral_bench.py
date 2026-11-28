#!/usr/bin/env python3
"""Mini banc Mistral (offre gratuite, plafond dur 10 $/mois) : Medium 3.5 vs Large 3.

- 1 appel court par modèle avec un outil factice (vérifie le tool calling) : ~150 tokens.
- Clé lue depuis /home/agent/.env (lignes KEY=VALUE uniquement), jamais affichée.
- 429 : retry avec backoff exponentiel (Retry-After respecté), puis erreur claire. Chaque 429 est compté.
- Coût = usage réel x tarif public ($/M tokens, mistral.ai/pricing/api, relevé le 2026-09-21).
"""
import json, os, re, sys, time, urllib.request, urllib.error

BASE = "https://api.mistral.ai/v1"
PRICES = {  # (entrée, sortie) en $ par million de tokens
    "mistral-medium-2604": (1.5, 7.5),   # = Medium 3.5 ; limites workspace annoncées : 20k TPM, 1 req/s
    "mistral-large-2512": (0.5, 1.5),    # Large 3 (25-12) ; limites workspace annoncées : 250k TPM, 1 req/s
}
MAX_RETRIES, BACKOFF0, BACKOFF_MAX = 4, 2.0, 30.0

def load_key(path=os.environ.get("ENV_FILE", "/home/agent/.env")):
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^MISTRAL_API_KEY=(.*)$", line.rstrip("\r\n"))
        if m:
            return m.group(1).strip().strip("'\"")
    sys.exit("MISTRAL_API_KEY absente (ligne KEY=VALUE) dans " + path)

def call(key, payload, stats):
    delay = BACKOFF0
    for attempt in range(MAX_RETRIES + 1):
        req = urllib.request.Request(BASE + "/chat/completions", json.dumps(payload).encode(),
                                     {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                stats["429"] += 1
                if attempt == MAX_RETRIES:
                    sys.exit(f"429 persistant après {MAX_RETRIES} retries (offre gratuite : limite de débit). Réessaie plus tard.")
                wait = float(e.headers.get("Retry-After") or delay)
                print(f"  429 (essai {attempt+1}) -> attente {wait:.0f}s", flush=True)
                time.sleep(min(wait, BACKOFF_MAX)); delay = min(delay * 2, BACKOFF_MAX)
            elif e.code in (500, 502, 503, 504) and attempt < MAX_RETRIES:
                time.sleep(delay); delay = min(delay * 2, BACKOFF_MAX)
            else:
                body = e.read()[:200].decode("utf-8", "replace")
                if e.code in (400, 404, 422): return {"error": f"HTTP {e.code} : {body}"}
                sys.exit(f"HTTP {e.code} : {body}")

def main():
    key = load_key()
    tools = [{"type": "function", "function": {"name": "get_lxc_status",
              "description": "Donne l'état d'un conteneur LXC Proxmox.",
              "parameters": {"type": "object", "properties": {"vmid": {"type": "integer"}}, "required": ["vmid"]}}}]
    total, out = 0.0, []
    for model, (pin, pout) in PRICES.items():
        stats = {"429": 0}
        t0 = time.time()
        r = call(key, {"model": model, "max_tokens": 80, "tools": tools, "tool_choice": "auto",
                       "messages": [{"role": "user", "content": "Le conteneur 109 tourne-t-il ? Utilise l'outil."}]}, stats)
        if "error" in r:
            row = {"model": model, "error": r["error"], "cost_usd": 0.0, "http_429": stats["429"]}; out.append(row); print(json.dumps(row, ensure_ascii=False)); continue
        msg = r["choices"][0]["message"]; u = r["usage"]
        cost = (u["prompt_tokens"] * pin + u["completion_tokens"] * pout) / 1e6
        total += cost
        row = {"model": model, "tool_call": bool(msg.get("tool_calls")), "args": [c["function"]["arguments"] for c in msg.get("tool_calls") or []],
               "in": u["prompt_tokens"], "out": u["completion_tokens"], "cost_usd": round(cost, 6),
               "latency_s": round(time.time() - t0, 2), "http_429": stats["429"]}
        out.append(row); print(json.dumps(row, ensure_ascii=False))
    print(f"TOTAL ${total:.6f}")

if __name__ == "__main__":
    main()
