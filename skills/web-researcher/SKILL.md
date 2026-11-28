---
name: web-researcher
description: Recherche web avancée avec synthèse structurée et citations sources.
version: 1.1.0
author: BarthH95 (jarvis-skills), porté par bras-droit
license: MIT
platforms:
- macos
- windows
- linux
metadata:
  hermes:
    tags:
    - research
    - web
    - search
    category: research
    origin:
      source: jarvis-skills
      version: 1.1.0
      status: ported
    requires_toolsets:
    - web
---

# Web Researcher

_Porté depuis jarvis-skills (MIT, © 2026 Barth), v1.1.0. Adapté à Hermes par bras-droit._

## When to Use
- L'utilisateur demande une recherche, une analyse ou une synthèse d'informations en ligne
- Il veut des sources citées, ou la fraîcheur/la date d'une information

## When NOT to Use
- Question factuelle simple que tu connais déjà et qui ne dépend pas de la date

## Procedure

Quand l'utilisateur demande une recherche, une analyse ou une synthèse
d'informations en ligne :

1. Identifier les 3-5 requêtes de recherche les plus pertinentes
2. Effectuer chaque recherche avec l'outil `web_search` (puis `web_extract` pour lire une page)
3. Synthétiser les résultats en évitant la répétition
4. Citer systématiquement les sources avec leur URL
5. Indiquer la date des informations quand c'est pertinent

Format de réponse :
- Synthèse en 2-3 paragraphes maximum
- Section "Sources" en fin de réponse avec les URLs
- Mentionner si les informations sont récentes ou datées

## Environnement Hermes

- Recherche : `web_search`, une requête courte par appel (3 à 5 requêtes au total) ; lire une page : `web_extract`. Les outils `browser_*` seulement si la page exige du JavaScript.
- Cite uniquement des URLs réellement présentes dans les résultats. N'invente jamais une source : si aucune source n'est disponible, dis-le.

## Pitfalls
- Test du 2026-09-21 : le modèle local a répondu sans citer la source alors qu'elle était demandée. Vérifie que la section Sources est présente avant de répondre.

## Verification
La réponse se termine par une section « Sources » contenant de vraies URLs issues des résultats, et indique la date des informations.
