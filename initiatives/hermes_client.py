"""Client Hermes Sessions API avec application du max_cost :
- refus avant si dernier run identique était en error répété (verrou),
- stop pendant : polling GET /api/sessions/{id}, arrêt via POST /v1/runs/{run_id}/stop
  si api_call_count > max_api_calls ou durée > max_duration_s,
- comptabilité après : tokens réels = input + cache_read + output + reasoning ;
  si > max_tokens -> RunResult.status = 'over_budget' (informatif ; la coupe pendant est le vrai garde-fou).
Options (job tour) : stop_on_tokens coupe aussi pendant le tour sur max_tokens ; abort() est
interrogé chaque seconde et arrête le tour s'il renvoie une raison ; on_tool reçoit chaque
événement tool.started (tool_name, preview, args)."""
import http.client
import json
import logging
import threading
import time
import uuid
from typing import Callable, Optional

from . import settings
from .models import RunResult

log = logging.getLogger("initiatives.hermes")


def _headers() -> dict:
    key = settings.get("API_SERVER_KEY")
    if not key:
        raise RuntimeError("API_SERVER_KEY absent du .env")
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _api(method: str, path: str, body: dict | None = None, timeout: float = 30.0):
    host, port = settings.HERMES_API
    c = http.client.HTTPConnection(host, port, timeout=timeout)
    c.request(method, path, json.dumps(body) if body is not None else None, _headers())
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        return r.status, json.loads(raw)
    except Exception:  # noqa: BLE001
        return r.status, raw[:400]


def _stop_run(run_id: str) -> None:
    try:
        st, d = _api("POST", f"/v1/runs/{run_id}/stop")
        log.info("stop run %s -> HTTP %s", run_id, st)
    except Exception as e:  # noqa: BLE001
        log.warning("stop run %s : %s", run_id, type(e).__name__)


def run_turn(objective: str, message: str, *, max_tokens: int, max_duration_s: float,
             max_api_calls: int, session_title: str | None = None,
             stop_on_tokens: bool = False,
             abort: Callable[[], Optional[str]] | None = None,
             on_tool: Callable[[dict], None] | None = None) -> RunResult:
    """Exécute 1 message sur 1 session neuve. Retourne un RunResult complet."""
    sid = f"init-{session_title or 'run'}-{uuid.uuid4().hex[:6]}"
    t0 = time.time()

    st, d = _api("POST", "/api/sessions", {"id": sid, "title": sid, "objective": objective})
    if st != 201:
        return RunResult(status="error", reason=f"create_session HTTP {st}", duration_s=time.time() - t0, session_id=sid)

    # Guard pendant : thread qui poll GET /api/sessions/{id}. run_id_ref est rempli
    # par la boucle SSE (chaque event porte "run_id" dans son payload) : les GET ne l'exposent pas.
    stop_flag = {"stop": False, "reason": "", "stopped_at": 0.0}
    run_id_ref: dict[str, Optional[str]] = {"run_id": None}

    def _try_stop() -> None:
        rid = run_id_ref["run_id"]
        if not rid:
            log.warning("stop demande mais run_id inconnu (aucun evenement SSE recu)")
            return
        _stop_run(rid)
        stop_flag["stopped_at"] = time.time()

    def watchdog():
        while not stop_flag["stop"]:
            elapsed = time.time() - t0
            if elapsed > max_duration_s:
                stop_flag["stop"] = True
                stop_flag["reason"] = f"duration>{max_duration_s}s"
                break
            ss, dd = _api("GET", f"/api/sessions/{sid}", timeout=5)
            if ss == 200 and isinstance(dd, dict):
                sess = dd.get("session", dd)
                ac = int(sess.get("api_call_count") or 0)
                if max_api_calls and ac > max_api_calls:
                    stop_flag["stop"] = True
                    stop_flag["reason"] = f"api_calls={ac}>{max_api_calls}"
                    break
                tk = sum(int(sess.get(k) or 0) for k in
                         ("input_tokens", "cache_read_tokens", "output_tokens", "reasoning_tokens"))
                if stop_on_tokens and max_tokens and tk > max_tokens:
                    stop_flag["stop"] = True
                    stop_flag["reason"] = f"tokens={tk}>{max_tokens}"
                    break
            if abort:
                why = abort()
                if why:
                    stop_flag["stop"] = True
                    stop_flag["reason"] = why
                    break
            time.sleep(1.0)
        if stop_flag["reason"]:
            _try_stop()

    threading.Thread(target=watchdog, daemon=True).start()

    # Ouverture du stream SSE
    host, port = settings.HERMES_API
    c = http.client.HTTPConnection(host, port, timeout=max_duration_s + 30)
    c.request("POST", f"/api/sessions/{sid}/chat/stream",
              json.dumps({"message": message}), _headers())
    r = c.getresponse()
    text = ""
    terminal = None
    ev = None
    if r.status != 200:  # ex. 429 si un autre tour occupe l'API (max_concurrent_runs: 1)
        body = r.read()[:200].decode("utf-8", "replace")
        c.close()
        stop_flag["stop"] = True
        return RunResult(status="error", reason=f"stream HTTP {r.status}: {body}",
                         duration_s=round(time.time() - t0, 2), session_id=sid)
    try:
        while True:
            line = r.readline()
            if not line:
                break
            line = line.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                try:
                    dd = json.loads(line[5:].strip())
                except Exception:  # noqa: BLE001
                    dd = {}
                # Chaque event SSE porte run_id (voir _SessionEventQueue.payload) : on l'attrape ici.
                if run_id_ref["run_id"] is None:
                    rid = dd.get("run_id")
                    if rid:
                        run_id_ref["run_id"] = str(rid)
                        log.debug("run_id capture: %s", rid)
                if ev == "assistant.delta":
                    text += dd.get("delta") or dd.get("text") or ""
                elif ev == "assistant.completed":
                    text = dd.get("content") or text
                elif ev == "tool.started" and on_tool:
                    try:
                        on_tool(dd)
                    except Exception:  # noqa: BLE001
                        log.exception("on_tool")
                elif ev and ev.startswith("run."):
                    terminal = ev
    finally:
        c.close()
        stop_flag["stop"] = True

    # Compta finale
    st2, s = _api("GET", f"/api/sessions/{sid}", timeout=10)
    sess = (s.get("session", s) if isinstance(s, dict) else {}) if st2 == 200 else {}
    tokens = int(sess.get("input_tokens") or 0) + int(sess.get("cache_read_tokens") or 0) \
        + int(sess.get("output_tokens") or 0) + int(sess.get("reasoning_tokens") or 0)
    api_calls = int(sess.get("api_call_count") or 0)
    duration = round(time.time() - t0, 2)

    # Le stop_flag prime : meme si Hermes renvoie run.completed, si on a demande l'arret pour
    # depassement, on rapporte 'stopped'. Sinon, run.completed = ok, autre chose = error.
    if stop_flag["reason"]:
        status = "stopped"
        reason = stop_flag["reason"]
    elif terminal == "run.completed":
        status = "ok"
        reason = terminal
    else:
        status = "error"
        reason = terminal or "no terminal"
    # Marqueur informatif over_budget si les tokens ont depasse le max.
    if max_tokens and tokens > max_tokens and status == "ok":
        status = "over_budget"
        reason = f"tokens={tokens}>{max_tokens}"
    return RunResult(status=status, reason=reason, tokens=tokens, api_calls=api_calls,
                     duration_s=duration, session_id=sid, output=text.strip())


def ollama_up(timeout: float = 3.0) -> bool:
    import urllib.request
    try:  # OLLAMA_URL absent du .env : compté comme hors ligne, comme un serveur injoignable
        with urllib.request.urlopen(settings.ollama_url() + "/api/tags", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False
