# Décisions validées (checkpoint 0, 2026-09-21)

- Archi : backend Jarvis allégé. Gateway.handle() -> Hermes Sessions API + SSE (1 chat Jarvis = 1 session Hermes).
  Le bridge traduit SSE -> WS existants (start/chunk/done/error) ; front inchangé. Notifications initiatives = WS "notification".
- Hermes API :8642 sur 127.0.0.1 uniquement, seul le bridge y accède. API_SERVER_KEY dans .env.
- Modèle : pas de LLM_MODEL. config.yaml (model.provider: custom, base_url, default) ; seule la clé dans .env (key_env). README à adapter.
- Initiatives : scheduler propre (APScheduler ou équivalent), exécution via Sessions API, 1 session par run. Jobs API Hermes non utilisée.
- Skills : porter web-researcher, bambulab-printer, youtube-analyzer, fusion360 (marqué "à revoir", aucun outil distant). Presets mode-* : listés, non portés.
- Autonomie plafonnée à 2 ; tout ce qui agit sur HA / envoie un message / dépense exige validation.
