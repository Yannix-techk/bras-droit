"""Client Proxmox lecture seule (rôle PVEAuditor). Ne fait aucune action modifiante."""
import json
import logging
import ssl
import urllib.error
import urllib.parse
import urllib.request

from . import settings

log = logging.getLogger("initiatives.proxmox")
_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE  # certificat auto-signé de la PVE


def _auth_header() -> dict[str, str]:
    tid = settings.get("PROXMOX_TOKEN_ID")
    sec = settings.get("PROXMOX_TOKEN_SECRET")
    if not tid or not sec:
        raise RuntimeError("PROXMOX_TOKEN_ID/SECRET absents du .env")
    return {"Authorization": f"PVEAPIToken={tid}={sec}"}


def _get(path: str, timeout: float = 10.0) -> dict:
    url = f"{settings.proxmox_api()}{path}"
    req = urllib.request.Request(url, headers=_auth_header(), method="GET")
    with urllib.request.urlopen(req, context=_ctx, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def list_lxc() -> list[dict]:
    """Retourne la liste des CT (type=lxc) avec vmid, name, node, status, onboot, tags."""
    data = _get("/api2/json/cluster/resources?type=vm")
    out: list[dict] = []
    for r in data.get("data", []):
        if r.get("type") != "lxc":
            continue
        vmid = r.get("vmid")
        # onboot n'est pas dans /cluster/resources ; on l'attrape via /nodes/{node}/lxc/{vmid}/config
        try:
            cfg = _get(f"/api2/json/nodes/{r['node']}/lxc/{vmid}/config")
            onboot = int(cfg.get("data", {}).get("onboot", 0))
        except Exception as e:  # noqa: BLE001
            log.warning("config CT %s inaccessible : %s", vmid, type(e).__name__)
            onboot = 0
        out.append({"vmid": vmid, "name": r.get("name"), "node": r.get("node"),
                    "status": r.get("status"), "onboot": onboot, "tags": r.get("tags") or ""})
    return out


def nodes_summary() -> list[dict]:
    d = _get("/api2/json/nodes")
    return d.get("data", [])


def vzdump_tasks(node: str, since: int, limit: int = 500) -> list[dict]:
    """Tâches vzdump du nœud depuis `since` (epoch) : id (= vmid quand vzdump vise un seul CT),
    starttime, endtime, status (OK, WARNINGS: n, message d'erreur ; absent si en cours).

    Lecture de l'historique des tâches (Sys.Audit sur /nodes/<node>, inclus dans PVEAuditor).
    La liste des archives du stockage n'est pas utilisée : Proxmox ne montre une archive qu'à
    qui peut aussi la supprimer (Datastore.AllocateSpace + VM.Backup)."""
    q = urllib.parse.urlencode({"typefilter": "vzdump", "source": "all",
                                "since": int(since), "limit": int(limit)})
    d = _get(f"/api2/json/nodes/{urllib.parse.quote(node)}/tasks?{q}")
    return d.get("data", [])
