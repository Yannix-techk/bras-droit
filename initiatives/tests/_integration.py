"""Tests d'intégration : ils demandent le vrai homelab. Sans les variables nécessaires (dans l'environnement ou
dans /home/agent/.env), le test est ignoré, pas en échec : un clone du dépôt ne voit aucun test en rouge."""
from initiatives import settings


def exiger(*noms: str) -> None:
    manquantes = [n for n in noms if not settings.get(n)]
    if manquantes:
        print(f"IGNORÉ (test d'intégration) : {', '.join(manquantes)} absent(s) ; voir le README, section Tests")
        print("VERDICT : SKIP")
        raise SystemExit(0)
