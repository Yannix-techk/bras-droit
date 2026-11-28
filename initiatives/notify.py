"""Publication des notifications (file SQLite + canal push) et demandes de validation.

La file `notifications` est la source de vérité de l'UI web : l'écriture en base passe
AVANT l'envoi, pour qu'une alerte ne soit jamais perdue si le canal échoue.

Canaux (décision du 2026-10-03) : Telegram = conversation avec Hermes et brief du matin ;
ntfy = alertes et rappels à sens unique. Si ntfy échoue, l'alerte part sur Telegram.
"""
import logging
import time

from . import models, ntfy, telegram

log = logging.getLogger("initiatives.notify")

LEVELS = {"info", "success", "warn", "error"}
READ_RETENTION_S = 30 * 86400      # notifications lues : 30 jours
MAX_AGE_S = 60 * 86400              # tout, même non lu : 60 jours
DEFAULT_APPROVAL_TTL_S = 86400
# source -> topic ntfy ; les sources absentes restent sur Telegram (brief, matinée tour…)
NTFY_ROUTES = {"ct_stopped_alert": "systeme", "backup_freshness": "systeme"}


def publish(source: str, level: str, content: str, *, telegram_too: bool = True) -> int:
    """Enregistre une notification, puis l'envoie sur son canal (ntfy ou Telegram). Retourne son id."""
    level = level if level in LEVELS else "info"
    with models._conn() as c:
        nid = int(c.execute(
            "INSERT INTO notifications (created_at, level, source, content) VALUES (?, ?, ?, ?)",
            (time.time(), level, source, content)).lastrowid)
    if not telegram_too:
        return nid
    topic = NTFY_ROUTES.get(source)
    if topic and ntfy.send(topic, content, level=level):
        return nid
    if topic:
        log.warning("notification %s : ntfy a échoué, repli sur Telegram", nid)
    if not telegram.send(content):
        log.warning("notification %s en file mais Telegram a échoué", nid)
    return nid


def request_approval(source: str, title: str, description: str,
                     ttl_s: int = DEFAULT_APPROVAL_TTL_S) -> int:
    """Crée une demande de validation. Réponse depuis l'UI web (Oui/Non).
    L'avis part sur ntfy (topic rappels) avec un lien vers l'UI ; repli Telegram si ntfy échoue."""
    now = time.time()
    with models._conn() as c:
        aid = int(c.execute(
            "INSERT INTO approvals (created_at, source, title, description, expires_at) "
            "VALUES (?, ?, ?, ?, ?)", (now, source, title, description, now + ttl_s)).lastrowid)
    text = (f"⚡ Validation requise — {title}\n{description}\n\n"
            f"Réponds depuis l'interface web JARVIS (demande n°{aid}).")
    if not ntfy.send("rappels", text, level="warn", click=ntfy.ui_url()):
        telegram.send(text)
    return aid


def approval_status(aid: int) -> str | None:
    """pending | approved | rejected | expired, ou None si inconnue."""
    with models._conn() as c:
        row = c.execute("SELECT status, expires_at FROM approvals WHERE id=?", (aid,)).fetchone()
    if not row:
        return None
    if row["status"] == "pending" and row["expires_at"] and row["expires_at"] < time.time():
        return "expired"
    return row["status"]


def purge() -> models.RunResult:
    """Tâche de maintenance : expire les validations échues, purge les vieilles entrées."""
    t0 = time.time()
    with models._conn() as c:
        expired = c.execute("UPDATE approvals SET status='expired', decided_at=? "
                            "WHERE status='pending' AND expires_at < ?", (t0, t0)).rowcount
        read_old = c.execute("DELETE FROM notifications WHERE read_at IS NOT NULL AND read_at < ?",
                             (t0 - READ_RETENTION_S,)).rowcount
        too_old = c.execute("DELETE FROM notifications WHERE created_at < ?",
                            (t0 - MAX_AGE_S,)).rowcount
        appr_old = c.execute("DELETE FROM approvals WHERE status != 'pending' AND created_at < ?",
                             (t0 - MAX_AGE_S,)).rowcount
    return models.RunResult(
        status="ok", duration_s=round(time.time() - t0, 3),
        reason=f"approvals_expirees={expired} notif_lues_purgees={read_old} "
               f"notif_trop_vieilles={too_old} approvals_purgees={appr_old}")
