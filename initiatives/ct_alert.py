"""Initiative 1 : alerte CT arrêté (autonomie 0).
Vérification déterministe toutes les 5 min via l'API Proxmox. Aucun LLM.
Alerte Telegram (sendMessage) sur transition running->stopped d'un CT avec onboot=1.
Retour à la normale = message de clôture. Une seule alerte par incident (dedup via alerts.incident_id).
CT 108 ignoré (onboot=0 chez nous).

Après 3 erreurs Proxmox consécutives, envoie UNE alerte Telegram (dedup via alerts.vmid=-1).
Envoie un message de récupération à la première success suivante."""
import logging
import time
from typing import Callable, Iterable

from . import models, notify
from .models import RunResult

SOURCE = "ct_stopped_alert"

log = logging.getLogger("initiatives.ct_alert")

IGNORE_VMIDS = {108}
PROXMOX_ERROR_THRESHOLD = 3         # nombre d'erreurs consecutives avant d'alerter
PROXMOX_ALERT_VMID = -1              # marqueur dans alerts.vmid pour "proxmox lui-meme"
CT_PROVIDER: Callable[[], Iterable[dict]] | None = None  # injectable pour les tests


def _default_provider() -> list[dict]:
    from . import proxmox
    return proxmox.list_lxc()


def _fmt_alert(name: str, vmid: int, node: str) -> str:
    return (f"⚠️ *CT arrêté* — `{name}` (vmid {vmid}) sur `{node}` est passé à `stopped`\n"
            f"onboot=1 : ce n'était pas prévu. Vérifie côté Proxmox.")


def _fmt_recovery(name: str, vmid: int, node: str) -> str:
    return f"✅ *CT reparti* — `{name}` (vmid {vmid}) sur `{node}` est de nouveau `running`."


def _recent_error_count() -> int:
    """Compte les erreurs de ct_stopped_alert dans les runs précédents jusqu'à la première non-erreur."""
    with models._conn() as c:
        rows = c.execute(
            "SELECT status FROM runs WHERE initiative=? ORDER BY id DESC LIMIT 10",
            ("ct_stopped_alert",)).fetchall()
    n = 0
    for r in rows:
        if r["status"] == "error":
            n += 1
        else:
            break
    return n


def _handle_proxmox_error(err_summary: str) -> None:
    """Après une erreur : ouvre un incident et alerte Telegram si on atteint 3 erreurs consécutives (incluant celle-ci)."""
    prev = _recent_error_count()  # ne comprend PAS le run actuel (pas encore journalise)
    consecutive_incl_current = prev + 1
    log.warning("proxmox erreur (%d consecutives) : %s", consecutive_incl_current, err_summary[:120])
    if consecutive_incl_current >= PROXMOX_ERROR_THRESHOLD:
        incident = models.open_incident(PROXMOX_ALERT_VMID)
        if incident:
            notify.publish(SOURCE, "error",
                f"🚨 *Proxmox indisponible* — {consecutive_incl_current} cycles ct_stopped_alert en erreur consécutifs.\n"
                f"Dernier détail : `{err_summary[:200]}`.\n"
                f"Aucune surveillance CT tant que ce n'est pas résolu.")


def _handle_proxmox_recovery() -> None:
    """Après une success : ferme l'incident 'proxmox' s'il était ouvert et envoie un recovery."""
    closed = models.close_incident(PROXMOX_ALERT_VMID)
    if closed:
        notify.publish(SOURCE, "success", "✅ *Proxmox de nouveau joignable* — surveillance CT reprise.")


def run() -> RunResult:
    """Exécuté par le scheduler. Toutes exceptions sont capturées et loggées ; retourne un RunResult."""
    t0 = time.time()
    try:
        provider = CT_PROVIDER or _default_provider
        cts = list(provider())
    except Exception as e:  # noqa: BLE001
        _handle_proxmox_error(f"{type(e).__name__}: {e}")
        return RunResult(status="error", reason=f"proxmox: {type(e).__name__}: {e}",
                         duration_s=time.time() - t0)
    _handle_proxmox_recovery()

    alerts_sent, recoveries_sent = 0, 0
    seen = []
    for ct in cts:
        vmid = int(ct["vmid"])
        if vmid in IGNORE_VMIDS:
            continue
        name = str(ct.get("name") or f"ct-{vmid}")
        node = str(ct.get("node") or "?")
        onboot = int(ct.get("onboot") or 0)
        status = str(ct.get("status") or "unknown")
        seen.append(f"{vmid}={status}")

        transition = models.upsert_ct_state(vmid, name, onboot, status)
        if not transition:
            continue

        if transition == "running->stopped" and onboot == 1:
            incident_id = models.open_incident(vmid)
            if incident_id:
                notify.publish(SOURCE, "warn", _fmt_alert(name, vmid, node))
                alerts_sent += 1
                log.info("alerte publiee incident=%s vmid=%s", incident_id, vmid)
            else:
                log.info("incident deja ouvert pour vmid=%s, pas de nouvelle alerte", vmid)
        elif transition == "stopped->running":
            closed = models.close_incident(vmid)
            if closed:
                notify.publish(SOURCE, "success", _fmt_recovery(name, vmid, node))
                recoveries_sent += 1
                log.info("cloture publiee incident=%s", closed)
        else:
            log.debug("transition %s vmid=%s onboot=%s : sans action", transition, vmid, onboot)

    return RunResult(status="ok",
                     reason=f"alerts={alerts_sent} recoveries={recoveries_sent} scanned={len(seen)}",
                     duration_s=round(time.time() - t0, 2),
                     output=" ".join(seen))
