---
name: homelab-inventory
description: Interroge l'API Proxmox VE en lecture seule pour dresser l'inventaire des VM/CT du homelab.
version: 0.1.0
author: Yannix-techk (bras-droit)
license: AGPL-3.0-or-later
platforms:
- linux
metadata:
  hermes:
    tags:
    - homelab
    - proxmox
    - infra
    - inventory
    category: infra
    requires_toolsets:
    - terminal
    origin:
      source: bras-droit
      status: ported
required_environment_variables:
- name: PROXMOX_TOKEN_ID
  prompt: "Proxmox API token id (ex: agent@pve!lecture)"
  required_for: full functionality
- name: PROXMOX_TOKEN_SECRET
  prompt: "Proxmox API token secret (UUID)"
  required_for: full functionality
  help: "Secret : ~/.env uniquement, jamais en conversation, jamais en mémoire."
---

# Homelab Inventory

_Skill bras-droit — accès Proxmox VE en lecture seule (rôle PVEAuditor). Ne fait rien de destructif : ni start, ni stop, ni backup, ni suppression._

## When to Use
- L'utilisateur demande l'état, la liste, les ressources, l'uptime ou la configuration des VM/conteneurs du homelab.
- Il veut savoir « qu'est-ce qui tourne », « qui utilise la RAM/CPU », « quel CT est arrêté », « quel stockage est plein ».
- Diagnostic léger avant une action manuelle (que l'utilisateur exécutera lui-même).

## When NOT to Use
- L'utilisateur veut démarrer/arrêter/rebooter/backuper/supprimer une VM ou un CT : refuse — ce token est en lecture seule (PVEAuditor). Explique-le et propose la commande qu'il pourra lancer lui-même via `pct` ou l'interface web.
- Modifications sur l'hôte Proxmox (config disque, réseau, users, storages) : idem, hors périmètre.
- `PROXMOX_TOKEN_ID` ou `PROXMOX_TOKEN_SECRET` absents de `~/.env` : dis-le et demande à l'utilisateur de les ajouter, sans jamais afficher la valeur.

## Environnement Hermes

- Outil : `terminal` avec `curl`. Aucune bibliothèque tierce requise.
- Endpoint : `https://192.168.50.10:8006/api2/json/`, certificat auto-signé (`-k`).
- Authentification : header `Authorization: PVEAPIToken=$PROXMOX_TOKEN_ID=$PROXMOX_TOKEN_SECRET`.
- **Ne jamais afficher** la valeur du secret, ni le header brut, ni l'URL contenant le token, dans la réponse — ni dans un exemple de commande, ni dans un extrait de log.
- Toujours ajouter `-s` à `curl` pour éviter les barres de progression, et `-o /dev/null -w '%{http_code}'` si on veut juste le code HTTP.

## Procedure

Étape 1 — vérifier les variables :
```bash
[ -n "$PROXMOX_TOKEN_ID" ] && [ -n "$PROXMOX_TOKEN_SECRET" ] && echo OK || echo MISSING
```
Si `MISSING` : dis-le et arrête.

Étape 2 — appels API en lecture seule utiles (choisir selon la question) :

- **Liste des nœuds** : `GET /nodes` — champs : `node`, `status`, `cpu`, `maxcpu`, `mem`, `maxmem`, `uptime`.
- **Liste globale VM+CT** : `GET /cluster/resources?type=vm` — champs : `vmid`, `name`, `type` (`lxc`/`qemu`), `status`, `node`, `maxmem`, `maxdisk`, `uptime`, `cpu`, `mem`, `disk`.
- **Détail config d'un CT** : `GET /nodes/{node}/lxc/{vmid}/config` — utile pour cores, memory, swap, onboot, rootfs, mp*, net*.
- **Détail config d'une VM** : `GET /nodes/{node}/qemu/{vmid}/config`.
- **Stockages** : `GET /nodes/{node}/storage` — champs : `storage`, `type`, `active`, `enabled`, `total`, `used`, `avail`, `used_fraction`.
- **Snapshots d'un CT** : `GET /nodes/{node}/lxc/{vmid}/snapshot`.
- **Version PVE** : `GET /version`.

Modèle d'appel (avec `jq` pour formater) :
```bash
curl -sk -H "Authorization: PVEAPIToken=$PROXMOX_TOKEN_ID=$PROXMOX_TOKEN_SECRET" \
  https://192.168.50.10:8006/api2/json/cluster/resources?type=vm | jq '.data[] | {vmid, name, type, status, node}'
```

Étape 3 — répondre en français, court, en tableau si plusieurs éléments. Chaque chiffre cité doit venir d'une réponse API réelle de la conversation (pas de mémoire, pas d'invention).

Étape 4 — si l'utilisateur demande une action modifiante, refuse poliment (token en lecture seule) et propose la commande `pct` / `qm` qu'il pourra lancer lui-même sur l'hôte, avec un rappel de faire un `pct config`/`qm config` avant.

## Pitfalls
- Ne pas confondre `mem` (utilisé) et `maxmem` (alloué). L'unité est l'octet.
- `uptime` est en secondes.
- Un CT `status: stopped` n'expose pas `cpu`/`mem` courants.
- Les CT snapshots incluent une entrée `current` (l'état vivant) — la filtrer si on ne veut que les vrais snapshots.
- Le certificat de l'hôte est auto-signé : `curl -k` est intentionnel. Si l'utilisateur veut valider, il peut ajouter le CA racine à `/etc/ssl/certs/`.
- La ligne `-D-` de curl expose les headers de réponse (utile pour debug), mais **jamais** afficher `-D-` sur la requête sortante qui contient le header `Authorization`.

## Verification
Chaque chiffre cité (RAM, CPU, uptime, disque) provient d'une réponse API réelle de cette conversation, avec le nœud et le `vmid` correspondants nommés.
