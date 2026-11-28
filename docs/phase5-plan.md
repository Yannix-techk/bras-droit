# Phase 5 — Plan bridge Jarvis UI ↔ Hermes Sessions API

Date : 2026-09-22. Statut : **plan pour validation, aucun code écrit côté fork**.

## Objectif

Reprendre le frontend statique de jarvis-OS (HTML/CSS/JS existant, tolérable en AGPL car privé), le
brancher sur l'agent Hermes de la Phase 2, en supprimant les gros pans « intégrés » de jarvis-OS
qui ne servent plus (Memory Kernel, LiveKit voice, vision MediaPipe, hardware Bluetooth/macropad,
skills natifs Anthropic-only, routines, projets, etc.). Le résultat = un backend allégé qui
**traduit les WebSockets attendus par le front en flux SSE de la Sessions API Hermes**.

## Décisions déjà validées (checkpoint 0)

- Archi = backend Jarvis allégé. `Gateway.handle()` → Sessions API + SSE ; 1 chat Jarvis = 1 session Hermes.
- API Hermes exposée uniquement sur `127.0.0.1:8642` (déjà en place) ; seul le bridge y accède.
- Autonomie plafonnée à 2 (initiatives : 1 pour l'instant).
- Notifications initiatives → passer par le WS front (event `notification`).
- Dashboard Monde = service séparé.

## Reconnaissance jarvis-OS

`src/jarvis/` (bras-droit-src/jarvis-OS/) :

| Dossier | Rôle | Décision Phase 5 |
|---|---|---|
| `engine/gateway.py` | Point d'entrée Gateway.handle() | **Réécrire** (bridge SSE) |
| `engine/agent.py` | Agent LLM natif (Anthropic) | **Supprimer** (Hermes fait ça) |
| `engine/router.py` | SpeedRouter (Instant / CF / BG) | **Supprimer** (Hermes route lui-même) |
| `engine/session.py` | SessionManager en RAM | **Conserver** (utile pour la binding UI ↔ session Hermes) |
| `engine/background/` | Worker + Notifications + Routines | **Supprimer worker/routines** ; **garder NotificationQueue** (le bridge y push depuis initiatives) |
| `engine/proactive/` | Moteur proactif (LLM) | **Supprimer** (les initiatives remplacent) |
| `engine/mission/` | Orchestrateur missions | **Supprimer** (initiatives + validation Telegram remplacent) |
| `engine/budget.py`, `approval*` | budget/approbations | **Simplifier** — les initiatives gèrent leur budget, l'UI n'en a plus besoin |
| `kernel/` | Backends, contracts, erreurs, bundle | **Garder l'essentiel** (paths, settings, error_collector) ; supprimer bundle, backends multi-LLM |
| `providers/memory/` | AutoDream, consolidation, FTS, user_model, CrossSessionRecall | **Supprimer entièrement** (Hermes fait la mémoire) |
| `providers/vision/` | MediaPipe + daemon | **Supprimer** (pas utile pour l'assistant, réintroduisible plus tard) |
| `providers/llm/` | Clients Anthropic/Ollama natifs | **Supprimer** (Hermes fait l'inférence) |
| `providers/audio/` | TTS, ClapDetector, LiveKit | **Supprimer** (pas de voix pour le MVP). ⚠️ La voix reviendra plus tard via le **pipeline natif Hermes** (mot de réveil + streaming ASR/TTS), PAS via LiveKit. C'est un objectif de sprint ultérieur, pas un abandon. |
| `providers/youtube.py` | Widget YouTube | **Supprimer** (skill YouTube porté couvre ça) |
| `capabilities/skills/` | Skills natifs Anthropic | **Supprimer** (skills Hermes portés remplacent) |
| `capabilities/tools/` | Tools natifs (Spotify, execute_cli...) | **Supprimer** (Hermes a ses tools) |
| `interfaces/api/websocket.py` | WS chat + logs + vision events + gestures | **Réécrire allégé** (chat + notifications, plus le reste) |
| `interfaces/api/chat.py` | HTTP fallback chat | **Garder simplifié** |
| `interfaces/api/logs.py` | Log buffer + WS logs | **Garder** (utile debug) |
| `interfaces/api/sessions.py` | Liste sessions | **Adapter** — proxifie vers Hermes ou lit son propre state |
| `interfaces/api/skills.py` | Liste/gestion skills | **Adapter** — lit disque (car GET /v1/skills cassé en 0.21.4) |
| `interfaces/api/memory.py` | Édition mémoire | **Adapter** — proxifie `POST /api/memory/*` de Hermes ou remplace |
| `interfaces/api/system.py` | Health + info système | **Garder** |
| `interfaces/api/http.py` | Assemblage router HTTP | **Garder simplifié** |
| `interfaces/api/globe.py` + `globe.js` + `globe.css` + `earth-blue-marble.jpg` | Dashboard Monde | **Extraire en service séparé** (`bras-droit-globe/`) |
| `interfaces/api/{analytics,briefing,budget,connectors,curator,deezer,google_oauth,local_music,macropad_2k,music,projects,routines,spotify,vision,widgets}.py` | Fonctionnalités « intégrées Jarvis » | **Supprimer** (hors scope) |
| `interfaces/channels/` | Bots (telegram, discord, slack…) | **Supprimer** (Hermes gère Telegram) |
| `interfaces/voice/` | Voice agent LiveKit | **Supprimer** |
| `interfaces/ui/static/` | Front HTML/CSS/JS | **Conserver, purger** : virer `voice_livekit.js`, `mediapipe_vision.js`, `macropad_2k.*`, `globe.*` (déplacer), `dashboard.*` (partiel) |
| `hardware/` | Bluetooth, macropad | **Supprimer** |
| `analytics/` | Registre analytics | **Supprimer** |
| `voice_agent.py` (racine) | Entrée voice | **Supprimer** |

## Contrat WS front (à conserver bit-à-bit)

Analysé dans `interfaces/api/websocket.py:184-354` :

**Client → Server**
```json
{"message": "...", "session_id": "uuid|null"}
```

**Server → Client**
```json
{"type": "start",        "session_id": "...", "route": "I|CF|BG"}
{"type": "chunk",        "content": "..."}
{"type": "done"}
{"type": "error",        "content": "..."}
{"type": "notification", "content": "..."}
{"type": "vision_objects", "objects": [...]}   // supprimé (plus de vision)
```

Le front ne changera **pas** — le bridge produit ces messages depuis les events SSE Hermes.

## Contrat SSE Hermes (à traduire)

Vérifié via `bench/phase2_tests.py` et `initiatives/hermes_client.py` :

- `event: run.started` → WS `{type: "start", session_id, route: "CF"}` (route figée à CF, le concept de routing Jarvis n'existe pas côté Hermes)
- `event: assistant.delta` → WS `{type: "chunk", content: delta}`
- `event: assistant.commentary` → WS `{type: "chunk", content: text}` (commentaire mi-tour)
- `event: tool.started` → **noté** (voir garde-fou mémoire) + optionnel WS `{type: "chunk", content: "[outil " + name + " en cours...]"}` désactivable
- `event: tool.completed` / `tool.failed` → noté (comptage)
- `event: assistant.completed` → contenu final (déjà reçu via deltas, on ignore le doublon)
- `event: run.completed` → WS `{type: "done"}` puis fermeture
- `event: run.failed` / `run.cancelled` → WS `{type: "error", content: <friendly>}`

Chaque event porte `run_id` (via `_SessionEventQueue.payload`, confirmé dans `hermes_client.py:82-88`) → réutilisable pour un stop côté bridge (bouton « annuler » plus tard).

## Garde-fous (issus de phase5-notes.md)

1. **Mémorisation fantôme** : le bridge maintient un flag `memory_tool_seen` par run.
   Vrai dès un `tool.started` avec `tool_name == "memory"`. En parallèle, scanner le
   contenu accumulé des `assistant.delta` pour un pattern regex `/(j'ai retenu|c'est noté|j'ai enregistré|je m'en souviendrai|mémorisé|noté ceci|bien noté)/i`.
   Si match ET pas de memory tool → à la clôture, WS `{type: "notification", content: "⚠️ Le modèle a peut-être menti sur la mémorisation."}`.

2. **Titres de session uniques** : à la création d'une session Hermes, `title = f"{ui_session_id}-{uuid4().hex[:6]}"`. Évite le 400 `invalid_title`.

3. **Indicateur de chargement du modèle** : au démarrage d'un run, timer 5s. Si aucun `assistant.delta` reçu → WS `{type: "chunk", content: "_chargement du modèle..._"}` (ou event dédié `{type: "loading"}` si le front l'accepte).

4. **Ne pas utiliser `GET /v1/skills`** (500 en 0.21.4 : `TypeError: _find_all_skills() got unexpected keyword argument 'include_editorial'`). Alternative : lire `~/skills-jarvis/*/SKILL.md` et `~/skills-bras-droit/*/SKILL.md` sur disque, ou parser `hermes skills list`.

5. **Throttle 1 req/s** : non nécessaire tant qu'on reste sur Ollama local. Marqué dans le bridge pour Mistral cloud (activation par variable env).

## Notifications initiatives → WS front (option B — queue SQLite)

Motivation : une notification émise pendant que le bridge est arrêté ou que l'UI est fermée ne doit **pas** être perdue (surtout une alerte CT).

Schéma SQLite dans `initiatives/state.db` (nouvelle table) :

```sql
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL NOT NULL,       -- epoch
    level TEXT NOT NULL,             -- info | warn | error | success
    source TEXT NOT NULL,            -- nom initiative ou "bridge"
    content TEXT NOT NULL,           -- markdown court
    read_at REAL                     -- NULL = non-lu ; timestamp lecture
);
CREATE INDEX IF NOT EXISTS idx_notif_read ON notifications(read_at, id);
```

Écriture (côté initiatives, en plus de `telegram.send`) : `notify.enqueue(source, level, content)`.

Lecture (côté bridge) :
- Endpoint `GET /api/notifications?since=<id|null>` renvoie les non-lues (`read_at IS NULL`), ordonnées.
- Endpoint `POST /api/notifications/{id}/read` marque une notif comme lue (idempotent).
- À l'ouverture d'une WS, le bridge push automatiquement toutes les non-lues (un event `{type: "notification", id, level, source, content, created_at}` par notif).
- Le bridge continue de poll la table toutes les 1 s pour push les nouvelles au vol.

**À l'affichage (M5)** : la zone de notifications affiche l'**historique des non-lues** au chargement de la page, pas seulement les messages reçus en direct.

**Validations (M5)** : l'endpoint `/api/approvals` est conservé dès M2 (panneau masqué). En M5, c'est là qu'apparaissent les demandes de validation des initiatives d'autonomie 2+, alimentées par la même queue SQLite (table dédiée ou `notifications` avec `kind=approval`), avec réponse Oui/Non depuis l'UI en plus de Telegram.

Purge : job systemd cron nightly (ou tick APScheduler dans les initiatives) supprime les notifications où `read_at IS NOT NULL AND read_at < now - 30 days`, ou dont l'age dépasse 60 jours même non lues (protection ballonnement).

## Auth

- **HTTP** : middleware Bearer avec token `WEB_AUTH_TOKEN` dans `.env` du CT. Refus 401 si absent.
- **WS** : le browser ne peut pas envoyer d'header custom. Deux voies :
  - Query param `?token=...` (simple, mais le token traîne dans les logs)
  - Cookie session — nécessite un endpoint `/login` qui set un cookie httpOnly, et middleware qui lit le cookie côté WS. Plus propre.
- **Décision proposée** : `/login` → cookie httpOnly (fetch POST avec token dans le body). WS lit le cookie.

## Réseau : LAN + Tailscale uniquement

- Bridge écoute sur `0.0.0.0:8080` **dans le CT** (le CT n'a que l'interface LAN + tailscale0 si le tunnel Tailscale est monté).
- Firewall `nftables` sur le CT : accepter entrant TCP 8080 uniquement depuis `192.168.50.0/24` et `100.64.0.0/10` (Tailscale). Refuser sinon.
- Le CT n'a pas d'exposition publique.

## Dashboard Monde en service séparé

- Nouveau paquet `bras-droit-globe/` (ou déjà `interfaces/api/globe.py` + assets, extrait).
- FastAPI standalone sur port 8081 dans le CT (ou hors CT).
- Alimenté par le même state Proxmox + éventuellement d'autres sources (météo, IP publique, etc.).
- Optionnel pour le MVP : peut attendre après avoir la chat UI branchée.

## Milestones proposés

| M | Étape | Livrable | Dépendances |
|---|---|---|---|
| M1 | Fork purgé | `bras-droit-web/` : jarvis-OS moins les 15 gros pans du tableau ; `import jarvis` reste importable, `jarvis run` démarre sur un stub. | — |
| M2 | Nouveau Gateway + bridge SSE | `bras-droit-web/src/jarvis/engine/gateway.py` réécrit ; `hermes_bridge.py` client SSE. Chat de bout en bout dans le browser. | M1 |
| M3 | Garde-fous | Anti-mémoire-fantôme, indicateur chargement, titres uniques. | M2 |
| M4 | Auth Bearer + Cookie | Login endpoint + middleware. | M2 |
| M5 | Notifications initiatives | POST /internal/notify + push WS. Update `initiatives/telegram.py` pour aussi appeler `notify.web()`. | M2, initiatives (fait) |
| M6 | Firewall LAN+Tailscale | nftables sur CT 109. | M2 |
| M7 | Dashboard Monde séparé | `bras-droit-globe/` service standalone. | après M6 |

## Inconnues / risques

1. **Isolation du fork AGPL** : le fork vit dans son PROPRE dépôt git, **hors du repo `bras-droit/`**, à `~/bras-droit-web` (aucun remote configuré). Le repo `bras-droit/` garde juste un README pointant dessus.
   **Précision AGPL** : elle n'interdit PAS de publier le code, elle impose que toute distribution soit sous AGPL. Le but de l'isolation n'est pas de cacher, c'est d'éviter un `git push` accidentel qui mélangerait ce fork AGPL avec du code MIT interne (initiatives, skills portés) sans que la licence de distribution soit clarifiée. Si un jour ce fork est publié, il le sera **seul et intégralement sous AGPL-3.0-or-later**.
2. **Front dépend fort du kernel jarvis** : plusieurs pages statiques (`admin.html`, `budget.html`, `capabilities.html`, `dashboard.html`, `home.html`) référencent des endpoints qu'on va supprimer. À vérifier page par page ; pour le MVP on peut ne servir que `index.html` (chat) et retirer les autres.
3. **SessionManager côté jarvis vs Hermes** : le jarvis SessionManager persiste en mémoire ; on peut le remplacer par un mapping léger `{ui_session_id → hermes_session_id}` (SQLite ou en mémoire). À trancher.
4. **Route Instant/CF/BG** : le front l'affiche peut-être (« route: I|CF|BG »). Comme Hermes ne route pas, on renvoie toujours `CF`. Impact UI à vérifier.
5. **Notifications proactives cross-tab** : si le user a deux onglets ouverts, la notif arrive-t-elle sur les deux ? Réponse : oui, le bridge broadcast à toutes les WS actives.

## Ce que ce plan n'inclut PAS

- Refactor du frontend (on garde tel quel, sauf purge des pages qui référencent des endpoints supprimés).
- Ajout de fonctionnalités neuves (elles peuvent attendre M8+).
- Refonte de l'authentification serveur-à-serveur entre le bridge et Hermes (le Bearer existant sur 127.0.0.1:8642 suffit).
- Refonte des skills ou des initiatives.

## À valider avant M1

1. Périmètre à supprimer OK ? (surtout : vision MediaPipe et voix LiveKit — c'est un peu de valeur perdue).
2. Auth WS : cookie httpOnly plutôt que query param ?
3. Notifications : option A (POST direct) plutôt que B (queue SQLite) ?
4. Dashboard Monde : dans le même sprint que M1-M6, ou après ?
5. Pour le fork : nouveau dossier `bras-droit-web/` dans le repo `bras-droit/` (privé) ; le code AGPL de jarvis-OS y sera en tant que dépendance de code (fork « source-only »), jamais publié.
