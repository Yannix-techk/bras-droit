---
name: bambulab-printer
description: '[À REVOIR] Contrôle une imprimante 3D BambuLab via MQTT.'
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
    - hardware
    - 3d-print
    - bambu
    category: hardware
    origin:
      source: jarvis-skills
      version: 1.1.0
      status: to-review
required_environment_variables:
- name: PRINTER_IP
  prompt: 'Adresse IP locale de la BambuLab (ex: 192.168.1.42)'
  required_for: full functionality
  help: 'Exemple : 192.168.1.42'
- name: PRINTER_SERIAL
  prompt: Numéro de série de l'imprimante (dans Bambu Studio → Settings → Printer)
  required_for: full functionality
  help: 'Exemple : 01P00A123456789'
- name: PRINTER_ACCESS_CODE
  prompt: Code d'accès à 8 chiffres (dans Bambu Studio → Settings → Printer)
  required_for: full functionality
  help: 'Exemple : 12345678 (secret : .env uniquement, jamais en mémoire)'
---

# Bambulab Printer

> ⚠️ **À REVOIR** — aucun outil d'exécution dans Hermes (status/print/cancel/slice) et PRINTER_IP / PRINTER_SERIAL / PRINTER_ACCESS_CODE non configurés (valeurs d'exemple dans l'ancien CT 108) ; outil Jarvis `printer_3d` (bambulabs_api/MQTT + OrcaSlicer CLI) : aucun équivalent Hermes
> Ne prétends jamais avoir exécuté une action que tu ne peux pas exécuter avec les outils réellement disponibles ; dis ce qui manque.

_Porté depuis jarvis-skills (MIT, © 2026 Barth), v1.1.0. Adapté à Hermes par bras-droit._

## When to Use
- L'utilisateur parle de son imprimante 3D BambuLab : état, progression, lancer ou annuler une impression
- Il fournit un STL/G-code et veut le préparer (slicing avec OrcaSlicer)

## When NOT to Use
- Modélisation 3D / CAO (voir le skill fusion360)

## Procedure

Tu contrôles une BambuLab via l'outil `printer_3d`.

Workflow standard :
1. Si l'utilisateur fournit un STL → proposer de slicer d'abord (action=slice)
2. Après le slice → confirmer avant de lancer l'impression (action=print)
3. Status disponible à tout moment (action=status)
4. Annulation possible si impression en cours (action=cancel)

Règles impératives :
- Toujours demander confirmation avant `print` ou `cancel`
- Vérifier le `status` avant de lancer une nouvelle impression
- Le slicing peut prendre jusqu'à 2 minutes — prévenir l'utilisateur
- Si PRINTER_IP / PRINTER_SERIAL / PRINTER_ACCESS_CODE manquants → orienter vers .env

## Environnement Hermes

- **L'outil `printer_3d` n'existe pas dans cet environnement.** N'annonce jamais avoir lancé, annulé ou lu l'état d'une impression. Explique que l'exécution n'est pas encore branchée.
- Tu peux quand même conseiller : workflow STL → slice → confirmation → impression, réglages de slicing, diagnostic d'après ce que l'utilisateur colle.
- Les identifiants (`PRINTER_ACCESS_CODE` surtout) vont dans `~/.env` uniquement : ne les demande pas en conversation et ne les mémorise jamais.

## Verification
Aucune action d'impression n'est affirmée sans un résultat d'outil réel.
