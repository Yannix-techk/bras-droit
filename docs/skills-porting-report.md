# Rapport de portage jarvis-skills -> Hermes

| Skill | Statut | Raison / remarque |
|---|---|---|
| `bambulab-printer` | ⚠️ à revoir | aucun outil d'exécution dans Hermes (status/print/cancel/slice) et PRINTER_IP / PRINTER_SERIAL / PRINTER_ACCESS_CODE non configurés (valeurs d'exemple dans l'ancien CT 108) ; outil Jarvis `printer_3d` (bambulabs_api/MQTT + OrcaSlicer CLI) : aucun équivalent Hermes |
| `fusion360` | ⚠️ à revoir | outil d'exécution absent (aucun outil distant) ; dépend d'un add-in FusionMCP (port 27182) sur la tour, qui passera sous Linux Mint où Fusion 360 ne sera peut-être plus disponible ; outil Jarvis `fusion_360` (client MCP vers le port 27182 d'un Fusion 360 ouvert) : aucun équivalent Hermes ; application tierce requise sur un poste : Autodesk Fusion 360, Add-in FusionMCP |
| `mode-nuit` | ⛔ non portable (listé) | type `preset` : exécute des actions sur le poste local (outils Jarvis requis : spotify_control, execute_cli ; plateformes : mac, windows) |
| `mode-streameur` | ⛔ non portable (listé) | type `preset` : exécute des actions sur le poste local (outils Jarvis requis : execute_cli ; plateformes : mac, windows) |
| `mode-travail` | ⛔ non portable (listé) | type `preset` : exécute des actions sur le poste local (outils Jarvis requis : spotify_control, execute_cli, notion_tasks ; plateformes : mac, windows) |
| `web-researcher` | ✅ porté | — |
| `youtube-analyzer` | ✅ porté | clé API à fournir (YOUTUBE_API_KEY, YOUTUBE_CHANNEL_ID absents) ; texte personnel de l'auteur d'origine (sa chaîne) retiré | contenu personnel de l'auteur d'origine retiré : Barth est créateur YouTube sur la chaîne BarthH95 (~3000 abonnés),… |
