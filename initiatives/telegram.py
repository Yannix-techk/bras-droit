"""Envoi direct via Telegram Bot API. Aucune dépendance à Hermes.
Ne loggue jamais le token. Envoie à TELEGRAM_HOME_CHANNEL, sinon premier ID de TELEGRAM_ALLOWED_USERS."""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from . import settings

log = logging.getLogger("initiatives.telegram")


def send(text: str, *, chat_id: str | None = None, disable_notification: bool = False,
         reply_markup: dict | None = None, timeout: float = 15.0) -> bool:
    token = settings.get("TELEGRAM_BOT_TOKEN")
    if not token:
        log.error("TELEGRAM_BOT_TOKEN absent, envoi impossible")
        return False
    chat_id = chat_id or settings.telegram_chat_id()
    if not chat_id:
        log.error("aucun chat_id (TELEGRAM_HOME_CHANNEL / TELEGRAM_ALLOWED_USERS), envoi impossible")
        return False
    payload = {
        "chat_id": chat_id,
        "text": text[:4096],
        "parse_mode": "Markdown",
        "disable_notification": disable_notification,
    }
    if reply_markup is not None:
        payload["reply_markup"] = json.dumps(reply_markup)
    url = f"{settings.TELEGRAM_API}/bot{token}/sendMessage"
    body = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
            if not data.get("ok"):
                log.error("telegram sendMessage refuse : %s", data.get("description"))
                return False
            log.info("telegram sendMessage ok (chat=%s, %d chars)", chat_id, len(text))
            return True
    except urllib.error.HTTPError as e:
        log.error("HTTP %s sur sendMessage : %s", e.code, e.read()[:200])
        return False
    except Exception as e:  # noqa: BLE001
        log.error("erreur sendMessage : %s", type(e).__name__)
        return False
