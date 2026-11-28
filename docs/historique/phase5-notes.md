# Notes pour la Phase 5 (bridge Jarvis <-> Hermes) — 2026-09-21

- Garde-fou "mémorisation fantôme" : si la réponse contient une formule de mémorisation (j'ai retenu / c'est noté / je m'en souviendrai / j'ai enregistré...)
  SANS événement `tool.started` memory dans le même tour -> signaler dans l'UI (badge/avertissement). Le modèle local a déjà affirmé avoir mémorisé sans appel (t3set du 2026-09-21).
- Titres de session : Hermes refuse un titre déjà pris (400 invalid_title) -> omettre le titre, ou le suffixer (id court).
- Indicateur "chargement du modèle" au premier appel (~20 s à froid : chargement Ollama + prefill 13,6k tokens) ; Ollama décharge après ~5 min d'inactivité.
- Throttle 1 requête/seconde côté bridge et initiatives/ si on repasse sur Mistral (aucun limiteur sortant dans Hermes ; max_concurrent_runs=1, delegation.max_concurrent_children=1 déjà posés).
- max_cost : tokens d'un run = input_tokens + cache_read_tokens + output_tokens (+ reasoning), via GET /api/sessions/{id} (mis à jour après chaque appel API) ;
  coût € = 0 en local (estimated_cost_usd = 0.0) -> compter les tokens.

# Côté tour (fait par l'utilisateur)
- Bail statique 192.168.50.40 sur la box.
- Pare-feu Windows : port 11434 limité à 192.168.50.20 (Ollama écoute sur 0.0.0.0).

- Hermes v0.21.4 : GET /v1/skills est cassé (TypeError: _find_all_skills() got an unexpected keyword argument include_editorial, api_server.py:2713). Le bridge ne doit pas en dépendre : lire les SKILL.md sur disque ou `hermes skills list`. Vérifier après `hermes update`.
- Skills : le petit modèle local (qwen3.5 9,7B) charge le skill de façon inconstante (skill_view) ; prévoir un modèle plus gros pour les skills.
