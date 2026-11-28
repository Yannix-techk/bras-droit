"""À importer en premier dans chaque test : bascule models.DB_PATH sur une base temporaire,
pour que les tests n'écrivent jamais dans la vraie file de notifications (visible dans l'UI)."""
import tempfile
from pathlib import Path

from initiatives import models

models.DB_PATH = Path(tempfile.mkdtemp(prefix="initiatives-test-")) / "state.db"
models.init_db()

# Aucun push réel pendant les tests : ntfy est redirigé vers telegram.send (que chaque test remplace
# par une capture), avec le topic en préfixe pour pouvoir le vérifier.
from initiatives import ntfy, telegram  # noqa: E402

ntfy.send = lambda topic, content, **kw: telegram.send(f"[ntfy:{topic}] {content}")

# Valeurs d'installation manquantes (poste de développement) : valeurs de test, jamais à la place d'une
# vraie valeur du .env.
from initiatives import settings  # noqa: E402

for _k, _v in (("WEB_UI_URL", "https://interface.test/"),
               ("TOWER_READ_DIR", "C:\\Users\\Test\\Documents\\A lire"),
               ("OWNER_NAME", "Test")):
    settings._load().setdefault(_k, _v)
