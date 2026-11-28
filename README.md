# JARVIS (bras-droit) : un agent personnel local pour la maison et le homelab

*[English version](README.en.md)*

> **En bref**
> - **Ce qu'il fait** : il lit et pilote la maison (Home Assistant), surveille le homelab (Proxmox) et prend des
>   initiatives sous budget (briefing du matin, alertes).
> - **Où il tourne** : entièrement à la maison, `gpt-oss:20b` sur une carte graphique grand public de 16 Go ; rien
>   n'est exposé sur Internet.
> - **La règle** : l'agent prépare, l'humain valide ; agir sur la maison demande un bouton, les outils risqués du
>   modèle sont coupés.
> - **Ce qui est mesuré** : lecture du prompt, génération, vrais tours de l'agent et un test réel de code.
> - **Ce que changerait une RTX 5080** : des réponses plus rapides et la voix en temps réel ; pas un meilleur code.

**Sommaire** : [Ce que fait JARVIS](#ce-que-fait-jarvis) · [Pourquoi local](#pourquoi-cest-un-agent-local) ·
[Architecture](#architecture) · [Provenance](#provenance--ce-qui-vient-doù) · [Choix techniques](#choix-techniques) ·
[Trouvé et corrigé](#trouvé-et-corrigé--le-terminal-du-modèle) · [Matériel et mesures](#matériel) ·
[RTX 5080](#ce-que-changerait-une-rtx-5080-16-go) · [Essayer rapidement](#essayer-rapidement) ·
[Installation](#installation) · [Tests](#tests) · [Suite du projet](#suite-du-projet) ·
[Limites connues](#limites-connues) · [Licence](#licence)

**Le besoin.** Quand on fait tourner un homelab et Home Assistant, on passe beaucoup de temps à vérifier
que tout tourne, à remarquer ce qui s'est arrêté et à piloter la maison depuis plusieurs interfaces.
JARVIS donne un seul interlocuteur qui connaît l'état de la maison et des serveurs, prévient quand
quelque chose casse et prépare les actions sans les faire de lui-même. Il tourne en local parce qu'il
voit tout le réseau domestique : ces données n'ont pas à partir chez un fournisseur de modèles.

**Réutilisable** par toute personne qui a un homelab et Home Assistant : adresses, comptes et
initiatives se déclarent dans la configuration.

JARVIS est un assistant personnel qui tourne **entièrement sur du matériel à la maison** : un petit
serveur Proxmox héberge l'agent, une tour avec une carte graphique grand public fait tourner le modèle
de langage. Il répond dans une application web (installable en PWA) et sur Telegram, surveille le
homelab, lit et pilote Home Assistant, et prend des **initiatives** (briefing du matin, alertes) sous
des budgets explicites.

La règle derrière chaque choix : **l'agent prépare, l'humain valide**. Lire est libre ; agir sur la
maison demande un accord explicite ; rien n'est exposé sur Internet.

<p align="center"><img src="docs/captures/interface.jpg" alt="L'application web de JARVIS" width="900"></p>
<p align="center"><em>L'application web : JARVIS lit l'état du store dans Home Assistant ; à gauche, les notifications, à droite, la conversation.</em></p>

---

## Ce que fait JARVIS

| Capacité | Comment | Modèle ? |
|---|---|---|
| Conversation (application web et Telegram) | sessions [Hermes Agent](https://github.com/NousResearch/hermes-agent), mémoire persistante, skills | oui, local |
| Maison : lire l'état | Home Assistant par MCP (`GetLiveContext`) | oui, local |
| Maison : agir (volet, lumières, clim) | actions MCP de Home Assistant, **chacune validée par un humain**, par bouton, depuis Telegram seulement ; pas disponibles depuis l'application web (voir « Limites connues ») | oui, local |
| Inventaire du homelab à la demande | **suspendu** : le skill `homelab-inventory` passait par le terminal, désactivé (voir « Trouvé et corrigé ») | — |
| Alerte : un conteneur s'est arrêté | toutes les 5 min, déterministe, une alerte par incident et un message de retour à la normale | non |
| Alerte : sauvegarde trop ancienne | toutes les heures, d'après l'historique des tâches vzdump | non |
| Briefing du matin | jours ouvrés à 10 h, état du homelab collecté en Python (API Proxmox, jeton en lecture seule `PVEAuditor`), budget plafonné ; version courte de secours si le modèle est hors ligne | oui, local |
| Notifications sur le téléphone | ntfy auto-hébergé, un jeton en écriture seule par sujet, envoyées par les initiatives ; l'envoi décidé par le modèle (skill `notifier`) est suspendu | non |
| Questions sur un corpus de documents isolé | scan de secrets, copie expurgée, index sémantique local, banc noté | oui, local |

<p align="center"><img src="docs/captures/validation-telegram.png" alt="Demande de validation sur Telegram, avec ses boutons" width="420"></p>
<p align="center"><em>Une action sur la maison attend un accord : Hermes le demande sur Telegram, avec des boutons.</em></p>
<!-- À COMPLÉTER si elle existe : docs/captures/action-reussie-telegram.png à côté (une action réellement exécutée après validation). -->

---

## Pourquoi c'est un agent *local*

- **Le modèle tourne à la maison.** `gpt-oss:20b` servi par Ollama sur la carte graphique de la tour
  (AMD Radeon RX 9060 XT, 16 Go, backend ROCm d'après le journal d'Ollama) : 11,7 Go de VRAM et environ 1,5 Go de RAM avec un contexte de
  128 K. Modèle de secours : `qwen3.5`. La comparaison qui a mené à ce choix est dans
  [`docs/model-compare-2026-09-22.md`](docs/model-compare-2026-09-22.md).
- **Les embeddings aussi** : `qwen3-embedding:0.6b` sur le processeur de la tour (la carte graphique
  est occupée par le modèle de conversation), recherche cosinus en Python pur, sans base vectorielle.
- **Ce qui reste à la maison, ce qui sort.** Le modèle, la mémoire de l'agent et les données
  (conversations, état de la maison et du homelab) restent sur le réseau local. Seuls deux flux
  emportent du contenu sur Internet : **Telegram**, dont les messages passent par ses serveurs, et la
  **recherche web** de l'agent. L'application web fonctionne sans eux.
- **Tailscale**, qui donne l'accès depuis l'extérieur, échange des métadonnées de connexion avec ses
  serveurs de coordination ; le trafic lui-même reste chiffré de bout en bout.
- **Tolérant à l'absence de la tour.** Quand elle est éteinte, l'agent le dit tout de suite, le
  briefing passe en rapport déterministe, et les alertes continuent (elles n'utilisent pas de modèle).

  <table><tr>
  <td width="50%"><img src="docs/captures/briefing-telegram-2026-11-28.png" alt="Briefing rédigé par le modèle"></td>
  <td width="50%"><img src="docs/captures/briefing-telegram-2026-11-27.png" alt="Briefing de secours, modèle hors ligne"></td>
  </tr><tr>
  <td><em>Briefing rédigé par le modèle.</em></td>
  <td><em>Version de secours, modèle hors ligne : l'état des conteneurs, sans modèle.</em></td>
  </tr></table>

- **Le coût se compte en tokens, en appels et en secondes**, pas en euros : chaque tour de modèle
  d'une initiative a un budget ferme (`max_tokens`, `max_api_calls`, `max_duration_s`) et le run est
  arrêté, entre deux appels au modèle, dès qu'il le dépasse.

---

## Architecture

```mermaid
flowchart LR
    subgraph Clients
        PWA["Téléphone / PC<br/>application web (PWA)"]
        TG["Application Telegram"]
    end

    subgraph Internet["Internet (seuls flux sortants qui emportent du contenu)"]
        TGS["Serveurs de Telegram"]
        WEB["Recherche web"]
    end

    subgraph Edge["Conteneur : passerelle Tailscale"]
        TS["tailscale serve<br/>HTTPS, tailnet seulement"]
    end

    subgraph Agent["Conteneur : agent (Debian 12, non privilégié, nftables : refus par défaut en entrée)"]
        UI["bras-droit-web<br/>UI + pont WebSocket"]
        HERMES["Hermes Agent<br/>Sessions API sur 127.0.0.1<br/>mémoire, skills, Telegram"]
        TERM["terminal de Hermes<br/>désactivé"]
        INIT["initiatives<br/>APScheduler, budgets,<br/>plafond d'autonomie, SQLite"]
        PROXY["proxy « MCP seulement »<br/>détient le jeton HA"]
    end

    subgraph Maison
        HA["Home Assistant<br/>serveur MCP"]
        PVE["API Proxmox<br/>jeton en lecture seule"]
        NTFY["ntfy<br/>(auto-hébergé)"]
    end

    subgraph Tour["Tour (carte graphique)"]
        OLLAMA["Ollama<br/>gpt-oss:20b, qwen3-embedding"]
        SB["dossier bac à sable<br/>(compte Windows restreint)"]
    end

    PWA --> TS --> UI
    TG <--> TGS <--> HERMES
    HERMES -- "recherche web" --> WEB
    HERMES -. "outil terminal, coupé" .-> TERM
    UI -- "SSE ⇄ WebSocket" --> HERMES
    INIT -- "1 session par run" --> HERMES
    INIT -- "notifications, validations" --> UI
    INIT --> NTFY
    INIT --> PVE
    HERMES -- "API compatible OpenAI" --> OLLAMA
    HERMES -- "MCP" --> PROXY --> HA
    INIT -- "SSH, écriture seulement dans le bac à sable" --> SB
```

Trois services tournent sous un seul compte non privilégié (`agent`), dans un conteneur dédié, chacun
en unité systemd (exemples dans [`config/`](config)) :

- **`hermes-gateway`** : Hermes Agent, le « cerveau ». Son API HTTP n'écoute que sur la boucle
  locale ; le pont web et les initiatives sont ses seuls clients.
- **`initiatives`** : la couche proactive ([`initiatives/`](initiatives)). Chaque initiative est
  déclarée en YAML avec un déclencheur, un niveau d'autonomie et un budget ; les runs sont notés dans
  SQLite avec leur statut (`ok | refused | over_budget | error | stopped`), leurs tokens, leurs appels
  et leur durée.
- **`bras-droit-web`** : un fork allégé de l'interface web de jarvis-OS, rebranché sur la Sessions
  API de Hermes (conversation, notifications et validations Oui/Non par WebSocket, connexion par jeton
  et cookie httpOnly, limitation des tentatives). Le code est dans un **dépôt séparé, sous AGPL** :
  **[bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui)** ; `bras-droit-web` est le nom du service qui le fait tourner.

---

## Provenance : ce qui vient d'où

| Partie | Origine | Licence | Dans ce dépôt ? |
|---|---|---|---|
| Moteur de l'agent (sessions, mémoire, appels d'outils, Telegram) | [Hermes Agent](https://github.com/NousResearch/hermes-agent), Nous Research | MIT | non : installé et **configuré** (`config/hermes-gateway.service.example`, `config/SOUL.md.example`) |
| Interface web | [jarvis-OS](https://github.com/Grominet95/jarvis-OS), forké et allégé | AGPL-3.0 | non : dépôt séparé [bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui) (service `bras-droit-web`) |
| Skills `web-researcher`, `youtube-analyzer` (suspendu), `bambulab-printer`, `fusion360` | [jarvis-skills](https://github.com/Grominet95/jarvis-skills), portés au format des skills Hermes par `tools/port_skill.py` | MIT, © 2026 Barth ([`skills/LICENSE-jarvis-skills-MIT`](skills/LICENSE-jarvis-skills-MIT)) | oui, `skills/` |
| **Tout le reste** | écrit pour ce projet | **AGPL-3.0** | oui |

Écrit pour ce projet :

- `initiatives/` : planificateur, application des budgets (avant, pendant et après chaque run),
  plafond d'autonomie à 1 inscrit dans le code, journal des runs en SQLite, file de notifications et
  validations, routage Telegram/ntfy avec repli, alertes conteneur et sauvegarde, briefing du matin,
  job de la tour (`tower.py`, `tower_morning.py`), index sémantique (`embed.py`) et notation du banc
  (`bench_score.py`) ;
- les skills `maison` (Home Assistant), `homelab-inventory` (Proxmox) et `notifier` (ntfy), ces deux
  derniers suspendus tant que le terminal est coupé ;
- `tools/port_skill.py` (jarvis-skills vers Hermes), les scripts qui préparent le compte restreint de
  la tour (`tools/tour/`), le script de sauvegarde de l'hôte (`tools/host/`) ;
- les bancs de la Sessions API et des modèles locaux (`bench/`, `docs/model-compare-*.md`) ;
- les unités systemd, les règles nftables, le proxy « MCP seulement » (`config/*.example`) ;
- dans [bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui) : le client Hermes, la diffusion par WebSocket, l'authentification,
  les garde-fous, la PWA et leurs tests.

---

## Choix techniques

- **L'humain dans la boucle, par construction.** Les initiatives ne peuvent pas dépasser
  l'autonomie 1 (`initiatives/models.py`, indépendamment du YAML). Les actions sur Home Assistant
  passent par un serveur MCP distinct que Hermes traite comme non fiable : chaque appel demande un
  accord explicite.
- **Le moindre privilège.** Jeton Proxmox au rôle d'auditeur seulement ; un jeton ntfy en
  écriture seule par sujet ; le jeton Home Assistant est détenu par le proxy local, dans un fichier
  que le compte de l'agent ne peut pas lire ; la tour est jointe par un compte Windows dédié dont les
  écritures sont refusées hors d'un dossier bac à sable (vérifié dans le code *et* par les ACL de
  Windows).
- **Documents lus par l'agent : une copie expurgée.** Avant que l'agent lise un corpus de documents,
  un scan déterministe remplace toute valeur qui ressemble à un secret dans une *copie* du corpus ; le
  modèle ne lit que cette copie.
- **Garde-fou « mémorisation fantôme ».** Les modèles locaux affirment parfois « c'est noté » sans
  appeler l'outil mémoire ; le pont repère la formule et le signale dans l'interface
  (`engine/guards.py` dans [bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui)).
- **Modèle hors ligne.** Vérification de l'état du modèle avant chaque tour, réponse
  immédiate « modèle hors ligne », briefing dégradé, alertes sans modèle.
- **Réseau.** Pare-feu du conteneur en refus par défaut en entrée, interface joignable seulement par la
  passerelle HTTPS du tailnet, API de Hermes sur la boucle locale, aucun serveur SSH dans le
  conteneur de l'agent.

Les notes de conception sont dans [`docs/`](docs) : décisions en vigueur
([`docs/decisions.md`](docs/decisions.md)), mesures, comparaison des modèles, rapport de portage des skills.
Le journal de bord de septembre (plan du pont, résultats par phase) est dans [`docs/historique/`](docs/historique).

### Trouvé et corrigé : le terminal du modèle

En novembre 2026, un audit de sécurité a montré que **le terminal de Hermes pouvait joindre les
services locaux sans passer par les validations**, et lire les secrets du compte sous lequel il tourne.
Hermes, dans sa version 0.21.4, ne sait demander une validation que pour les commandes qu'il juge dangereuses,
pas pour chacune.
En attendant le noyau à modules, les outils qui le permettaient sont donc **désactivés** :

| Outils coupés | Pourquoi |
|---|---|
| terminal, exécution de code, navigateur, contrôle de l'ordinateur | contournement des validations et accès aux secrets |
| fichiers (lecture, écriture, modification, recherche) | accès aux secrets, et écriture de fichiers de configuration |
| synthèse vocale | Edge TTS, l'outil par défaut, est un service en ligne |
| analyse d'images | fournisseur non vérifié |

Restent : la conversation, la recherche et la lecture de pages web (qui refusent les adresses locales), la
mémoire, les skills, Home Assistant par MCP (actions validées sur Telegram) et toutes les initiatives. Sont suspendus les skills
`homelab-inventory`, `notifier` et `youtube-analyzer`. L'état du homelab reste dans le briefing et les
alertes, collecté en Python. Les quatre secrets écrits en clair dans l'historique d'une ancienne session ont
tous été renouvelés ou révoqués : ils ne valent plus rien.

Au début, la coupure ne valait que pour les nouvelles sessions : Hermes 0.21.4 rétablissait les outils figés d'une
session reprise. C'est corrigé ici par une remise à zéro des sessions, et dans les versions récentes de Hermes
(depuis la 0.21.6).

Actions sur Home Assistant depuis l'application web : la consigne dans le prompt ne suffisait pas, le modèle
appelait l'outil quand même (Hermes le refusait d'office) ; c'est maintenant la configuration qui l'en empêche.

<table><tr>
<td width="30%"><img src="docs/captures/validation-refusee-chat.png" alt="Avant le correctif : validation écrite refusée"></td>
<td width="70%"><img src="docs/captures/interface-apres-correctif.jpg" alt="Après le correctif : JARVIS propose Telegram"></td>
</tr><tr>
<td><em>Avant : une validation écrite dans le chat ne suffit pas, l'action reste refusée.</em></td>
<td><em>Après : depuis l'application web, JARVIS n'a plus les outils d'action et renvoie vers le bouton de Telegram.</em></td>
</tr></table>

**Étape suivante (en cours) : les modules.** Chaque capacité devient un module qui déclare dans un
manifeste ses outils, ses permissions et les secrets dont il a besoin ; un petit noyau les exécute,
les expose à l'agent comme outils MCP, et demande lui-même la confirmation humaine des actions
sensibles, hors de portée de l'agent.

---

## Matériel

| Machine | Rôle | Caractéristiques |
|---|---|---|
| Hôte Proxmox | héberge le conteneur de l'agent, Home Assistant, ntfy, la passerelle Tailscale | Dell OptiPlex 3050 Micro, Intel Core i3 de 7e génération, 16 Go de RAM, NVMe 1 To |
| Conteneur de l'agent (CT 109) | Hermes, initiatives, interface web | Debian 12 non privilégié, 2 vCPU, 3 Go de RAM |
| Tour | Ollama : modèle de conversation sur la carte graphique, embeddings sur le processeur | AMD Ryzen 5 7500F, 32 Go de DDR5-6000, AMD Radeon RX 9060 XT 16 Go, Windows ; Ollama 0.40.11 sur ROCm (bibliothèque `rocm_v7_1`, `gfx1200`) |

La répartition est volontaire : le serveur, sobre et allumé en permanence, porte tout ce qui doit
rester disponible (alertes, file de notifications, interface) ; la tour ne sert qu'au calcul du
modèle, et tout fonctionne en mode dégradé quand elle est éteinte.

### Mesures sur ce matériel

Mesuré le 26 novembre 2026, **avant la coupure des outils** (voir « Trouvé et corrigé ») : les consignes
de Hermes sont plus courtes depuis. Mesuré avec l'API d'Ollama (`prompt_eval_count`, `prompt_eval_duration`,
`eval_count`, `eval_duration`) sur `gpt-oss:20b` à chaud, contexte de 128 K. Le banc n'envoie pas les vraies consignes de Hermes mais un texte de même
taille (les skills et des notes de ce dépôt : 13 906 tokens), et rend chaque session unique pour mesurer le pire cas,
sans cache.
Détail et script : [`docs/mesures-ollama-2026-11-26.md`](docs/mesures-ollama-2026-11-26.md),
[`bench/mesure_ollama.py`](bench/mesure_ollama.py).

| Phase | Débit mesuré | Ce que ça coûte |
|---|---|---|
| Lecture du prompt (consignes et outils de Hermes au premier appel d'un vrai tour, question comprise : 13 636 tokens le 26 novembre, **9 252 depuis la coupure des outils**) | **environ 1 350 tokens/s** | **environ 10 s** quand tout est à relire ; 0,1 s quand le préfixe est en cache |
| Génération, avec 14 000 tokens de contexte | **environ 33 tokens/s** | 400 tokens en environ 12 s |
| Génération, avec un contexte court | environ 61 tokens/s | |
| Chargement du modèle (après 5 minutes sans requête, `OLLAMA_KEEP_ALIVE`) | | environ 15 s |

**Le cache survit d'une session à l'autre** tant que le modèle reste chargé : les consignes de Hermes sont les mêmes
pour toutes les sessions, et Ollama reprend le préfixe déjà calculé. Au premier appel de la question sans outil
ci-dessous, 13 144 tokens sur 13 636 venaient du cache. Les 10 s ne se paient donc qu'après un chargement du modèle,
en plus des 15 s du chargement. Or le modèle se décharge après 5 minutes sans requête, même au milieu d'une
session : au test du satellite, près de 9 minutes séparaient deux tours, et le second a relu tout son prompt.
Ces 5 minutes sont un choix : la tour sert aussi à jouer, et un modèle chargé garde 11,7 Go de VRAM.

**Depuis la coupure des outils** (mesure du 28 novembre : même question sans outil, un seul appel, session jetable,
journal du serveur Ollama), le premier appel compte **9 252 tokens**, relus en **6,5 s** juste après un chargement
du modèle, au lieu d'environ 10 s.

**Vrais tours de JARVIS**, mesurés le 2026-11-26 par la Sessions API de Hermes (sessions jetables,
scénarios en lecture seule) : horodatage de chaque événement du flux, compteurs de la session relevés
toutes les 0,5 s (script : [`bench/mesure_tour.py`](bench/mesure_tour.py)).

| Tour | Durée | Dans les outils | Dans le modèle | Appels au modèle | Tokens lus (nouveaux / en cache) | Tokens générés |
|---|---|---|---|---|---|---|
| Question sans outil | 35 s | 0 | 35 s | 1 | 492 / 13 144 | 1 122 |
| Recherche web (2 recherches) | 278 s | 2,9 s | 275 s, dont 52 s de calcul pour ce tour | 3 | 6 649 / 39 427 | 1 381 |

- **Lecture du prompt** : les consignes étaient en cache dès le premier appel, reprises de la session
  précédente ; les tokens nouveaux à lire (492 et 6 649) représentent moins de 5 s au débit mesuré.
- **Sans outil, tout est génération** : 1 122 tokens à environ 33 tokens/s font les 35 s. La réponse
  visible ne fait qu'environ 450 caractères : l'essentiel des tokens générés est la réflexion du modèle,
  qui n'est pas affichée.
- **Avec la recherche web, le tour lui-même a demandé environ 55 s** : 2,9 s d'outils et 52 s de calcul
  sur la carte pour ses 3 appels. Le journal du serveur Ollama de la tour, relu sur la période de la
  mesure, explique le reste. Pendant les 278 s, la carte a calculé sans interruption, dont **environ
  225 s pour quatre appels qui n'appartiennent pas à la session mesurée** : leurs prompts (22 000 à
  27 000 tokens) dépassent la taille de cette session, et le premier reprend la conversation de la
  session précédente, plus longue. Ce sont vraisemblablement les traitements de fond que Hermes lance
  après un tour (titre, relecture de la session). Ollama traite une requête à la fois
  (`OLLAMA_NUM_PARALLEL=1`) : les appels du tour mesuré attendaient dans la file.
- **L'hypothèse d'un rechargement du modèle par les appels annexes est fausse** : un seul chargement
  pendant toute la série de mesures, et la même taille de contexte (131 072 tokens) pour tous les
  appels. Un appel annexe court (343 tokens) a bien évincé le préfixe en cache, mais Ollama l'a restauré
  depuis un point de reprise dès l'appel suivant.

Le temps d'attente vient donc du modèle, pas des outils : de la génération, et des traitements de fond de
Hermes qui occupent la carte juste après un tour long. La question suivante attend qu'ils soient finis.
Le premier levier est donc logiciel, avant le matériel : limiter ces traitements de fond, ou les confier à
un petit modèle.

### Ce que changerait une RTX 5080 (16 Go)

La RTX 5080 a **la même quantité de VRAM** que la RX 9060 XT : l'argument n'est pas de faire tourner de plus gros
modèles. Les mêmes modèles tiendraient, de la même façon : mesuré sur la tour, un modèle qui dépasse les 16 Go
(`qwen3:32b`) tombe à 2,3 tokens/s ([`docs/mesures-ollama-2026-11-26.md`](docs/mesures-ollama-2026-11-26.md)). Les deux phases mesurées ci-dessus ne dépendent pas de la
même chose :

- **la lecture du prompt dépend de la puissance de calcul** de la carte : c'est elle qui fixe les 10 s de relecture
  complète après un chargement du modèle, et le coût de chaque nouveau document ou résultat d'outil à lire ;
- **la génération dépend de la bande passante mémoire** : chaque token demande de relire en VRAM les poids actifs du
  modèle et le contexte (d'où 33 tokens/s avec un contexte long, contre 61 avec un contexte court). La RTX 5080 offre
  environ 960 Go/s, contre environ 320 Go/s pour la RX 9060 XT.

S'y ajoute **l'écosystème CUDA**, cible principale de la plupart des outils d'inférence et des briques vocales.

Ce que ça débloquerait concrètement :

- **un pipeline vocal en temps réel** (mot de réveil, reconnaissance vocale, réponse, synthèse vocale), objectif déjà
  retenu et aujourd'hui non implémenté : la voix demande que la réponse commence vite (lecture du prompt) et s'écrive
  plus vite qu'on ne l'écoute (génération) ;
- **le raisonnement élevé dans la conversation courante**, puisque c'est surtout la génération des tokens de
  réflexion qui fait attendre : 35 s pour une simple question, mesurées ci-dessus ;
- **des initiatives plus fréquentes ou plus riches** dans les mêmes budgets de durée (le briefing a aujourd'hui 120 s,
  chargement compris) ;
- **la lecture de documents plus longs** par le job de la tour, dont chaque morceau est un nouveau prompt à lire ;
- **les bancs de modèles plus souvent** : comparer deux modèles demande aujourd'hui une matinée de la tour.

**Un test réel** ([`docs/test-code-satellite-2026-11-28.md`](docs/test-code-satellite-2026-11-28.md)) : deux essais pour
modifier la sphère de l'interface, environ 6 min chacun, sans code qui tourne. La carte raccourcirait chaque essai, sans
rendre le code meilleur. La leçon : sans exécution, l'agent ne peut pas vérifier son code. Une piste pour le noyau à
modules, pas une promesse : un bac à sable d'exécution isolé, sans secrets ni réseau.

Combien de fois plus vite, je ne l'ai pas mesuré, et je ne l'avance pas : la première chose à faire avec la carte
serait de relancer `bench/mesure_ollama.py`.

---

## Essayer rapidement

Le minimum pour converser avec JARVIS dans l'application web :

1. **Ollama** avec `gpt-oss:20b`, sur une machine dont la carte graphique a 16 Go de VRAM. Un autre modèle
   convient s'il annonce un contexte d'au moins 64 K, le minimum exigé par Hermes.
2. **Hermes Agent**, avec son serveur d'API activé sur la boucle locale et son modèle pointé vers Ollama
   (étape 2 de l'installation ci-dessous).
3. **L'interface** [bras-droit-ui](https://github.com/Yannix-techk/bras-droit-ui) : `pip install -e .`, deux
   variables obligatoires (`WEB_AUTH_TOKEN`, `API_SERVER_KEY`), voir son README.

Tout le reste est optionnel : les initiatives (alertes, briefing), Home Assistant, Proxmox, ntfy, Telegram et le job
de la tour. **Telegram n'est pas indispensable** : la conversation, les notifications et les validations des
initiatives passent aussi par l'application web. En revanche, les actions sur Home Assistant ne se valident que
depuis Telegram ; l'application web n'y a pas accès. Sans Telegram, ne branchez pas le serveur MCP des actions.

---

## Installation

**Versions testées** : Debian 12, Python 3.11, Hermes Agent 0.21.4, Ollama 0.40.11, `gpt-oss:20b`.

Prérequis : une machine ou un conteneur Debian 12 pour l'agent, Python 3.11, un serveur Ollama avec
`gpt-oss:20b` (et `qwen3-embedding:0.6b` pour l'index des documents) ; en option : un bot Telegram,
Home Assistant (avec son serveur MCP), Proxmox et ntfy.

1. **Compte.** Créer un utilisateur non privilégié `agent` ; tout ce qui suit tourne sous ce compte,
   sauf les commandes `apt` et `systemctl` et la copie des skills (étape 6), à lancer en root.
2. **Hermes Agent.** L'installer en suivant sa
   [documentation officielle](https://github.com/NousResearch/hermes-agent), pointer son modèle vers
   le serveur Ollama (`model.provider: custom`, `model.base_url: http://<ollama>:11434/v1`,
   `model.default: gpt-oss:20b`), activer son serveur d'API sur la boucle locale, et partir de
   [`config/SOUL.md.example`](config/SOUL.md.example) pour sa personnalité. **Restreindre ses outils**
   avec `agent.disabled_toolsets`, la liste utilisée sur le CT : `cronjob`, `homeassistant`,
   `terminal`, `code_execution`, `browser`, `browser-use`, `computer_use`, `file`, `tts`, `vision`
   (pourquoi : voir « Trouvé et corrigé »). Le bloc à fusionner dans `~/.hermes/config.yaml` est dans
   [`config/hermes-config.yaml.example`](config/hermes-config.yaml.example).
3. **Secrets.** Copier [`.env.example`](.env.example) en `/home/agent/.env`, `chmod 600`, et le
   remplir. Il n'est jamais versionné (`.gitignore`).
4. **Ce dépôt et ses dépendances.** L'unité `initiatives` lance le code depuis `/home/agent` : il doit
   donc être joignable en `/home/agent/initiatives`.

   ```bash
   git clone https://github.com/Yannix-techk/bras-droit.git /home/agent/bras-droit
   ```

   ```bash
   ln -s /home/agent/bras-droit/initiatives /home/agent/initiatives
   ```

   Seules dépendances externes : `apscheduler` (branche 3) et `pyyaml`. Sur Debian 12, prendre les
   paquets du système, car le Python de Debian refuse `pip install` hors d'un environnement virtuel :

   ```bash
   apt install python3-apscheduler python3-yaml
   ```

   Ailleurs : `pip install -r requirements.txt` dans un environnement virtuel.
5. **Initiatives.** `cp initiatives/config.yaml.example initiatives/config.yaml` et adapter les
   déclencheurs. Les adresses et les valeurs propres à l'installation se renseignent dans `/home/agent/.env`
   (`PROXMOX_API_URL`, `OLLAMA_URL`, `TOWER_SSH`, `WEB_UI_URL`, `TOWER_READ_DIR`, `OWNER_NAME`, avec des valeurs
   d'exemple dans `.env.example`) ; aucune n'est écrite dans le code.
6. **Skills.** Les copier en root dans `/home/agent/skills-bras-droit` (le skill `notifier` attend son
   script à cet endroit), avec `root` pour propriétaire et en lecture seule pour `agent`, comme sur le
   CT : le modèle doit pouvoir les lire, pas les modifier (son outil `skill_manage` écrit aussi dans les
   dossiers externes). Ajouter ce dossier à `skills.external_dirs` dans la configuration de Hermes (même
   fichier d'exemple qu'à l'étape 2), puis vérifier avec `hermes skills list` :

   ```bash
   mkdir -p /home/agent/skills-bras-droit && cp -r /home/agent/bras-droit/skills/* /home/agent/skills-bras-droit/
   ```

   ```bash
   chown -R root:root /home/agent/skills-bras-droit && chmod -R u=rwX,go=rX /home/agent/skills-bras-droit
   ```
7. **Services.** En root, copier `config/hermes-gateway.service.example` et
   `config/initiatives.service.example` dans `/etc/systemd/system/`, sans le `.example`, adapter les
   chemins si besoin, puis `systemctl daemon-reload` et `systemctl enable --now hermes-gateway initiatives`. En option : les règles nftables
   et le proxy « MCP seulement » pour Home Assistant, aussi dans `config/`.

Toutes les adresses, tous les noms et chemins de ce dépôt sont des **exemples**
(`192.168.50.0/24`, `passerelle.exemple.ts.net`, utilisateur `Sam`) : à remplacer par les vôtres.

---

## Tests

Les tests n'utilisent que la bibliothèque standard de Python (3.11 ou plus). Depuis la racine du
clone, sous Linux, sans rien installer :

```bash
python3 -m initiatives.tests.run_all
```

Sous Windows, Python n'a pas de base de fuseaux horaires : le paquet `tzdata` la fournit
(`requirements.txt` ne l'installe que sous Windows). Dans PowerShell :

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m initiatives.tests.run_all
```

Les tests des initiatives sont des scripts qui affichent une ligne par contrôle et finissent par
`VERDICT : PASS`, `FAIL` ou `SKIP` ; `run_all` les lance tous et résume. Ils utilisent une base
temporaire (`initiatives/tests/_isolate.py`) et simulent Proxmox, Telegram, ntfy, Hermes, Ollama, la
tour et l'horloge. Sur un clone du dépôt, sans rien configurer : **5 réussis, 2 ignorés, 0 en
échec**.

| Test | Couvre |
|---|---|
| `test_notify` (8 contrôles) | file de notifications, copie sur Telegram (gardée en file même si Telegram échoue), validations et leur expiration, purge |
| `test_ntfy` (8 contrôles) | format des messages (sans Markdown, jeton en Bearer), routage par initiative (sujet ntfy ou Telegram), repli sur Telegram quand ntfy est en panne |
| `test_ct_alert_simulated` (4 étapes) | arrêt détecté, pas d'alerte en double, le retour à la normale clôt l'incident, rien à faire ensuite |
| `test_backup_freshness` (7 contrôles) | sauvegarde trop ancienne ou absente, pas de doublon, retour à la normale, alerte après trois historiques illisibles |
| `test_tower_morning` (24 contrôles) | tout le job de la tour : secrets masqués dans la copie, fichiers jamais lus ou exclus, rien écrit hors du bac à sable, banc caché pendant le passage puis remis, scores, nouveaux essais tant que la tour est éteinte puis abandon, arrêt propre quand Ollama tombe, changement de mémoire détecté, heure limite, rapport lisible sur Telegram |

**Tests d'intégration.** Deux tests demandent le **vrai** homelab. Sans leurs variables (dans
l'environnement ou dans `/home/agent/.env`), ils sont ignorés automatiquement :

| Test | Demande | Vérifie |
|---|---|---|
| `test_morning_brief_ollama_down` | `PROXMOX_TOKEN_ID`, `PROXMOX_TOKEN_SECRET` (et `TELEGRAM_BOT_TOKEN` sans `--no-send`) | modèle simulé hors ligne : le briefing de secours part avec l'état réel des conteneurs |
| `test_morning_brief_over_budget` | `API_SERVER_KEY` et Hermes en marche | un tour qui dépasse son budget d'appels est arrêté |

Pour les lancer sur la machine de l'agent, sous le compte `agent` :

```bash
python3 -m initiatives.tests.test_morning_brief_ollama_down --no-send
```

```bash
python3 -m initiatives.tests.test_morning_brief_over_budget --no-send
```

`--no-send` affiche les messages au lieu de les envoyer sur Telegram.

Non couverts par des tests automatiques : les skills (vérifiés à la main, à travers Hermes), les unités
systemd et le pare-feu (vérifiés sur la machine).

---

## Suite du projet

Ce qui reste à faire, sans date promise :

- **Noyau à modules** : chaque capacité déclare ses outils, ses permissions et ses secrets ; le noyau demande lui-même
  les confirmations, en affichant l'appareil visé et la valeur.
- **Validations dans l'application web** : faire passer les tours par l'API des runs de Hermes (`/v1/runs`) pour
  afficher la demande dans le même widget Oui/Non que les initiatives.
- **Relecture de l'état après une action** : vérifier l'appareil quelques secondes après, avant d'annoncer le résultat.
- **Piste, pas une promesse** : un bac à sable d'exécution isolé (sans secrets ni réseau), pour que l'agent puisse
  vérifier son code.
- **Synthèse vocale locale.**
- **Stores Delta Dore via l'intégration Tydom** : rétablir la transmission des commandes.
- **Mettre à jour Hermes Agent** (0.21.4 → version actuelle), qui corrige le gel des outils.

---

## Limites connues

- **Terminal et exécution de code désactivés** en attendant le noyau à modules (voir « Trouvé et
  corrigé ») : les skills `homelab-inventory`, `notifier` et `youtube-analyzer` sont suspendus. Les
  trois services partagent encore un même fichier de secrets sous un même compte ; les séparer est
  l'un des buts du noyau.
- Le trafic sortant du conteneur de l'agent n'est pas filtré.
- **Raisonnement parfois affiché** : rarement (3 réponses connues), `gpt-oss` écrit sa réflexion, en anglais, dans
  le texte de la réponse au lieu du champ prévu ; Ollama la renvoie alors comme réponse, et elle s'affiche telle quelle.
- **Depuis l'application web, JARVIS n'a pas accès aux actions sur Home Assistant** (retirées par configuration) ;
  il les propose sur Telegram, seul endroit où elles se valident. La maison se lit depuis l'application web.
- **La demande de validation nomme l'outil, pas ses arguments** : on valide sans voir l'appareil visé ni la valeur.
  Le noyau à modules devra afficher la cible et la valeur dans la confirmation.
- **Sur Telegram, Hermes propose aussi « Session » et « Always »**, et aucun réglage ne les masque. Pour ces actions,
  la version 0.21.4 ne semble pas les retenir, d'après son code, mais il ne faut jamais les utiliser : seul « Allow
  Once » ou « Deny ».
- **JARVIS annonce le résultat renvoyé par Home Assistant, sans vérifier ensuite l'état réel de l'appareil** :
  le 28/11, il a répondu « J'ai fermé le volet » alors que le store n'avait pas bougé. Le noyau à modules devra
  relire l'état quelques secondes après une action.

  <img src="docs/captures/annonce-sans-verification-telegram.png" alt="Action annoncée sans vérification" width="420">

  *L'action a été validée, Home Assistant a répondu « succès », JARVIS l'a annoncé, mais le store n'a pas bougé.*

- **Les stores Delta Dore, via l'intégration Tydom, ne réagissent plus aux commandes de Home Assistant**, alors que
  leurs boutons muraux fonctionnent : à reprendre après le concours.
- **Le modèle peut toujours créer ou modifier ses propres skills et sa mémoire** : c'est voulu, pour
  l'auto-amélioration. Une consigne malveillante lue sur le web pourrait donc y persister. Ces
  changements sont versionnés chaque jour (dépôt git local de `~/.hermes`, voir
  [`config/hermes-git/`](config/hermes-git/)), et une alerte sur leurs modifications est prévue.
- **Résultat affirmé sans outil.** Comme pour la mémorisation fantôme, un modèle local peut affirmer un
  résultat sans avoir appelé d'outil : à « lance `echo test` », il a répondu `test` alors que le terminal
  était coupé. Une consigne de `SOUL.md` lui demande de dire ce qu'il ne peut pas faire ; elle a corrigé
  ce cas, sans garantie, et aucun garde-fou ne le repère encore.
- La tour doit être allumée pour tout ce qui demande le modèle.
- `fusion360` et `bambulab-printer` sont portés mais pas encore utilisables (Hermes n'a pas d'outil
  d'exécution à distance pour eux, voir
  [`docs/skills-porting-report.md`](docs/skills-porting-report.md)).
- La voix n'est pas encore là (la cible est une synthèse vocale locale).

---

## Développé avec Claude Code

Ce projet a été développé avec l'aide de [Claude Code](https://claude.com/claude-code), l'assistant de
programmation d'Anthropic : conception, code, tests et documentation ont été écrits avec lui, sous ma direction et
avec ma relecture. Les commits concernés portent la mention `Co-Authored-By: Claude`.

---

## Licence

Copyright (C) 2026 Yannix-techk.

Ce projet est sous **GNU Affero General Public License v3.0** ([`LICENSE`](LICENSE)). Les skills
portés de jarvis-skills gardent leur licence MIT et leur mention de droits d'auteur
([`skills/LICENSE-jarvis-skills-MIT`](skills/LICENSE-jarvis-skills-MIT)). Hermes Agent (MIT) est une
dépendance et n'est pas redistribué ici.
