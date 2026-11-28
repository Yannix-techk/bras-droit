"""Lecture des variables d'environnement depuis /home/agent/.env. Aucune valeur ne doit être loggée."""
import os
import re
from pathlib import Path

ENV_PATH = Path("/home/agent/.env")

_cache: dict | None = None


def _load() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    out: dict = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^\s*([A-Z][A-Z0-9_]*)=(.*)$", line)
            if m:
                out[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    # variables d'env prennent le pas
    for k in list(out.keys()) + ["TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_USERS", "TELEGRAM_HOME_CHANNEL",
                                  "PROXMOX_TOKEN_ID", "PROXMOX_TOKEN_SECRET", "API_SERVER_KEY"]:
        if k in os.environ:
            out[k] = os.environ[k]
    _cache = out
    return out


def get(key: str, default: str = "") -> str:
    return _load().get(key, default)


def telegram_chat_id() -> str:
    """chat_id pour les DMs directs = TELEGRAM_HOME_CHANNEL s'il est posé, sinon premier ID de TELEGRAM_ALLOWED_USERS."""
    home = get("TELEGRAM_HOME_CHANNEL")
    if home:
        return home
    allowed = get("TELEGRAM_ALLOWED_USERS")
    if allowed:
        return allowed.split(",")[0].strip()
    return ""


def required(key: str) -> str:
    """Valeur obligatoire du .env (adresse, compte) : erreur explicite si elle manque."""
    value = get(key)
    if not value:
        raise RuntimeError(f"{key} absent de {ENV_PATH} (voir .env.example)")
    return value


# Adresses : dans le .env (PROXMOX_API_URL, OLLAMA_URL), aucune adresse du réseau local dans le code.
def proxmox_api() -> str:
    return required("PROXMOX_API_URL").rstrip("/")


def ollama_url() -> str:
    return required("OLLAMA_URL").rstrip("/")


# Valeurs propres à l'installation, dans le .env elles aussi : le code publié est celui qui tourne.
def web_ui_url() -> str:
    """Adresse de l'interface web, ouverte depuis une notification ntfy."""
    return required("WEB_UI_URL")


def tower_read_dir() -> str:
    """Dossier « A lire » de la tour (chemin Windows), lu par le job de la tour."""
    return required("TOWER_READ_DIR").rstrip("\\")


def owner_name() -> str:
    """Prénom de la personne, utilisé dans les consignes données au modèle par le job de la tour."""
    return required("OWNER_NAME")


HERMES_API = ("127.0.0.1", 8642)
TELEGRAM_API = "https://api.telegram.org"
