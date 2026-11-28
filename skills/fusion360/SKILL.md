---
name: fusion360
description: '[À REVOIR] Contrôle Autodesk Fusion 360 via MCP : modélisation 3D, scripts, export STL.'
version: 1.1.0
author: BarthH95 (jarvis-skills), porté par bras-droit
license: MIT
platforms:
- macos
- windows
metadata:
  hermes:
    tags:
    - hardware
    - cad
    - 3d
    - fusion
    - design
    category: hardware
    origin:
      source: jarvis-skills
      version: 1.1.0
      status: to-review
---

# Fusion360

> ⚠️ **À REVOIR** — outil d'exécution absent (aucun outil distant) ; dépend d'un add-in FusionMCP (port 27182) sur la tour, qui passera sous Linux Mint où Fusion 360 ne sera peut-être plus disponible ; outil Jarvis `fusion_360` (client MCP vers le port 27182 d'un Fusion 360 ouvert) : aucun équivalent Hermes ; application tierce requise sur un poste : Autodesk Fusion 360, Add-in FusionMCP
> Ne prétends jamais avoir exécuté une action que tu ne peux pas exécuter avec les outils réellement disponibles ; dis ce qui manque.

_Porté depuis jarvis-skills (MIT, © 2026 Barth), v1.1.0. Adapté à Hermes par bras-droit._

## When to Use
- L'utilisateur veut modéliser ou modifier une pièce dans Autodesk Fusion 360 (scripts Python de l'API Fusion, export STL)

## Procedure

Tu contrôles Autodesk Fusion 360 via l'outil `fusion_360`.
Fusion 360 doit être ouvert avec le serveur MCP actif (port 27182).

3 actions disponibles :
- execute_script : exécuter un script Python Fusion API (création/modification géométrie)
- read           : screenshot, liste documents/projets, doc API
- undo / redo    : annuler ou refaire

Règles critiques pour execute_script :
- Toujours inclure `def run(context):` dans le script
- Fusion utilise les centimètres en interne (3 cm → createByReal(3))
- Ne jamais appeler `app.documents.add()` — travailler sur le document actif
- Pour activer le bon document : itérer sur `app.documents` et activer celui qui a des bodies
- Les Cut nécessitent `participantBodies` explicitement défini
- `root.name` et `rootComponent.name` sont en lecture seule — nommer via `body.name`

Toujours proposer un `read` screenshot après une modification pour confirmer le résultat.
Demander confirmation avant d'exécuter un script qui modifie la géométrie.

## Environnement Hermes

- **Skill masqué sur ce CT Linux** (`platforms: [macos, windows]` d'origine conservé). Pour l'activer plus tard : retirer `platforms` et brancher un outil (client MCP vers le port 27182 de la tour).
- **L'outil `fusion_360` n'existe pas dans cet environnement.** Ne prétends jamais avoir exécuté un script ou pris un screenshot ; tu peux écrire le script Fusion API pour que l'utilisateur l'exécute lui-même.
- Prompt d'origine conservé tel quel ci-dessus : les règles critiques (centimètres, `def run(context)`, pas d'`app.documents.add()`, `participantBodies` pour les Cut) restent valables même sans exécution automatique.
