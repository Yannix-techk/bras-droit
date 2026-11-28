"""Initiative 2 : briefing du matin (autonomie 1).
7h30 en semaine : état homelab (via skill homelab-inventory) + 2-3 lignes utiles. Envoi Telegram.
Si Ollama hors ligne : message court + partie déterministe des CT."""
import logging
import time

from . import hermes_client, models, notify
from .models import RunResult

SOURCE = "morning_brief"

log = logging.getLogger("initiatives.morning_brief")

BUDGET_TOKENS = 25000
BUDGET_DURATION_S = 120  # inclut le cold start Ollama (~20 s) apres une nuit sans requete
BUDGET_API_CALLS = 3

BRIEF_PROMPT_TMPL = """Voici l'état déterministe du homelab, collecté par le code Python (aucun outil à appeler pour ça) :

```
{cts_block}
```

Nœud Proxmox : `serveur`, uptime {node_uptime_h}h, RAM utilisée {node_mem_used_gb:.1f}/{node_mem_total_gb:.1f} Go.

Ta tâche : briefing du matin, français, Markdown court.
- Si rien d'anormal : 2 lignes maximum — un état factuel + un fait utile (uptime, mémoire, un chiffre notable). AUCUN conseil, AUCUNE recommandation, AUCUN remplissage.
- Si tu vois une vraie anomalie (CT arrêté sans raison, mémoire saturée, uptime bizarre) : la nommer et proposer une action ciblée. Sinon, ne propose rien.
Pas de formule de politesse. Ne recopie pas la liste des CT. N'appelle aucun outil sauf strict besoin."""


def _fallback(cts_summary: str) -> str:
    return (f"🌅 *Briefing du matin*\n\n"
            f"Modèle hors ligne, briefing minimal :\n\n"
            f"État des CT (Proxmox) :\n{cts_summary}")


def _ct_summary_line(ct: dict) -> str:
    onboot = "onboot" if ct.get("onboot") else "manuel"
    mark = "🟢" if ct.get("status") == "running" else "🔴"
    return f"{mark} `{ct.get('name')}` (vmid {ct.get('vmid')}, {ct.get('status')}, {onboot})"


def run() -> RunResult:
    t0 = time.time()
    from . import proxmox
    cts_line = "(indisponible)"
    node_uptime_h = 0
    node_mem_used_gb = 0.0
    node_mem_total_gb = 0.0
    try:
        cts = proxmox.list_lxc()
        cts_line = "\n".join(_ct_summary_line(c) for c in cts if int(c.get("vmid", 0)) != 108)
        nodes = proxmox.nodes_summary()
        if nodes:
            n = nodes[0]
            node_uptime_h = int((n.get("uptime") or 0) / 3600)
            node_mem_used_gb = (n.get("mem") or 0) / 1024**3
            node_mem_total_gb = (n.get("maxmem") or 0) / 1024**3
    except Exception as e:  # noqa: BLE001
        log.warning("proxmox indisponible : %s", type(e).__name__)

    if not hermes_client.ollama_up(timeout=3.0):
        text = _fallback(cts_line)
        notify.publish(SOURCE, "warn", text)
        return RunResult(status="ok", reason="ollama_down_fallback",
                         duration_s=round(time.time() - t0, 2), output=text)

    prompt = BRIEF_PROMPT_TMPL.format(
        cts_block=cts_line, node_uptime_h=node_uptime_h,
        node_mem_used_gb=node_mem_used_gb, node_mem_total_gb=node_mem_total_gb)
    r = hermes_client.run_turn(
        objective="briefing du matin",
        message=prompt,
        max_tokens=BUDGET_TOKENS,
        max_duration_s=BUDGET_DURATION_S,
        max_api_calls=BUDGET_API_CALLS,
        session_title="morning-brief",
    )
    # Envoi du texte (préfixé d'un titre) même en over_budget/stopped, s'il y a du contenu utile
    if r.output:
        title = "🌅 *Briefing du matin*"
        if r.status in ("stopped", "over_budget", "error"):
            title += f" _(interrompu : {r.reason})_"
        notify.publish(SOURCE, "info" if r.status == "ok" else "warn", f"{title}\n\n{r.output}")
    else:
        notify.publish(SOURCE, "warn",
                       f"🌅 Briefing indisponible ({r.status} : {r.reason}). État déterministe :\n{cts_line}")
    r.duration_s = round(time.time() - t0, 2)
    return r
