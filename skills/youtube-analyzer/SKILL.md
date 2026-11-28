---
name: youtube-analyzer
description: Analyse les performances YouTube et suggère des améliorations.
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
    - youtube
    - analytics
    - content
    - creator
    category: media
    origin:
      source: jarvis-skills
      version: 1.1.0
      status: ported
    requires_toolsets:
    - terminal
required_environment_variables:
- name: YOUTUBE_API_KEY
  prompt: YOUTUBE_API_KEY
  required_for: full functionality
- name: YOUTUBE_CHANNEL_ID
  prompt: YOUTUBE_CHANNEL_ID
  required_for: full functionality
---

# Youtube Analyzer

_Porté depuis jarvis-skills (MIT, © 2026 Barth), v1.1.0. Adapté à Hermes par bras-droit._

## When to Use
- L'utilisateur demande des statistiques, une analyse de performances ou des idées pour sa chaîne YouTube
- Il veut comparer ses dernières vidéos ou choisir des sujets

## When NOT to Use
- YOUTUBE_API_KEY / YOUTUBE_CHANNEL_ID ne sont pas configurés : dis-le et demande de les ajouter à ~/.env (jamais en conversation)

## Procedure

Quand l'utilisateur demande des analyses ou conseils YouTube :

1. Utiliser les données disponibles via l'API YouTube Data v3 (voir « Environnement Hermes »)
2. Analyser les tendances : vues, rétention, croissance abonnés
3. Identifier les vidéos qui surperforment et pourquoi
4. Suggérer des sujets basés sur les tendances de la thématique de la chaîne
5. Proposer des améliorations concrètes (titres, thumbnails, hooks)

Toujours baser les suggestions sur les données, pas sur des généralités.

## Environnement Hermes

Pas d'outil `analytics` dans Hermes : interroge l'API YouTube Data v3 avec `terminal` et `curl -s`, via les variables d'environnement `$YOUTUBE_API_KEY` et `$YOUTUBE_CHANNEL_ID`.
N'affiche jamais la clé, ni une URL complète contenant `key=`, dans ta réponse.
1. Stats de la chaîne : `channels?part=snippet,statistics,contentDetails&id=$YOUTUBE_CHANNEL_ID&key=$YOUTUBE_API_KEY` (abonnés, vues, nombre de vidéos ; `contentDetails.relatedPlaylists.uploads` donne la playlist des uploads).
2. 5 dernières vidéos : `playlistItems?part=contentDetails&playlistId=<uploads>&maxResults=5&key=...`, puis `videos?part=snippet,statistics&id=<id1,id2,...>&key=...` (vues, likes, commentaires, date, titre).
3. Base URL : `https://www.googleapis.com/youtube/v3/`. Quota : 10 000 unités/jour ; channels, videos et playlistItems coûtent 1, `search` coûte 100 (à éviter).
4. La rétention et le temps de visionnage ne sont PAS disponibles avec une simple clé API (YouTube Analytics API + OAuth requis) : dis-le au lieu de les inventer.
Le contexte de la chaîne (thématique, cadence) vient de l'utilisateur ou des données : ne suppose rien.

## Verification
Chaque chiffre cité provient d'une réponse d'API réelle de cette conversation.
