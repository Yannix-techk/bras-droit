"""Initiative : alerte « sauvegarde trop ancienne » (autonomie 0). Déterministe, aucun LLM.

Toutes les heures : pour chaque CT onboot=1, cherche la dernière tâche vzdump réussie dans
l'historique des tâches Proxmox. Plus de 36 h (ou aucune en 7 jours) => un incident par CT,
une seule alerte groupée pour les nouveaux incidents, un message de retour à la normale.

Source : tâches vzdump (lecture seule, Sys.Audit), pas la liste des archives du stockage,
que Proxmox ne montre qu'à qui peut aussi les supprimer. Limites : une archive supprimée
après coup n'est pas vue ; une tâche vzdump multi-CT (`vzdump --all`) n'a pas de vmid et
n'est pas comptée (le script de l'hôte lance un vzdump par CT).

Historique illisible 3 cycles de suite => une alerte (incident vmid -1), puis récupération."""
import logging
import time
from typing import Callable, Iterable

from . import models, notify
from .models import RunResult

SOURCE = "backup_freshness"

log = logging.getLogger("initiatives.backup_freshness")

MAX_AGE_H = 36
LOOKBACK_S = 7 * 86400
ERROR_THRESHOLD = 3
ERROR_VMID = -1
IGNORE_VMIDS: set[int] = set()

# Injectables pour les tests
CT_PROVIDER: Callable[[], Iterable[dict]] | None = None
TASK_PROVIDER: Callable[[str, int], Iterable[dict]] | None = None
NOW: Callable[[], float] = time.time


def _cts() -> list[dict]:
    if CT_PROVIDER:
        return list(CT_PROVIDER())
    from . import proxmox
    return proxmox.list_lxc()


def _tasks(node: str, since: int) -> list[dict]:
    if TASK_PROVIDER:
        return list(TASK_PROVIDER(node, since))
    from . import proxmox
    return proxmox.vzdump_tasks(node, since)


def _ok(status: str | None) -> bool:
    # « WARNINGS: n » : l'archive est écrite, vzdump signale un avertissement.
    return bool(status) and (status == "OK" or status.startswith("WARNINGS"))


def _age(seconds: float) -> str:
    h = int(seconds // 3600)
    return f"{h // 24} j {h % 24} h" if h >= 48 else f"{h} h"


def _consecutive_errors() -> int:
    with models._conn() as c:
        rows = c.execute("SELECT status FROM runs WHERE initiative=? ORDER BY id DESC LIMIT 10",
                         (SOURCE,)).fetchall()
    n = 0
    for r in rows:
        if r["status"] != "error":
            break
        n += 1
    return n


def run() -> RunResult:
    t0 = NOW()
    now = t0
    since = int(now - LOOKBACK_S)
    try:
        cts = [ct for ct in _cts()
               if int(ct.get("onboot") or 0) == 1 and int(ct["vmid"]) not in IGNORE_VMIDS]
        last_ok: dict[int, float] = {}
        last_fail: dict[int, tuple[float, str]] = {}
        for node in sorted({str(ct.get("node") or "") for ct in cts}):
            for t in _tasks(node, since):
                try:
                    vmid = int(t.get("id") or "")
                except ValueError:
                    continue
                end = float(t.get("endtime") or 0)
                if not end:
                    continue                      # en cours
                if _ok(t.get("status")):
                    last_ok[vmid] = max(last_ok.get(vmid, 0.0), end)
                elif end > last_fail.get(vmid, (0.0, ""))[0]:
                    last_fail[vmid] = (end, str(t.get("status") or "?"))
    except Exception as e:  # noqa: BLE001
        detail = f"{type(e).__name__}: {e}"
        n = _consecutive_errors() + 1             # inclut ce cycle, pas encore journalisé
        log.warning("proxmox erreur (%d consecutives) : %s", n, detail[:120])
        if n >= ERROR_THRESHOLD and models.open_backup_incident(ERROR_VMID):
            notify.publish(SOURCE, "error",
                           f"🚨 *Contrôle des sauvegardes impossible* — {n} cycles en erreur.\n"
                           f"Dernier détail : `{detail[:200]}`.")
        return RunResult(status="error", reason=f"proxmox: {detail}", duration_s=round(NOW() - t0, 2))

    if models.close_backup_incident(ERROR_VMID):
        notify.publish(SOURCE, "success", "✅ *Contrôle des sauvegardes rétabli* — historique Proxmox lisible.")

    stale, fresh, recovered, seen = [], 0, [], []
    for ct in sorted(cts, key=lambda c: int(c["vmid"])):
        vmid = int(ct["vmid"])
        name = str(ct.get("name") or f"ct-{vmid}")
        ok_at = last_ok.get(vmid)
        age = now - ok_at if ok_at else None
        seen.append(f"{vmid}={'none' if age is None else f'{age / 3600:.1f}h'}")
        if age is not None and age <= MAX_AGE_H * 3600:
            fresh += 1
            if models.close_backup_incident(vmid):
                recovered.append(f"`{name}` ({vmid}) : sauvegardé il y a {_age(age)}")
            continue
        if not models.open_backup_incident(vmid):
            continue                              # incident déjà signalé
        line = f"`{name}` ({vmid}) : " + (f"dernière réussie il y a {_age(age)}" if age is not None
                                          else "aucune réussie depuis 7 jours")
        fail = last_fail.get(vmid)
        if fail and (ok_at is None or fail[0] > ok_at):
            line += f" ; dernier essai en échec : `{fail[1][:80]}`"
        stale.append(line)

    if stale:
        notify.publish(SOURCE, "warn",
                       f"⚠️ *Sauvegarde trop ancienne* (> {MAX_AGE_H} h)\n" + "\n".join(f"• {s}" for s in stale)
                       + "\nVoir `/var/log/backup.log` sur l'hôte.")
    if recovered:
        notify.publish(SOURCE, "success",
                       "✅ *Sauvegardes de nouveau à jour*\n" + "\n".join(f"• {r}" for r in recovered))

    return RunResult(status="ok",
                     reason=f"onboot={len(cts)} fresh={fresh} new_alerts={len(stale)} recoveries={len(recovered)}",
                     duration_s=round(NOW() - t0, 2),
                     output=" ".join(seen))
