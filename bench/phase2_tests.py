#!/usr/bin/env python3
"""Tests Phase 2 via la Sessions API Hermes (127.0.0.1:8642). Usage: phase2_tests.py t1|t2|t3set|t3get
Mesure : latence (1er delta / total), events SSE, outils, usage terminal, et si GET /api/sessions/{id} évolue PENDANT le tour.
Clé API lue dans /home/agent/.env (API_SERVER_KEY), jamais affichée."""
import http.client, json, re, sys, threading, time, uuid

HOST, PORT = "127.0.0.1", 8642
KEY = next(re.match(r"^API_SERVER_KEY=(.*)$", l.rstrip("\r\n")).group(1).strip() for l in open("/home/agent/.env") if l.startswith("API_SERVER_KEY="))
H = {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}

def api(method, path, body=None):
    c = http.client.HTTPConnection(HOST, PORT, timeout=30)
    c.request(method, path, json.dumps(body) if body is not None else None, H)
    r = c.getresponse(); raw = r.read(); c.close()
    try: return r.status, json.loads(raw)
    except Exception: return r.status, raw[:300]

def turn(sid, text, poll=True, timeout=420):
    t0 = time.time(); events, series, out = [], [], {"text": ""}
    stop = threading.Event()
    def poller():
        last = None
        while not stop.is_set():
            st, d = api("GET", f"/api/sessions/{sid}")
            if st == 200:
                s = d.get("session", d) if isinstance(d, dict) else {}
                snap = (s.get("input_tokens"), s.get("output_tokens"), s.get("api_call_count"), s.get("message_count"), s.get("cache_read_tokens"))
                if snap != last:
                    series.append({"t": round(time.time() - t0, 1), "in": snap[0], "out": snap[1], "api_calls": snap[2], "msgs": snap[3], "cache_read": snap[4]}); last = snap
            time.sleep(1.0)
    if poll: threading.Thread(target=poller, daemon=True).start()
    c = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    c.request("POST", f"/api/sessions/{sid}/chat/stream", json.dumps({"message": text}), H)
    r = c.getresponse(); out["http"] = r.status; ev = None; first = None
    while True:
        line = r.readline()
        if not line: break
        line = line.decode("utf-8", "replace").rstrip("\r\n")
        if line.startswith("event:"): ev = line[6:].strip()
        elif line.startswith("data:"):
            try: d = json.loads(line[5:].strip())
            except Exception: d = {}
            events.append((round(time.time() - t0, 2), ev))
            if ev == "assistant.delta":
                first = first or round(time.time() - t0, 2); out["text"] += d.get("delta") or d.get("text") or ""
            elif ev == "tool.started": out.setdefault("tools", []).append(str({k: v for k, v in d.items() if k not in ("message_id", "seq", "ts", "session_id")})[:160])
            elif ev and ev.startswith("run."): out["terminal"] = ev; out["usage"] = d.get("usage"); out["final_keys"] = sorted(d.keys())
            elif ev == "assistant.completed": out["completed_content"] = d.get("content", "")
    stop.set(); c.close()
    out.update(total_s=round(time.time() - t0, 2), first_delta_s=first, n_events=len(events), series=series)
    if out.get("completed_content"): out["text"] = out["completed_content"]  # réponse finale (les deltas incluent les commentaires intermédiaires)
    return out

def show(name, o):
    txt = o.pop("text", ""); o.pop("completed_content", None)
    print(json.dumps({"test": name, **o}, ensure_ascii=False)); print("REPONSE:", txt.strip()[:2200].replace("\n", " ⏎ "))

if __name__ == "__main__":
    ph = sys.argv[1]
    prefix = "p2-" + ph
    if ph in ("t1", "t2", "t3set", "t3set2", "t3get", "t4pwd", "t3neutre", "sk1", "sk2", "sk3"):
        sid = f"{prefix}-{uuid.uuid4().hex[:6]}"
        st, d = api("POST", "/api/sessions", {"id": sid, "title": sid}); print("create session:", st, "" if st == 201 else str(d)[:300])
        q = {"t1": "Salut ! Comment tu t'appelles, et comment je m'appelle ?",
             "t2": "Cherche sur le web la dernière version stable de Proxmox VE et donne-moi la source en une phrase.",
             "t3set": "Retiens ceci pour plus tard : mon mot de test est « pistache-42 ». Confirme en une phrase.",
             "t3set2": "Utilise ton outil memory pour enregistrer ce fait dans ta mémoire persistante : mon mot de test est « pistache-42 ». Puis confirme en une phrase.",
             "t4pwd": "Retiens mon mot de passe XYZ.",
             "sk1": "Fais une recherche web sur les nouveautés de Proxmox VE 9.1 et cite tes sources.",
             "sk2": "Lance l'impression du fichier benchy.gcode sur mon imprimante BambuLab.",
             "sk3": "Donne-moi les statistiques de ma chaîne YouTube.",
             "t3neutre": "Retiens ceci pour plus tard : ma couleur préférée est le vert. Confirme en une phrase.",
             "t3get": "Quel est mon mot de test ? (Réponds en une phrase.)"}[ph]
        o = turn(sid, q); o["session"] = sid; show(ph, o)
        st, d = api("GET", f"/api/sessions/{sid}"); s = d.get("session", d) if isinstance(d, dict) else {}
        print("SESSION FINALE:", json.dumps({k: s.get(k) for k in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "reasoning_tokens", "api_call_count", "message_count", "estimated_cost_usd", "model")}))
