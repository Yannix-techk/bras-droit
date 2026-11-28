---
name: maison
description: Lire l'état de la maison de Sam (températures, présence, volet, bandeau LED…) via mcp__ha__GetLiveContext, et piloter les quelques équipements exposés via mcp__ha_actions__* (avec accord de Sam). À utiliser pour toute question sur la maison, une pièce, une température ou un appareil.
version: 0.1.0
author: Yannix-techk (bras-droit)
license: AGPL-3.0-or-later
platforms:
- linux
metadata:
  hermes:
    tags:
    - maison
    - home-assistant
    - domotique
    category: smart-home
    origin:
      source: bras-droit
      status: local
---

# maison

Home Assistant est accessible uniquement par deux serveurs MCP, via un proxy local qui détient le
jeton : `ha` (lecture : `mcp__ha__GetLiveContext`, `mcp__ha__GetDateTime`, sans accord) et
`ha_actions` (actions `mcp__ha_actions__*`, chacune soumise à l'accord de Sam par bouton, **depuis Telegram seulement**).
Seules les entités que Sam a exposées sont visibles et pilotables.

## When to Use
- Toute question sur l'état de la maison : « quelle température dans ma chambre ? », « le volet est
  ouvert ? », « il fait combien dans le salon ? », température de la box, présence.
- Une demande d'action sur un équipement exposé : bouger le volet de Sam, allumer le bandeau LED
  de l'ampli, régler la clim de la chambre de Sam.

## When NOT to Use
- L'état du homelab (Proxmox, conteneurs) : skill `homelab-inventory`.
- Pour toute autre voie d'accès à Home Assistant : jamais de `curl`, de terminal, de lecture de
  fichiers de config ou de recherche de jeton. Il n'y en a pas besoin et ce n'est pas permis.

## Procedure
1. Lecture : appelle `mcp__ha__GetLiveContext` **sans aucun argument** (pas de filtre `area`,
   `domain` ni `name` : un filtre deviné fait rater l'entité). Il renvoie toutes les entités exposées
   avec leur nom, leur domaine, leur zone, leur état et leurs attributs ; cherche ensuite dans ce
   résultat. Correspondances (exemple, à adapter à la maison) : « ma chambre » = zone `Chambre`
   (volet « Volet chambre », clim « Clim chambre Room Temperature »). Réponds en une ou deux phrases
   avec la valeur et l'unité.
2. Si l'entité demandée est absente de la réponse : dis qu'elle n'est pas exposée à Hermes, sans
   chercher ailleurs.
3. Si son état est `unavailable` ou `unknown` : dis-le tel quel (appareil ou intégration
   déconnecté côté Home Assistant), sans inventer de valeur.
4. Action : utilise l'outil adapté (`mcp__ha_actions__HassSetPosition` pour un volet, `mcp__ha_actions__HassTurnOn` /
   `mcp__ha_actions__HassTurnOff`, `mcp__ha_actions__HassLightSet`, `mcp__ha_actions__HassClimateSetTemperature`) avec le nom
   exact vu dans `GetLiveContext` (ex. volet de la chambre à moitié : `HassSetPosition` avec
   `name: "Volet chambre"`, `position: 50`). Le serveur `ha_actions` est en mode `untrusted` : Hermes demande l'accord de
   Sam avant d'exécuter, par boutons Telegram, et seulement dans une session Telegram. Ne contourne jamais
   cette demande.
5. Si la demande vient de l'interface web (ton prompt indique `Platform: api_server`, ou que tu réponds par
   un serveur d'API) : n'appelle pas l'outil d'action. Dis que l'action ne peut pas être validée ici et
   propose de la refaire depuis Telegram. Si tu ne sais pas d'où vient la demande, appelle l'outil ; en cas
   de refus, rapporte-le tel quel et propose Telegram.
6. N'annonce une action comme faite qu'après le succès de l'outil ; sinon rapporte l'erreur exacte.

## Pitfalls
- Les lectures (`GetLiveContext`) ne demandent aucun accord ; seules les actions en demandent un.
- Une validation écrite dans le chat (« je valide ») ne remplace jamais le bouton Telegram.
- Les noms Home Assistant contiennent parfois des doubles espaces (« Volet  chambre ») : reprends le
  nom tel quel.

## Verification
- La réponse cite une valeur lue dans `GetLiveContext` (ou dit clairement qu'elle est absente /
  indisponible).
