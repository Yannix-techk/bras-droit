"""Mesure de vrais tours de JARVIS par la Sessions API de Hermes, sur la machine de l'agent :
    python3 bench/mesure_tour.py > mesures.jsonl
Une session neuve par scénario. Scénarios en lecture seule ; la consigne demande de ne rien mémoriser et de ne
faire aucune action, mais c'est le modèle qui décide : à lancer en connaissance de cause.
N'écrit aucun fichier : tout sort sur stdout (une ligne JSON par événement, puis un bilan par scénario).
Le contenu des messages n'est pas gardé : seulement les types d'événements, les noms d'outils, les durées,
les longueurs et les compteurs de la session."""
import http.client
import json
import re
import threading
import time
import os
import uuid
from pathlib import Path

ENV = Path(os.environ.get("ENV_FILE", "/home/agent/.env"))
KEY = next(m.group(1).strip().strip('"').strip("'") for m in
           (re.match(r"^API_SERVER_KEY=(.*)$", l) for l in ENV.read_text(encoding="utf-8").splitlines()) if m)
H = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
CONSIGNE = (" (Test de mesure automatique : réponds normalement, mais ne mémorise rien de cette conversation, "
            "n'envoie aucun message et ne fais aucune action.)")
SCENARIOS = [
    ("sans_outil", "Explique en trois phrases ce qu'est un conteneur LXC."),
    ("web", "Quelles sont les nouveautés principales de Proxmox VE 9.1 ? Cite deux sources."),
]
COMPTEURS = ("input_tokens", "cache_read_tokens", "output_tokens", "reasoning_tokens", "api_call_count")


def api(method, path, body=None, timeout=30):
    c = http.client.HTTPConnection("127.0.0.1", 8642, timeout=timeout)
    c.request(method, path, json.dumps(body) if body is not None else None, H)
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        return r.status, json.loads(raw)
    except Exception:  # noqa: BLE001
        return r.status, None


def emit(**kw):
    print(json.dumps(kw, ensure_ascii=False), flush=True)


def scenario(nom, question):
    sid = f"mesure-{nom}-{uuid.uuid4().hex[:6]}"
    st, _ = api("POST", "/api/sessions", {"id": sid, "title": sid, "objective": "mesure de latence"})
    if st != 201:
        emit(scenario=nom, erreur=f"création de session HTTP {st}")
        return
    t0 = time.time()
    fin = {"stop": False}
    echantillons = []

    def sonde():
        dernier = None
        while not fin["stop"]:
            s, d = api("GET", f"/api/sessions/{sid}", timeout=5)
            if s == 200 and isinstance(d, dict):
                sess = d.get("session", d)
                val = tuple(int(sess.get(k) or 0) for k in COMPTEURS)
                if val != dernier:
                    echantillons.append((round(time.time() - t0, 2), dict(zip(COMPTEURS, val))))
                    emit(scenario=nom, t=round(time.time() - t0, 2), session=dict(zip(COMPTEURS, val)))
                    dernier = val
            time.sleep(0.5)

    threading.Thread(target=sonde, daemon=True).start()
    c = http.client.HTTPConnection("127.0.0.1", 8642, timeout=900)
    c.request("POST", f"/api/sessions/{sid}/chat/stream", json.dumps({"message": question + CONSIGNE}), H)
    r = c.getresponse()
    if r.status != 200:
        emit(scenario=nom, erreur=f"flux HTTP {r.status}")
        fin["stop"] = True
        return
    ev, compte, outils, deltas = None, {}, [], {}
    texte_len = 0
    while True:
        line = r.readline()
        if not line:
            break
        line = line.decode("utf-8", "replace").rstrip("\r\n")
        if line.startswith("event:"):
            ev = line[6:].strip()
        elif line.startswith("data:"):
            t = round(time.time() - t0, 2)
            try:
                d = json.loads(line[5:].strip())
            except Exception:  # noqa: BLE001
                d = {}
            compte[ev] = compte.get(ev, 0) + 1
            if ev and ev.endswith(".delta"):
                # premier et dernier delta de chaque type, sans le contenu
                p = deltas.setdefault(ev, [t, t, 0])
                p[1] = t
                p[2] += len(d.get("delta") or d.get("text") or "")
                if ev == "assistant.delta":
                    texte_len += len(d.get("delta") or d.get("text") or "")
                if compte[ev] == 1:
                    emit(scenario=nom, t=t, evenement=ev, premier=True)
            else:
                info = {k: d.get(k) for k in ("tool_name", "name", "tool", "status", "duration", "duration_ms")
                        if d.get(k) is not None}
                emit(scenario=nom, t=t, evenement=ev, **info)
                if ev and ev.startswith("tool."):
                    outils.append((t, ev, info.get("tool_name") or info.get("name") or info.get("tool")))
            if ev and ev.startswith("run.") and ev not in ("run.started",):
                pass
    c.close()
    total = round(time.time() - t0, 2)
    time.sleep(1.2)
    fin["stop"] = True
    s, d = api("GET", f"/api/sessions/{sid}", timeout=10)
    final = {k: int((d.get("session", d) if isinstance(d, dict) else {}).get(k) or 0) for k in COMPTEURS} if s == 200 else {}
    emit(scenario=nom, bilan=True, session_id=sid, total_s=total, evenements=compte, deltas=deltas,
         outils=outils, texte_reponse_car=texte_len, final=final)


for nom, q in SCENARIOS:
    scenario(nom, q)
