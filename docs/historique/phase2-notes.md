# Phase 2 — Hermes seul (état 2026-09-21, en cours)

- Hermes v0.21.4 installé sous `agent` (~/.hermes, install script relu, flags --skip-setup --skip-browser). ripgrep ajouté.
- config.yaml : model.provider=custom, base_url=https://api.mistral.ai/v1, default=mistral-medium-3-5-26-04 (à confirmer via /v1/models),
  key_env=MISTRAL_API_KEY, agent.api_max_retries=4 (retry natif Hermes sur 429/5xx avant erreur).
- Service `hermes-gateway.service` (User=agent, EnvironmentFile=/home/agent/.env, API sur 127.0.0.1:8642 uniquement, Restart=always). /health = 200.
- SOUL.md : JARVIS + consigne « apprendre à connaître l'utilisateur ». USER.md : « L'utilisateur s'appelle Sam. » (seul contenu injecté ; reste de legacy-108 écarté).
- Note SQLite 3.40.1 (Debian 12) : Hermes bascule seul en journal_mode=DELETE (bug WAL-reset). OK.
- Limites : offre Mistral gratuite, plafond dur 10 $/mois -> tests lourds interdits ; banc bench/historique/mistral_bench.py (2 appels).

## Mise à jour 2026-09-21 (soir) — BLOQUÉ par le quota Mistral
- Clé lue correctement (MISTRAL_API_KEY, 32 car., .env propre, 600). GET /v1/models = 200 (46 modèles).
- IDs réels : Medium 3.5 = `mistral-medium-2604` (alias mistral-medium-latest / -3-5 / -3.5), tools=True, ctx 262144. Config corrigée (l'ID `mistral-medium-3-5-26-04` n'existait pas).
- Large 3 : ABSENT du catalogue /v1/models pour cette clé (aucun id *large*).
- POST /v1/chat/completions : 429 "Rate limit exceeded" code 1300, en-têtes `x-ratelimit-limit-req-minute: 0` (medium ET small) => quota de 0 requête/min :
  le compte n'a aucune allocation chat. Backoff inutile. 6 appels, 0 $ consommé. Banc : 4 retries (2/4/8/16 s) puis erreur claire, conforme.
- Tests Hermes (question, web, mémoire, usage /api/sessions) en attente d'un quota chat fonctionnel.

## Mise à jour 2026-09-21 (21:10) — nouvelle clé, même symptôme
- Clé reposée à 21:08:17 (empreinte sha256[:6] = f9d1a8). /v1/models : toujours 46 modèles, AUCUN `*large*`.
- Chat `mistral-large-2512` -> HTTP 403 `tier_not_allowed` (code 1910, "not available in your subscription tier").
- Chat `mistral-medium-2604` -> HTTP 429 code 1300, `x-ratelimit-limit-req-minute: 0`.
- Contradiction avec la page console de l'utilisateur (Medium 20k TPM / Large 250k TPM, 1 req/s) : la clé placée n'appartient probablement pas au workspace de cette page.
- Config prête : model.default=mistral-large-2512 ; gateway.api_server.max_concurrent_runs=1 ; delegation.max_concurrent_children=1 ; api_max_retries=4.
- Sources d'appels LLM parallèles dans Hermes (à mesurer dès que l'API répond) : tours concurrents (cap=1 maintenant), subagents delegate_task (cap=1),
  tâches auxiliaires (titre de session, compression, approbation smart) -> peuvent chevaucher un tour ; les outils parallèles n'appellent pas le LLM.
  Hermes n'a pas de limiteur de débit sortant (1 req/s) : seule la retry-429 (backoff) amortit un dépassement -> prévoir un throttle 1 req/s dans le bridge/initiatives.
