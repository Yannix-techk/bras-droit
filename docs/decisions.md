# Décisions en vigueur (état au 2026-11-28)

Résumé des décisions qui s'appliquent aujourd'hui. Le journal de bord de septembre 2026, dont les premières décisions,
est dans [`historique/`](historique/) : il décrit l'état de l'époque.

## Architecture

- **Tout à la maison.** Hermes Agent 0.21.4 tourne dans un conteneur LXC sous un compte non privilégié ; le modèle
  `gpt-oss:20b` est servi par Ollama sur une tour à carte graphique grand public. Rien n'est exposé sur Internet :
  l'accès extérieur passe par le tailnet.
- **Interface web** : un fork allégé de jarvis-OS ([bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui)),
  branché sur la Sessions API de Hermes (une conversation = une session).
- **API de Hermes** sur la boucle locale seulement ; sa clé est dans le `.env`.
- **Initiatives** : planificateur propre (APScheduler), une session Hermes par run, journal des runs en SQLite, budget
  ferme par run (tokens, appels, durée).

## Sécurité et validations

- **L'agent prépare, l'humain valide.** L'autonomie des initiatives est plafonnée à 1 dans le code
  (`initiatives/models.py`), quel que soit le YAML ; ce qui agit sur la maison demande une validation.
- **Outils du modèle coupés** par `agent.disabled_toolsets` : terminal, exécution de code, navigateur, contrôle de
  l'ordinateur, fichiers, synthèse vocale, analyse d'images, tâches planifiées, outil Home Assistant natif. Hermes 0.21.4
  fige la liste d'outils et le prompt de chaque session : après chaque changement de ces outils, de `SOUL.md` ou de la
  mémoire, les sessions existantes sont remises à zéro.
- **Home Assistant par MCP**, derrière un proxy local qui détient le jeton. La lecture est libre ; chaque action est
  validée par un bouton, seulement depuis Telegram. Les outils d'action sont retirés des sessions de l'application web
  par `platform_toolsets`, car une consigne dans le prompt ne suffisait pas.
- **Skills** : ceux qui viennent des dépôts sont en lecture seule pour le compte de l'agent ; ses propres skills et sa
  mémoire restent modifiables (auto-amélioration) et sont versionnés chaque jour.
- **Secrets** dans un seul `.env` (600), jamais dans git ; les documents lus par l'agent passent par une copie expurgée.
- **Réseau** : pare-feu du conteneur en refus par défaut en entrée.

## Modèle et mesures

- `gpt-oss:20b` (contexte 128 K) retenu après comparaison ([`model-compare-2026-09-22.md`](model-compare-2026-09-22.md)).
- Mesures sur la tour : [`mesures-ollama-2026-11-26.md`](mesures-ollama-2026-11-26.md) ; test réel de code :
  [`test-code-satellite-2026-11-28.md`](test-code-satellite-2026-11-28.md).
- Le modèle se décharge après 5 minutes sans requête (`OLLAMA_KEEP_ALIVE`) : la tour sert aussi à jouer.
- Tout local depuis septembre : la comparaison avec une API en ligne n'est plus utilisée
  ([`bench/historique/`](../bench/historique/)).

## Code publié

- Le code publié est celui qui tourne : adresses et valeurs propres à l'installation sont lues dans le `.env`
  (exemples dans [`.env.example`](../.env.example)) ; les exemples, les skills et la documentation utilisent des noms et
  des valeurs d'exemple.
