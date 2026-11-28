"""Répartition de la latence d'un modèle servi par Ollama : lecture du prompt et génération, en tokens/s.

    OLLAMA_URL=http://<tour>:11434 python3 bench/mesure_ollama.py

Mesures représentatives de JARVIS : chaque appel de Hermes transporte environ 13 600 tokens de consignes et de
descriptions d'outils. Le corpus est fait des skills et des notes de ce dépôt (environ 13 900 tokens). Pour chaque
session : un premier appel (consignes lues en entier), puis un deuxième qui reprend la même conversation (préfixe
en cache, comme le deuxième appel d'un tour avec outils). Enfin une génération longue sur un prompt court.

Contexte de 131 072 tokens, celui qu'utilise Hermes : le modèle n'est pas rechargé entre les appels.
Ollama compte dans `prompt_eval_count` les tokens repris du cache : seule la durée montre ce qui a été relu.
Résultats du 2026-11-26 : docs/mesures-ollama-2026-11-26.md."""
import json
import os
import time
import urllib.request
from pathlib import Path

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
MODELE = os.environ.get("MODELE", "gpt-oss:20b")
NUM_CTX = 131072
RACINE = Path(__file__).resolve().parent.parent
FICHIERS = sorted(RACINE.glob("skills/*/SKILL.md")) + [RACINE / p for p in (
    "config/SOUL.md.example", "docs/historique/phase5-plan.md", "initiatives/README.md", "docs/model-compare-2026-09-22.md")]
CORPUS = "\n\n".join(f"## {p.relative_to(RACINE).as_posix()}\n\n" + p.read_text(encoding="utf-8") for p in FICHIERS)
SYS = "Tu es JARVIS, assistant personnel. Voici tes consignes et la description de tes outils.\n\n"


def appel(nom: str, messages: list, num_predict: int) -> None:
    corps = {"model": MODELE, "messages": messages, "stream": False,
             "options": {"num_ctx": NUM_CTX, "num_predict": num_predict, "temperature": 0}}
    req = urllib.request.Request(OLLAMA + "/api/chat", data=json.dumps(corps).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.load(r)
    pc, pd = d.get("prompt_eval_count", 0), d.get("prompt_eval_duration", 0) / 1e9
    ec, ed = d.get("eval_count", 0), d.get("eval_duration", 0) / 1e9
    print(json.dumps({"appel": nom, "mur_s": round(time.time() - t0, 2),
                      "chargement_s": round(d.get("load_duration", 0) / 1e9, 2),
                      "prompt_tokens": pc, "prompt_s": round(pd, 2), "prompt_tok_s": round(pc / pd, 1) if pd else None,
                      "gen_tokens": ec, "gen_s": round(ed, 2), "gen_tok_s": round(ec / ed, 1) if ed else None},
                     ensure_ascii=False), flush=True)


def main() -> None:
    appel("chauffe", [{"role": "user", "content": "Réponds juste : prêt."}], 16)
    for i, q in enumerate(["Quels sont les skills disponibles ? Liste-les en une ligne chacun.",
                           "Résume en dix lignes comment une initiative est limitée en coût.",
                           "Explique en dix lignes le rôle du pont entre l'interface et Hermes."], 1):
        systeme = f"[session {i} {time.time()}] " + SYS + CORPUS          # préfixe unique : pas de cache entre sessions
        msgs = [{"role": "system", "content": systeme}, {"role": "user", "content": q}]
        appel(f"long_{i}_consignes_lues", msgs, 400)
        msgs2 = msgs + [{"role": "assistant", "content": "D'accord."}, {"role": "user", "content": "Et en une phrase ?"}]
        appel(f"long_{i}_prefixe_en_cache", msgs2, 400)
    appel("court_generation", [{"role": "user", "content": "Écris un texte d'environ 400 mots sur l'histoire de la domotique."}], 600)


if __name__ == "__main__":
    main()
