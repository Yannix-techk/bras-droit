# Mesures Ollama sur la tour : lecture du prompt et génération (2026-11-26)

Matériel : AMD Ryzen 5 7500F, 32 Go de DDR5-6000, AMD Radeon RX 9060 XT 16 Go, Windows. Ollama 0.40.11,
`gpt-oss:20b`, contexte de 131 072 tokens (celui qu'utilise Hermes), `temperature: 0`. Backend ROCm
(bibliothèque `rocm_v7_1`, `gfx1200`, d'après le journal d'Ollama). Appels lancés depuis le
conteneur de l'agent, hors briefing et sans initiative en cours. Script : [`bench/mesure_ollama.py`](../bench/mesure_ollama.py).

**Mise à jour du 2026-11-28.** Ces mesures datent d'avant la coupure des outils de Hermes (voir le README, « Trouvé et corrigé ») : depuis, le premier appel d'un tour compte 9 252 tokens au lieu de 13 636 (même question sans outil, un seul appel, session jetable), relus en 6,5 s juste après un chargement du modèle.

## Résultats bruts

| Appel | Chargement | Tokens de prompt | Lecture du prompt | Tokens générés | Génération | Durée totale |
|---|---|---|---|---|---|---|
| chauffe (modèle déchargé) | 14,85 s | 74 | 0,24 s | 16 | 0,26 s | 15,37 s |
| session 1, consignes lues en entier | 0,01 s | 13 906 | 10,20 s (1 363 tok/s) | 396 | 12,04 s (32,9 tok/s) | 22,36 s |
| session 1, préfixe en cache | 0 | 13 924 | 0,13 s | 400 | 12,15 s (32,9 tok/s) | 12,38 s |
| session 2, consignes lues en entier | 0 | 13 906 | 10,26 s (1 355 tok/s) | 400 | 12,20 s (32,8 tok/s) | 22,64 s |
| session 2, préfixe en cache | 0 | 13 924 | 0,11 s | 175 | 5,27 s (33,2 tok/s) | 5,48 s |
| session 3, consignes lues en entier | 0 | 13 909 | 10,28 s (1 354 tok/s) | 324 | 9,81 s (33,0 tok/s) | 20,27 s |
| session 3, préfixe en cache | 0 | 13 927 | 0,10 s | 106 | 3,17 s (33,5 tok/s) | 3,37 s |
| prompt court, génération longue | 0 | 85 | 0,12 s | 600 | 9,79 s (61,3 tok/s) | 10,00 s |

Ollama compte dans `prompt_eval_count` les tokens repris du cache : pour les appels « préfixe en cache », seule la
durée (0,1 s) montre qu'ils n'ont pas été relus.

## Ce qu'on en retire

- **Lecture du prompt : environ 1 350 tokens/s.** Les consignes et outils de Hermes (13 636 tokens au premier appel
  d'un vrai tour, question comprise ; le banc utilise un texte de même taille, 13 906 tokens) coûtent donc
  **environ 10 s quand tout est à relire**. Le banc rend chaque session unique pour mesurer ce pire cas ; en usage
  réel, les consignes sont les mêmes d'une session à l'autre et Ollama les reprend du cache en 0,1 s tant que le
  modèle reste chargé.
- **Génération : environ 33 tokens/s avec 14 000 tokens de contexte**, contre environ 61 tokens/s avec un contexte
  court. Le contexte long ralentit chaque token généré.
- **Chargement du modèle** quand il a été déchargé (après 5 minutes sans requête, `OLLAMA_KEEP_ALIVE`) : environ 15 s.
- Vrais tours de JARVIS mesurés le même soir (sessions jetables, en lecture seule) : voir le README, section
  « Mesures sur ce matériel ». Une question sans outil (35 s) est entièrement de la génération ; avec une recherche
  web (278 s), le tour lui-même demande environ 55 s (2,9 s d'outils, 52 s de calcul) et attend le reste derrière
  des traitements de fond de Hermes, d'après le journal du serveur Ollama (voir le README).

## Modèles installés, même banc (contexte de 16 K pour tous)

Même script, appelé directement sur Ollama pour chaque modèle déjà installé sur la tour, avec un contexte commun de
16 384 tokens (`qwen3:32b` ne tient pas en VRAM). Médianes sur 3 sessions ; « contexte long » = environ 14 000 à
15 000 tokens de consignes.

| Modèle | Taille | Chargement | Lecture du prompt | Génération, contexte long | Génération, contexte court |
|---|---|---|---|---|---|
| `gpt-oss:20b` (MoE, MXFP4) | 13,8 Go | 12,4 s | 1 362 tok/s | 34,0 tok/s | 65,0 tok/s |
| `qwen3.5` (9,7 B, Q4_K_M) | 6,6 Go | 6,9 s | 1 954 tok/s | 45,2 tok/s | 48,4 tok/s |
| `qwen3:8b` (Q4_K_M) | 5,2 Go | 7,1 s | 840 tok/s | 37,9 tok/s | 52,8 tok/s |
| `qwen3:14b` (Q4_K_M) | 9,3 Go | 12,9 s | 822 tok/s | 22,9 tok/s | 31,5 tok/s |
| `qwen3:32b` (Q4_K_M) | 20,2 Go, **plus que la VRAM** | 20,8 s | 120 tok/s | **2,3 tok/s** | 5,6 tok/s |

- Un modèle qui dépasse les 16 Go de VRAM déborde en mémoire système et devient inutilisable pour une conversation
  (2,3 tokens/s). C'est la quantité de VRAM qui fixe la taille des modèles utilisables ; une carte de 16 Go plus
  rapide n'y change rien.
- `qwen3:14b` et `qwen3:32b` ne sont de toute façon pas utilisables avec Hermes, qui exige un contexte annoncé d'au
  moins 64 K (voir `docs/model-compare-2026-09-22.md`).
- Ce banc mesure des débits, pas la qualité des réponses : la comparaison de qualité (`bench/model_compare.py`) passe
  par Hermes et demande de changer le modèle actif, ce qui n'a pas été fait ici.
