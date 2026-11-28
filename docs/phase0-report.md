# Phase 0 — rapport de reconnaissance (2026-09-21)

Sources clonées (shallow) dans C:\workspaces\bras-droit-src : jarvis-OS @5702002, jarvis-skills @ff3ebea, hermes-agent @e7c5141.
Voir le message de checkpoint pour le détail ; ce fichier sert de trace dans le repo privé.

Points clés :
- Jarvis : front = HTML/JS statique (pas de build) servi par FastAPI ; chat = WebSocket /ws (start/chunk/done/error/notification) -> Gateway.handle().
- Hermes : API server OpenAI-compatible (:8642, Bearer API_SERVER_KEY), Sessions API + SSE, Jobs API (cron), skills = SKILL.md (agentskills.io).
- Hermes : LLM_MODEL en .env est supprime ; config.yaml (model.base_url/default/provider: custom) fait foi.
- Hermes cron : pas de plafond de cout (tokens/EUR), seulement timeout + max_turns -> max_cost a implementer dans initiatives/.
- Jarvis : 7 skills seulement ; 3 presets (mode-*) non portables ; fusion360 exige Fusion 360 + add-in sur un PC Windows/Mac.
- SSH Proxmox : refuse (publickey) depuis cette machine -> recon hote NON faite.
