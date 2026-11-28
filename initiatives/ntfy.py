"""Envoi push sur ntfy (CT 110), à sens unique. Jeton d'écriture : NTFY_TOKEN_INITIATIVES (~/.env),
limité aux topics `systeme` et `rappels`. Aucune valeur de jeton n'est journalisée."""
import json
import logging
import re
import urllib.request

from . import settings

log = logging.getLogger("initiatives.ntfy")

def ui_url() -> str:
    """Adresse de l'interface, ouverte depuis la notification (WEB_UI_URL du .env)."""
    return settings.web_ui_url()
PRIORITY = {"error": 5, "warn": 4, "success": 3, "info": 3}
_EMOJI_TAGS = {"⚠️": "warning", "🚨": "rotating_light", "✅": "white_check_mark", "⚡": "zap"}


def _plain(text: str) -> str:
    """Le texte des alertes est écrit pour Telegram (Markdown) : on retire * et ` pour ntfy."""
    return re.sub(r"[*`]", "", text).strip()


def split_title(content: str) -> tuple[str, str, list[str]]:
    """Première ligne = titre (sans émoji de tête, qui devient un tag), reste = corps."""
    first, _, rest = _plain(content).partition("\n")
    tags = []
    for emo, tag in _EMOJI_TAGS.items():
        if first.startswith(emo):
            first = first[len(emo):].strip()
            tags.append(tag)
    return first[:200], rest.strip() or first, tags


def send(topic: str, content: str, *, level: str = "info", click: str | None = None,
         timeout: float = 10.0) -> bool:
    url, token = settings.get("NTFY_URL"), settings.get("NTFY_TOKEN_INITIATIVES")
    if not url or not token:
        log.warning("NTFY_URL / NTFY_TOKEN_INITIATIVES absents de .env")
        return False
    title, body, tags = split_title(content)
    payload = {"topic": topic, "title": title, "message": body[:4000],
               "priority": PRIORITY.get(level, 3), "tags": tags}
    if click:
        payload["click"] = click
        payload["actions"] = [{"action": "view", "label": "Ouvrir JARVIS", "url": click}]
    req = urllib.request.Request(url.rstrip("/"), data=json.dumps(payload).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception as e:  # noqa: BLE001
        log.warning("ntfy %s : %s", topic, type(e).__name__)
        return False
