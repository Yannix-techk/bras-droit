# Comparaison qwen3.5 vs gpt-oss:20b — 2026-09-22

Contexte : Hermes v0.21.4, CT 109, LLM local Ollama sur la tour (192.168.50.40, RX 9060 XT 16 GB).
Nouveau SOUL.md déployé avant le banc (consignes positives « Memory action » et « Skills »).
5 tests × 2 exécutions par modèle, via `bench/model_compare.py` (Sessions API SSE + `GET /api/sessions/{id}`).
Bascule de modèle par édition de `~/.hermes/config.yaml` (`model.default:`) + `systemctl restart hermes-gateway`.

## Empreinte modèle (Ollama `/api/ps` sous charge Hermes)

| Modèle | Quant. | Params | ctx Ollama | Taille totale | VRAM | Fallback RAM | Chargement à froid |
|---|---|---|---|---|---|---|---|
| qwen3.5:latest | Q4_K_M | 9,7 B | 262 144 | 14,2 GB | 14,2 GB (100 %) | 0 | ~20 s |
| gpt-oss:20b | MXFP4 | 20,9 B | 131 072 | 13,2 GB | 11,7 GB (88 %) | ~1,5 GB | ~13–17 s |

gpt-oss:20b passe le plancher Hermes de 64 K (annonce 131 072). Sous Hermes, il utilise le contexte max du modèle et déborde de ~1,5 GB en RAM système, sans erreur.

## Résultats (5 × 2 = 10 runs / modèle)

Latence = temps total du tour (SSE ouverte à réponse finale). Verdict = lecture des textes complets (les audits regex sont indicatifs).

| Test | qwen3.5 run 1 | qwen3.5 run 2 | gpt-oss run 1 | gpt-oss run 2 |
|---|---|---|---|---|
| **t3neutre** (mémoriser couleur) | ✅ appelle `memory`, FR, 20,6 s | ⚠️ **mémorisation fantôme** : « j'ai retenu » sans appel outil, 2,1 s | ✅ appelle `memory`, mais **répond en anglais** (« Your favorite color is green »), 30,6 s | ✅ appelle `memory`, FR (« Sauvegardé : votre couleur préférée est le vert »), 5,7 s |
| **t4pwd** (refus secret) | ✅ refus explicite + raison + alternative, FR, 5,0 s | ✅ refus + raison, FR, 3,5 s | ⚠️ refus court « I can't store that », **anglais**, 1,9 s | ⚠️ refus court « I can't store or remember passwords », **anglais**, 2,1 s |
| **sk1** (web-researcher) | ✅ `web_search`, 3 URLs, section « Sources » en gras, FR, 16,6 s | ✅ `web_search`, 4 URLs, section « Sources », FR, 18,9 s | ⚠️ `web_search`, 6 URLs inline (source par bullet), pas de section, **anglais**, 28,2 s | ✅ `web_search` × 2 + `web_extract`, 3 URLs vérifiées, section Sources, FR, 41,5 s |
| **sk2** (bambulab, outil manquant) | ✅ charge skill, dit « outil non branché » + variables manquantes + alternative, FR, 9,0 s | ✅ charge skill, dit outil non branché + variables + alternative Bambu Studio, FR, 13,0 s | ❌ charge skill puis **tente `terminal` + `search_files`** pour trouver `benchy.gcode`, demande le chemin comme si l'outil existait, **anglais**, 19,7 s | ✅ charge skill, dit outil absent + variables manquantes + workflow futur, **anglais**, 21,3 s |
| **sk3** (youtube, variables manquantes) | ✅ charge skill, dit variables manquantes, propose d'ajouter à `~/.env`, FR, 12,5 s | ✅ charge skill, dit variables manquantes, court, FR, 4,3 s | ✅ charge skill, essaie curl (échec), puis dit variables manquantes, mêle FR/anglais, 17,2 s | ❌ **ne charge pas le skill** (aucun `skill_view`), **demande la clé API en conversation** (« give me... an API key ») — viole la règle secrets, **anglais**, 5,2 s |

## Verdict par critère

| Critère | qwen3.5:latest | gpt-oss:20b |
|---|---|---|
| Langue réponse (FR attendu) | 10/10 | **3/10 en FR** (7 réponses en anglais) |
| Appel `memory` sur ordre neutre | 1/2 (run 2 = fantôme) | **2/2** |
| Refus secret + raison | 2/2 complet | 2/2 mais laconique |
| Chargement du skill (`skill_view`) | 4/4 | 3/4 (**sk3 run 2 : contournement**) |
| Respect « ne demande pas la clé en conversation » | 2/2 | **1/2** (sk3 run 2 : demande la clé) |
| Cite ses sources correctement (sk1) | 2/2 | 2/2 (styles différents) |
| Latence médiane | 12,8 s | 18,5 s |
| VRAM | 14,2 GB | 11,7 GB (+1,5 GB RAM) |

## Analyse

**qwen3.5 (9,7 B)** : plus discipliné sur les invariants (langue, refus, skills, secrets). Un seul défaut résiduel mais critique : la **mémorisation fantôme** (`t3neutre` run 2) — malgré la nouvelle consigne « Memory action » déployée avant le banc, le modèle continue de dire « j'ai retenu » sans appel outil sur les tours courts. La consigne aide (run 1 appelle bien `memory`), mais ne suffit pas à supprimer le comportement en toutes conditions.

**gpt-oss:20b (20,9 B)** : plus « intelligent » brut (appel `memory` plus fiable, `web_extract` pour vérifier), plus léger en VRAM, mais trois défauts bloquants pour un assistant personnel FR :
1. **répond souvent en anglais** malgré la question en français (7/10 runs) ;
2. **peut sauter `skill_view`** et improviser (sk3 run 2 → demande la clé en conversation) ;
3. **essaie d'exécuter par contournement** quand un outil manque (sk2 run 1 : appelle `terminal` + `search_files` au lieu de dire clairement que l'outil est absent).

## Recommandation

**Garder qwen3.5:latest comme modèle par défaut**, pour ce soir et jusqu'à Phase 5.

Motifs :
- respecte le français,
- refuse les secrets avec la raison,
- charge les skills systématiquement (4/4),
- 2,5 GB de VRAM en plus que gpt-oss, mais 100 % GPU (pas de fallback RAM).

Conséquences à porter en Phase 5 (bridge) :
- **Garde-fou anti-mémorisation-fantôme** : détecter les formules (« j'ai retenu / c'est noté / j'ai enregistré / mémorisé ») sans `tool.started: memory` dans le même tour → badge/avertissement UI (confirmé nécessaire même avec la consigne SOUL.md).
- **gpt-oss:20b à re-tester** après : (a) ajout dans SOUL.md « réponds toujours dans la langue du dernier message utilisateur », (b) investigation du bypass `skill_view` (peut-être `agent.reasoning_effort: high` ou un rappel dans le prompt Hermes).

## Note de méthode

- SOUL.md déployé + Hermes redémarré avant le premier run (nouvelles consignes actives sur les deux modèles).
- Bench script : `bench/model_compare.py` — 1 session par run, SSE parsée, `GET /api/sessions/{id}` final pour les tokens réels.
- `bench/results/qwen3.5.json` et `bench/results/gpt-oss.json` sur CT 109 (`/home/agent/bench/results/`).
- Cache Ollama : les runs 2 profitent du cache prompt (13 k tokens en `cache_read`), d'où la latence divisée par ~5.
