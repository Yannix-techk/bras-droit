#!/usr/bin/env python3
"""port_skill.py — porte les skills Jarvis (skill.yaml + SYSTEM_PROMPT de skill.py) au format Hermes (SKILL.md).

Lecture SANS exécution : skill.py est analysé avec `ast`, jamais importé.
Statuts : ported | to-review | non-portable.
  - non-portable : skills de type `preset` (actions sur le poste local : apps, Spotify, CLI...), listés sans conversion.
  - to-review    : outil Jarvis sans équivalent Hermes (et non adapté via override), ou app tierce requise.
  - ported       : tous les outils référencés ont un équivalent ou une adaptation déclarée.
Le contenu personnel de l'auteur d'origine (paragraphes citant PERSONAL_MARKERS) est retiré et signalé.

Usage : port_skill.py --src <jarvis-skills/skills> --out <dossier> --overrides <dir> --report <REPORT.md> [--only nom ...]
"""
import argparse
import ast
import re
import sys
import textwrap
from pathlib import Path

import yaml

PERSONAL_MARKERS = ("Barth",)

# Outils Jarvis référencés dans les SYSTEM_PROMPT -> (statut, note).
# "mapped" = équivalent Hermes ; "missing" = aucun équivalent.
TOOL_MAP = {
    "browser": ("mapped", "web_search / web_extract (toolset `web`) ; browser_* seulement pour les pages JavaScript"),
    "printer_3d": ("missing", "outil Jarvis `printer_3d` (bambulabs_api/MQTT + OrcaSlicer CLI) : aucun équivalent Hermes"),
    "fusion_360": ("missing", "outil Jarvis `fusion_360` (client MCP vers le port 27182 d'un Fusion 360 ouvert) : aucun équivalent Hermes"),
    "analytics": ("missing", "outil Jarvis `analytics` (widgets YouTube) : aucun équivalent Hermes"),
}
TEXT_REWRITES = [
    (r"via l'outil browser", "avec l'outil `web_search` (puis `web_extract` pour lire une page)"),
    (r"l'outil analytics si disponible", "l'API YouTube Data v3 (voir « Environnement Hermes »)"),
    (r"Quand il demande", "Quand l'utilisateur demande"),
    (r"tendances maker/électronique", "tendances de la thématique de la chaîne"),
]
PLATFORM_MAP = {"mac": "macos", "windows": "windows", "linux": "linux"}
STOPWORDS = {"si", "de", "du", "via", "que", "qui", "dans", "et", "ou", "disponible", "ci"}


def extract_prompt(py_path: Path):
    """Retourne le SYSTEM_PROMPT (constante de classe) sans exécuter le module."""
    tree = ast.parse(py_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for st in node.body:
                if isinstance(st, ast.Assign) and any(getattr(t, "id", "") == "SYSTEM_PROMPT" for t in st.targets):
                    if isinstance(st.value, ast.Constant) and isinstance(st.value.value, str):
                        return textwrap.dedent(st.value.value).strip("\n")
    return None


def referenced_tools(prompt: str):
    names = set(re.findall(r"outil\s+`([a-z0-9_]+)`", prompt)) | set(re.findall(r"outil\s+([a-z0-9_]+)\b", prompt))
    return sorted(n for n in names - STOPWORDS if n in TOOL_MAP or "_" in n)


def drop_personal(prompt: str):
    kept, removed = [], []
    for para in re.split(r"\n\s*\n", prompt):
        (removed if any(m in para for m in PERSONAL_MARKERS) else kept).append(para)
    return "\n\n".join(kept), removed


def env_entries(manifest):
    out = []
    for e in manifest.get("requires_env") or []:
        if isinstance(e, str):
            out.append({"name": e, "prompt": e, "required_for": "full functionality"})
        else:
            d = {"name": e["name"], "prompt": e.get("description", e["name"]), "required_for": "full functionality"}
            if e.get("example"):
                d["help"] = f"Exemple : {e['example']}" + (" (secret : .env uniquement, jamais en mémoire)" if e.get("sensitive") else "")
            out.append(d)
    return out


def port_one(skill_dir: Path, out_dir: Path, ov_dir: Path):
    manifest = yaml.safe_load((skill_dir / "skill.yaml").read_text(encoding="utf-8"))
    name = manifest["name"]
    rec = {"name": name, "type": manifest.get("type"), "version": str(manifest.get("version")),
           "reasons": [], "removed_personal": [], "tools": {}}

    if manifest.get("type") != "conversational":
        rec["status"] = "non-portable"
        rec["reasons"] = [
            f"type `{manifest.get('type')}` : exécute des actions sur le poste local "
            f"(outils Jarvis requis : {', '.join(manifest.get('requires_tools') or [])} ; "
            f"plateformes : {', '.join(manifest.get('platforms') or [])})"]
        return rec

    ov_path = ov_dir / f"{name}.yaml"
    ov = yaml.safe_load(ov_path.read_text(encoding="utf-8")) if ov_path.exists() else {}
    prompt = extract_prompt(skill_dir / "skill.py")
    if not prompt:
        rec["status"], rec["reasons"] = "to-review", ["SYSTEM_PROMPT introuvable (constante de classe)"]
        return rec

    prompt, removed = drop_personal(prompt)
    jarvis_tools = referenced_tools(prompt)  # outils Jarvis cités, relevés AVANT les réécritures vers les outils Hermes
    rec["removed_personal"] = [p.strip().splitlines()[0][:90] + "…" for p in removed]
    for pat, rep in TEXT_REWRITES:
        prompt = re.sub(pat, rep, prompt)
    prompt = re.sub(r"\A\s*##\s+[^\n]*\n", "", prompt).strip()  # le titre Jarvis devient le titre du SKILL.md

    adapted = set(ov.get("adapted") or [])
    for t in jarvis_tools + sorted(adapted):
        if t in rec["tools"]:
            continue
        st, note = TOOL_MAP.get(t, ("missing", f"outil `{t}` inconnu de la table de correspondance"))
        rec["tools"][t] = "adapté (override)" if t in adapted else st
        if t not in adapted and st == "missing":
            rec["reasons"].append(note)
    apps = [a["name"] for a in (manifest.get("requires_apps") or []) if isinstance(a, dict) and a.get("required")]
    if apps:
        rec["reasons"].append("application tierce requise sur un poste : " + ", ".join(apps))
    if ov.get("status") == "to-review":
        rec["reasons"] = [ov.get("review_reason", "marqué à revoir")] + rec["reasons"]
    rec["status"] = "to-review" if rec["reasons"] else "ported"
    if rec["status"] == "ported" and ov.get("caveat"):
        rec["caveat"] = ov["caveat"]

    plats = [PLATFORM_MAP[p] for p in manifest.get("platforms") or [] if p in PLATFORM_MAP]
    desc = manifest["description"].strip()
    if rec["status"] == "to-review":
        desc = "[À REVOIR] " + desc
    fm = {"name": name, "description": desc, "version": str(manifest["version"]),
          "author": f"{manifest.get('author', 'inconnu')} (jarvis-skills), porté par bras-droit", "license": "MIT"}
    if plats:
        fm["platforms"] = plats
    hermes = {"tags": manifest.get("tags") or [], "category": ov.get("category", "general"),
              "origin": {"source": "jarvis-skills", "version": str(manifest["version"]), "status": rec["status"]}}
    if ov.get("requires_toolsets"):
        hermes["requires_toolsets"] = ov["requires_toolsets"]
    fm["metadata"] = {"hermes": hermes}
    env = env_entries(manifest)
    if env:
        fm["required_environment_variables"] = env

    body = [f"# {name.replace('-', ' ').title()}", ""]
    if rec["status"] == "to-review":
        body += ["> ⚠️ **À REVOIR** — " + " ; ".join(rec["reasons"]),
                 "> Ne prétends jamais avoir exécuté une action que tu ne peux pas exécuter avec les outils réellement disponibles ; dis ce qui manque.", ""]
    body += [f"_Porté depuis jarvis-skills (MIT, © 2026 Barth), v{manifest['version']}. Adapté à Hermes par bras-droit._", ""]
    when = ov.get("when_to_use") or manifest.get("capabilities") or []
    body += ["## When to Use", *[f"- {w}" for w in when], ""]
    if ov.get("when_not_to_use"):
        body += ["## When NOT to Use", *[f"- {w}" for w in ov["when_not_to_use"]], ""]
    body += ["## Procedure", "", prompt, ""]
    if ov.get("hermes_notes"):
        body += ["## Environnement Hermes", "", ov["hermes_notes"].strip(), ""]
    if ov.get("pitfalls"):
        body += ["## Pitfalls", *[f"- {p}" for p in ov["pitfalls"]], ""]
    if ov.get("verification"):
        body += ["## Verification", ov["verification"].strip(), ""]

    target = out_dir / name
    target.mkdir(parents=True, exist_ok=True)
    text = "---\n" + yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=1000) + "---\n\n" + "\n".join(body)
    (target / "SKILL.md").write_text(text, encoding="utf-8", newline="\n")
    rec["path"] = str(target / "SKILL.md")
    return rec


def write_report(recs, path: Path):
    icon = {"ported": "✅ porté", "to-review": "⚠️ à revoir", "non-portable": "⛔ non portable (listé)"}
    lines = ["# Rapport de portage jarvis-skills -> Hermes", "",
             "| Skill | Statut | Raison / remarque |", "|---|---|---|"]
    for r in recs:
        why = " ; ".join(r["reasons"]) or r.get("caveat", "—")
        if r["removed_personal"]:
            why += " | contenu personnel de l'auteur d'origine retiré : " + "; ".join(r["removed_personal"])
        lines.append(f"| `{r['name']}` | {icon[r['status']]} | {why} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--overrides", required=True)
    ap.add_argument("--report")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    recs = []
    for d in sorted(Path(a.src).iterdir()):
        if (d / "skill.yaml").exists() and (not a.only or d.name in a.only):
            recs.append(port_one(d, Path(a.out), Path(a.overrides)))
            print(f"{recs[-1]['status']:13} {d.name}")
    if a.report:
        write_report(recs, Path(a.report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
