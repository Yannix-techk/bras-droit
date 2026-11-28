# Phase 2 — résultats (2026-09-21, LLM local Ollama qwen3.5:latest sur la tour)

## Bascule
- Mistral : clé/workspace incohérents (0 req/min, Large en 403 tier_not_allowed) -> abandonné pour ce soir, config gardée en commentaire dans config.yaml.
- LM Studio absent de la tour (la tour : PC-TOUR, RX 9060 XT). Ollama 0.34.2 déjà présent (écoute 0.0.0.0:11434), joignable depuis le CT 109.
- Hermes impose un PLANCHER de contexte de 64K (agent/model_metadata.py MINIMUM_CONTEXT_LENGTH) : qwen3:14b (40K) refusé ;
  seule exception : provider natif `lmstudio` + model.context_length explicite. qwen3.5:latest sert 262144 (arch hybride, 14,2 Go VRAM, 6,6 Go de poids).
- Config : model.provider=custom, base_url=http://192.168.50.40:11434/v1, default=qwen3.5:latest, AUCUNE key_env (sinon la clé Mistral serait envoyée au LLM local).

## Mesures (Sessions API, 1 session par test, sortie via SSE + poll GET /api/sessions/{id} 1 Hz)
| Test | Résultat | Latence | Appels LLM | Tokens (prompt / sortie) |
|---|---|---|---|---|
| t1 question simple (à froid) | OK, « JARVIS », « Sam » | 21,7 s (modèle chargé + prefill 13,6k) | 1 | 13 637 / 79 |
| t2 recherche web (à chaud) | OK, outil web_search (ring gratuit sans clé) ; source non citée malgré la demande | 4,5 s | 2 | 28 007 / 113 |
| t3set sans consigne | ÉCHEC : « j'ai retenu » sans appeler l'outil memory (rien écrit) | 2,2 s | 1 | 13 646 / 47 |
| t3set2 avec « utilise ton outil memory » | OK : memory.add(target=user) -> USER.md (reformulé « mot de passe de test ») | 5,3 s | 2 | 27 452 / 152 |
| t3get après restart du service | OK dans une NOUVELLE session | 3,4 s | 1 | 13 651 / 57 |

## GET /api/sessions/{id} pendant un tour : OUI, mis à jour par appel API
- t2 : à t=3 s (après le 1er appel, tour fini à ~4,5 s) : input=4, output=74, cache_read=13 641, api_call_count=1.
- Comptabilité : usage terminal `input_tokens` = DB `input_tokens` + DB `cache_read_tokens` (t2 : 725 + 27 282 = 28 007).
  => tokens réels d'un run = input + cache_read + output (+ reasoning). `estimated_cost_usd` = 0.0 en local.
- Granularité = 1 appel API (pas de comptage intra-génération) : le stop max_cost peut couper avant l'appel suivant, pas au milieu d'une génération.

## Divers
- Prompt système + outils Hermes ≈ 13,6k tokens par appel (≈ 13,1k en cache Ollama dès le 2e).
- Titres de session uniques (400 `invalid_title` sinon) : le bridge doit omettre le titre ou le suffixer.
- SIGTERM du service -> `status=1/FAILURE` (cosmétique).
- SQLite 3.40.1 : Hermes force journal_mode=DELETE (bug WAL-reset).
- Qualité qwen3.5 9,7B : tool calling correct, mais hallucine une action non faite (t3set) et reformule.
