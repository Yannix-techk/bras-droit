# initiatives — tâches proactives gouvernées

Scheduler indépendant, tourne sous `agent` sur CT 109 comme service systemd `initiatives.service`.
Utilise la Sessions API de Hermes pour les tours LLM (1 session par run), la Jobs API de Hermes n'est PAS utilisée.

## Modèle de données

Une **initiative** = une tâche récurrente définie dans `config.yaml` (à créer depuis `config.yaml.example`) :
- `name` : identifiant.
- `trigger` : `{type: cron, ...}` (crontab APScheduler) ou `{type: interval, minutes: N}`.
- `handler` : `module:function` — code Python exécuté à chaque tick.
- `objective` : texte court (documentation, pas envoyé au LLM sauf si le handler le fait).
- `autonomy` : 0 à 5. **Plafond dur = 1** (voir `models.MAX_AUTONOMY`). Toute action au-dessus doit demander validation.
- `max_cost` : `{tokens, duration_s, api_calls}` — appliqué avant/pendant/après le run.
- `state` : `enabled` par défaut.

Les **runs** sont journalisés dans SQLite (`state.db`) avec statut (`ok | refused | over_budget | error | stopped`), tokens, api_calls, durée, sortie.

## Application du `max_cost`

1. **Avant run** : `refuse` si l'initiative est verrouillée (dernier run en `error` répété), ou si le handler estime que le budget est trop bas.
2. **Pendant** : le client Hermes poll `GET /api/sessions/{id}` toutes les 1 s ; si `api_call_count > max_api_calls` ou durée > `max_duration_s`, il envoie `POST /v1/runs/{run_id}/stop`. Le run se termine `stopped`.
3. **Après** : les tokens réels (`input_tokens + cache_read_tokens + output_tokens + reasoning_tokens`) sont recalculés à partir de la session finale ; si `tokens > max_tokens`, le run est marqué `over_budget` (informatif, la coupe pendant est le vrai garde-fou puisque le comptage est par appel API).

Le modèle local coûte 0 $ (`estimated_cost_usd = 0.0`) : on ne compte qu'en tokens/appels/secondes.

## Initiatives livrées

- `ct_stopped_alert` (autonomie 0, aucun LLM) : interroge Proxmox toutes les 5 min via l'API `PVEAuditor`. Alerte Telegram directe (`sendMessage` sur le Bot API, indépendant du polling Hermes) sur transition `running -> stopped` d'un CT dont `onboot=1`. Retour à la normale = message de clôture. Une seule alerte par incident (dédoublonnage `alerts.incident_id`). CT 108 ignoré (onboot=0).
- `morning_brief` (autonomie 1, LLM) : cron 10:00 du lundi au vendredi. Utilise le skill `homelab-inventory` via Hermes. Si Ollama sur `192.168.50.40:11434` est injoignable, envoie un message court « briefing impossible, modèle hors ligne » plus l'état déterministe des CT depuis Proxmox. Budget : 3 appels API, 120 s, 25 000 tokens (voir `config.yaml.example`).

## Validations (autonomies > seuil)

Toute action qu'une initiative veut faire au-dessus de son autonomie autorisée devient un `PendingApproval` : un message Telegram est envoyé à `TELEGRAM_ALLOWED_USERS` (premier ID) ; si le choix est simple (2 options), on joint des boutons `Oui`/`Non` via `reply_markup: inline_keyboard`. Sinon, réponse texte attendue. **Non implémenté ce soir** — plafond réel à 1, initiatives livrées à 0 et 1, aucune ne demande.

## Fichiers

| Fichier | Rôle |
|---|---|
| `main.py` | entrée service, boucle APScheduler |
| `config.yaml` | déclaration des initiatives |
| `models.py` | SQLite : `runs`, `ct_state`, `alerts` |
| `settings.py` | lecture .env (tokens, ids, adresses) |
| `telegram.py` | `sendMessage` direct via Bot API |
| `proxmox.py` | client lecture seule Proxmox |
| `hermes_client.py` | Sessions API avec budget guard |
| `ct_alert.py` | handler initiative 1 |
| `morning_brief.py` | handler initiative 2 |
| `tests/` | scripts de test (simulé, budget, tour éteinte) |

## Installation

```bash
# sur CT 109 en tant que agent :
cd ~/initiatives
python3 -m pip install --user apscheduler pyyaml
sudo cp ../config/initiatives.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now initiatives
```
