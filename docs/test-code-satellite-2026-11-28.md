# Test réel : JARVIS modifie le code de sa propre interface (2026-11-28)

## La tâche

Ajouter à la sphère de particules de l'interface web (Three.js) un « satellite » doré, en orbite inclinée autour
d'elle, avec une courte traînée et un fondu, visible quand un outil est en cours (message WebSocket `status`
« Outil en cours : … ») et qui disparaît au retour à l'état de repos ; sans mouvement si le navigateur demande un
mouvement réduit (`prefers-reduced-motion`).

JARVIS recevait un extrait de `index.html` et de `gateway.py` avec les numéros de ligne (dessin de la sphère, envoi
du statut d'outil par le serveur, réception et affichage dans le navigateur, changements d'état de la sphère), et
devait répondre par un plan court et le code à insérer, avec les endroits d'insertion. Deux essais, dans la même
session web, sans outil : le second après un retour sur le premier.

## Taille de l'entrée

- **Essai 1** : message de 24 614 caractères (consigne et extrait de code) ; **17 425 tokens** lus en tout, consignes
  et outils de Hermes compris.
- **Essai 2** : message de 1 523 caractères ; **18 884 tokens** lus, l'historique de la session compris (premier
  message et première réponse).

Aucun des deux appels n'a profité du cache : le prompt a été relu en entier à chaque fois.

## Mesures

D'après les compteurs de la session dans Hermes et son journal (`agent.log`) :

| | Essai 1 | Essai 2 |
|---|---|---|
| Tour | 15:41:16 → 15:48:02, **6 min 46 s** | 15:56:53 → 16:03:02, **6 min 09 s** |
| Appel au modèle | 1, **405,6 s** | 1, **369,1 s** |
| Outils appelés | aucun | aucun |
| Tokens lus | **17 425** | **18 884** |
| Tokens générés | **9 540** | **8 416** |
| Réponse visible | 3 635 caractères | 4 323 caractères |
| Débit moyen | **environ 23,5 tokens/s** | **environ 22,8 tokens/s** |

Débit moyen sur l'appel, lecture du prompt comprise. La réponse visible ne fait qu'une petite partie des tokens
générés : l'essentiel est le raisonnement du modèle, que Hermes ne compte pas à part. Le débit est plus bas que les
33 tokens/s mesurés avec 14 000 tokens de contexte ([`mesures-ollama-2026-11-26.md`](mesures-ollama-2026-11-26.md)),
ce qui est cohérent avec un contexte de 17 000 à 27 000 tokens. Modèle `gpt-oss:20b` sur la tour (RX 9060 XT 16 Go).

## Comment le code a été vérifié

Chaque réponse a été appliquée **telle quelle** sur une branche de test locale de l'interface, jamais déployée, puis
la page a été servie par un serveur de fichiers statiques et ouverte dans un navigateur, console comprise. Le code n'a
pas été corrigé : le but était de savoir ce que le modèle réussit seul. Pour l'essai 2, quelques essais ont été faits
**dans la console seulement** (appeler la fonction de création oubliée, forcer le réglage de mouvement réduit), pour
voir si le reste de la logique tenait. Seul `index.html` change ; aucun test Python ne charge son JavaScript, la
vérification se fait donc dans le navigateur.

## Essai 1

**Juste**
- Les six endroits d'insertion existent et sont les bons (déclaration de `sphereState`, boucle `animateSphere` avant
  le rendu, bloc `status`, blocs `done` et `error`), comme les noms de fonctions et de variables.
- Le déclenchement : deux lignes ajoutées au bon endroit, sur le préfixe « Outil en cours » du message `status`, qui
  laisse de côté « Réflexion… » et « Chargement du modèle… ».
- L'orbite de rayon 200, hors de la sphère (rayon 150).

**Faux**
- **Bloquant** : la variable du groupe du satellite n'est jamais déclarée. Le script de la page est en mode strict :
  `ReferenceError` au chargement, et tout le script s'arrête (plus de sphère, horloge figée, plus de WebSocket, chat
  inutilisable). Constaté dans le navigateur.
- Un matériau qui dépend de la lumière dans une scène qui n'en a pas : le satellite serait orange sombre, pas doré.
- La traînée écrite en coordonnées du monde dans un groupe lui-même déplacé et tourné : elle serait dessinée à environ
  deux fois la distance, au lieu de suivre le satellite.
- En mouvement réduit, la position n'est jamais fixée : le satellite resterait au centre, caché dans la sphère.

## Essai 2

**Juste (corrigé par rapport à l'essai 1)**
- Les variables du satellite sont déclarées : plus de `ReferenceError`.
- Un matériau qui ne dépend pas de la lumière : le satellite est bien doré (vu dans le navigateur).
- La traînée est ajoutée à la scène elle-même : plus de décalage.
- Orbite à 200 du centre, inclinée de 30°, fondu d'apparition : vu dans le navigateur, une fois le satellite créé à la
  main dans la console.

**Faux**
- **Bloquant** : la fonction qui crée le satellite n'est jamais appelée. La boucle d'animation lit une propriété d'un
  objet qui n'existe pas et plante à chaque image ; le premier appel ayant lieu au chargement, tout le script s'arrête,
  avec les mêmes effets que pour l'essai 1. Constaté dans le navigateur.
- La partie « réception du message » n'est pas du code utilisable : elle remplace tout le gestionnaire de messages, avec
  des commentaires à la place du code existant (« existing status handling … »).
- En mouvement réduit, le satellite reste toujours au centre, caché dans la sphère (constaté : le navigateur de test
  avait ce réglage actif).
- Au démarrage, la traînée part du centre de la sphère (29 points sur 32 y sont encore) : un trait du centre au
  satellite pendant les premières images ; elle n'est pas remise à zéro quand le satellite réapparaît.

**Régressé par rapport à l'essai 1**
- Plus d'endroits d'insertion ni de numéros de ligne : la réponse ne s'applique plus sans interprétation.
- Le déclenchement, juste à l'essai 1 (deux lignes au bon endroit), devient un gestionnaire de remplacement
  incomplet ; placé tel quel hors de la fonction de connexion, il échouerait (le WebSocket n'existe pas encore), et la
  connexion suivante réinstallerait de toute façon l'ancien gestionnaire.
- La boucle d'animation réécrite passe la position de la souris sans annuler la rotation de la sphère, comme le
  faisait l'original : la poussée des particules tomberait au mauvais endroit (lu dans le code).

## Ce qu'on en retient

Le modèle lit bien un extrait de code et sait où intervenir ; un retour précis lui fait corriger ce qu'on lui signale,
mais il en casse d'autres, et aucun des deux essais ne tourne sans relecture. Sans pouvoir exécuter son code, il ne
peut pas voir l'erreur qui arrête la page dès le chargement. Le temps d'attente dépend de la carte ; la qualité du code
dépend du modèle.
