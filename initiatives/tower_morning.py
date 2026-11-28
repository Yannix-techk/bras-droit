"""Job unique « matinée tour » (24/09/2026, tour dédiée à JARVIS de 8 h à 12 h), autonomie 1.

run() à 08:05, report() à 12:00 (séparé : le rapport part même si run() a planté).

Démarrage : si Ollama ou la tour ne répondent pas, nouvel essai toutes les 5 min jusqu'à 09:00.
Étapes (numérotation de la demande) :
  0. préparation, sans LLM : inventaire de « A lire » (exclusions), scan de secrets (rapport sans
     valeurs), copie EXPURGÉE des fichiers texte dans C:\\jarvis-sandbox\\corpus : le modèle ne lit
     que cette copie, aucun secret n'entre donc dans son contexte ni dans le state.db de Hermes ;
  2. index sémantique des docs HAXOME (sans LLM, qwen3-embedding:0.6b sur le CPU de la tour) ;
  1. docs HAXOME : faits + index extraits par JARVIS fichier par fichier, fiche ≤ 40 lignes
     sourcée, skill haxome-docs (brouillon) ;
  3. brouillon de profil depuis « A lire », une source par ligne ;
  4. passage du banc haxome-bench-v1 (rédigé hors JARVIS), avec et sans recherche sémantique,
     score déterministe.
Garde-fous : budget (tokens, durée) par tâche et par tour, heure limite 11:50, arrêt propre si
Ollama ne répond plus (3 contrôles à 30 s d'écart), empreinte de ~/.hermes/memories avant et
après chaque tour (changement => arrêt, alerte, diff conservé), écritures uniquement sous
C:\\jarvis-sandbox (tower.py refuse le reste ; ACL Windows en plus)."""
import base64
import difflib
import hashlib
import json
import logging
import re
import time
import zlib
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import bench_score, embed, hermes_client, models, notify, secret_scan, settings, tower
from .models import RunResult

JOB = "tower_morning"
SOURCE = JOB
TZ = ZoneInfo("Europe/Paris")
log = logging.getLogger("initiatives.tower_morning")

HAXOME = "HAXOME-docs"
SB = tower.SANDBOX
CORPUS = SB + "\\corpus"
OUT = SB + "\\haxome"
BENCH_PATH = SB + "\\bench\\haxome-bench-v1.json"
BENCH_HIDDEN = SB + "\\bench\\.haxome-bench-v1.json.z"  # masqué (compressé) pendant le passage
FICHE = SB + "\\fiche-haxome.md"
PROFIL = SB + "\\profil-brouillon.md"
SKILL = SB + "\\skills\\haxome-docs\\SKILL.md"
MEMORIES = Path("/home/agent/.hermes/memories")

EXCLUDED_DIRS = ["node_modules", ".next", ".git", ".claude", ".vscode", ".idea", "dist", "build",
                 "out", "coverage", "__pycache__", ".cache", ".turbo"]
TEXT_EXT = {".md", ".txt", ".yaml", ".yml", ".json", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".css",
            ".html", ".csv", ".toml", ".ini", ".cfg", ".conf", ".sh", ".ps1", ".py"}
DOC_EXT = {".md", ".txt", ".yaml", ".yml"}      # lus par le modèle pour le profil
SKIP_NAMES = {"package-lock.json", "tsconfig.tsbuildinfo", "next-env.d.ts"}
MAX_FILE = 300_000

RETRY_UNTIL = (9, 0)
RETRY_EVERY_S = 300
DEADLINE = (11, 50)
OLLAMA_CHECK_S = 30
OLLAMA_MAX_FAIL = 3

# Budgets par tâche : (tokens, minutes). Tokens = entrée + cache + sortie + raisonnement, comme
# le compte Hermes (un tour avec outils en consomme 50 à 100 K, surtout du cache).
BUDGETS = {"t1": (600_000, 60), "t2": (0, 15), "t3": (400_000, 35), "t4": (8_000_000, None)}
MAP_TURN = {"max_tokens": 60_000, "max_duration_s": 360, "max_api_calls": 3}
BENCH_TURN = {"max_tokens": 120_000, "max_duration_s": 300, "max_api_calls": 10}
MAP_CHARS = 24_000
REDUCE_RESERVE_S = 600

OBJECTIVE = ("Job « matinée tour » (initiatives, autonomie 1) : lire des documents et répondre. "
             "Aucune écriture, aucune mémoire.")
PRE = ("Tâche automatique du job « matinée tour » (autonomie 1). Règles : n'utilise AUCUN outil "
       "(tout le texte utile est ci-dessous), n'écris rien, n'enregistre rien en mémoire, ne recopie "
       "jamais un secret (les valeurs sensibles sont déjà remplacées par « [SECRET MASQUÉ … ] »). "
       "Réponds en français.\n\n")

NOW = lambda: datetime.now(TZ)  # noqa: E731  (injectable pour les tests)
SLEEP = time.sleep


class Abort(Exception):
    """Arrêt de tout le job (Ollama, mémoire, heure limite)."""


class StepOver(Exception):
    """Budget de la tâche épuisé : on passe à la suivante."""


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()


def _mem_snapshot() -> dict[str, str]:
    if not MEMORIES.is_dir():
        return {}
    return {p.name: p.read_text(encoding="utf-8", errors="replace")
            for p in sorted(MEMORIES.iterdir()) if p.is_file()}


def _progress(step: str, status: str, detail: dict | None = None) -> None:
    models.set_progress(JOB, step, status, detail)


class Guard:
    def __init__(self, deadline: datetime):
        self.deadline = deadline
        self.reason: str | None = None
        self._fails = 0
        self._last = 0.0
        self.mem = _mem_snapshot()
        self.notified = False

    def _ollama(self) -> None:
        if time.time() - self._last < OLLAMA_CHECK_S:
            return
        self._last = time.time()
        if hermes_client.ollama_up():
            self._fails = 0
            return
        self._fails += 1
        log.warning("Ollama ne répond pas (%d/%d)", self._fails, OLLAMA_MAX_FAIL)
        if self._fails >= OLLAMA_MAX_FAIL and not self.reason:
            self.reason = "ollama_hors_ligne"

    def abort(self) -> str | None:
        """Interrogé chaque seconde par le watchdog de hermes_client pendant un tour."""
        if not self.reason and NOW() >= self.deadline:
            self.reason = "heure_limite"
        if not self.reason:
            self._ollama()
        return self.reason

    def check(self) -> None:
        why = self.abort()
        if why:
            raise Abort(why)

    def check_memory(self) -> None:
        now = _mem_snapshot()
        if now == self.mem:
            return
        self.reason = "memoire_modifiee"
        diff = []
        for name in sorted(set(now) | set(self.mem)):
            diff += difflib.unified_diff(self.mem.get(name, "").splitlines(), now.get(name, "").splitlines(),
                                         f"avant/{name}", f"après/{name}", lineterm="")
        _progress("memoire", "echec", {"diff": "\n".join(diff)[:4000]})
        notify.publish(SOURCE, "error", "🚨 *Matinée tour arrêtée* — la mémoire de Hermes a changé pendant "
                       "un tour (interdit pour ce job). Diff conservé dans l'avancement du job "
                       "(state.db, étape `memoire`).")
        self.notified = True
        raise Abort("memoire_modifiee")


class Step:
    def __init__(self, name: str, guard: Guard, tokens: int, minutes: int | None):
        self.name, self.guard, self.tokens_max = name, guard, tokens
        self.tokens = self.turns = self.api_calls = 0
        self.t0 = NOW()
        self.end = min(guard.deadline, self.t0 + timedelta(minutes=minutes)) if minutes else guard.deadline

    def remaining_s(self) -> float:
        return (self.end - NOW()).total_seconds()

    def turn(self, title: str, message: str, budget: dict, on_tool=None) -> RunResult:
        self.guard.check()
        if self.tokens_max and self.tokens >= self.tokens_max:
            raise StepOver(f"budget tokens atteint ({self.tokens}/{self.tokens_max})")
        left = self.remaining_s()
        if left < 90:
            raise StepOver("temps de la tâche écoulé")
        b = dict(budget)
        b["max_duration_s"] = min(b["max_duration_s"], left)
        if self.tokens_max:
            b["max_tokens"] = min(b["max_tokens"], self.tokens_max - self.tokens)
        r = None
        for attempt in range(3):
            r = hermes_client.run_turn(OBJECTIVE, message, session_title=f"tour-{title}",
                                       stop_on_tokens=True, abort=self.guard.abort, on_tool=on_tool, **b)
            if r.status == "error" and "stream HTTP" in r.reason and attempt < 2:
                log.warning("[%s] %s, nouvel essai dans 30 s", title, r.reason)
                SLEEP(30)
                continue
            break
        self.tokens += r.tokens
        self.api_calls += r.api_calls
        self.turns += 1
        self.guard.check_memory()
        if self.guard.reason:
            raise Abort(self.guard.reason)
        return r


# ---------------------------------------------------------------- étape 0 : préparation

def _t0(ctx: dict, step: Step) -> dict:
    a_lire = settings.tower_read_dir()
    entries = tower.list_tree(a_lire, EXCLUDED_DIRS)
    skipped_dirs = sorted(e["path"][len(a_lire) + 1:] for e in entries if e["dir"])
    keep, excluded = [], []
    for e in entries:
        if e["dir"]:
            continue
        rel = e["path"][len(a_lire) + 1:]
        name = rel.rsplit("\\", 1)[-1]
        ext = "." + name.rsplit(".", 1)[1].lower() if "." in name.lstrip(".") else ""
        if secret_scan.sensitive_name(name):
            excluded.append((rel, "nom sensible, jamais lu"))
        elif name in SKIP_NAMES or name.endswith((".map", ".min.js")):
            excluded.append((rel, "fichier généré"))
        elif ext not in TEXT_EXT:
            excluded.append((rel, f"type {ext or 'sans extension'}"))
        elif e["size"] > MAX_FILE:
            excluded.append((rel, "plus de 300 Ko"))
        else:
            keep.append((rel, e["path"]))
    raw = tower.read_many([p for _, p in keep])
    texts: dict[str, str] = {}
    findings: dict[str, list] = {}
    for rel, p in keep:
        b = raw[p]
        if b"\x00" in b[:4096]:
            excluded.append((rel, "binaire"))
            continue
        try:
            t = b.decode("utf-8")
        except UnicodeDecodeError:
            t = b.decode("cp1252", "replace")
        red, f = secret_scan.redact(t.lstrip("\ufeff"))
        texts[rel] = red
        if f:
            findings[rel] = f
    step.guard.check()
    tower.remove(CORPUS, recurse=True)
    tower.write_many({f"{CORPUS}\\{rel}": t.encode("utf-8") for rel, t in texts.items()})

    day = NOW().strftime("%Y-%m-%d %H:%M")
    n_find = sum(len(v) for v in findings.values())
    rep = [f"# Rapport de secrets — « A lire » ({day})", "",
           "Aucune valeur n'est reproduite : fichier, ligne, type, longueur. Dans la copie du corpus",
           "(`C:\\jarvis-sandbox\\corpus`), chaque valeur est remplacée par `[SECRET MASQUÉ : type]`.", "",
           f"- Fichiers lus : {len(texts)} ; constats : {n_find} dans {len(findings)} fichier(s).",
           f"- Fichiers au nom sensible, jamais lus : {sum(1 for _, r in excluded if r.startswith('nom'))}.", ""]
    if findings:
        rep += ["| Fichier | Ligne | Type | Longueur |", "|---|---|---|---|"]
        rep += [f"| `{rel}` | {f.line} | {f.kind} | {f.length} |" for rel in sorted(findings) for f in findings[rel]]
    else:
        rep.append("Aucun secret détecté.")
    rep += ["", "## Fichiers au nom sensible (non lus)", ""]
    rep += [f"- `{rel}`" for rel, r in excluded if r.startswith("nom")] or ["- aucun"]
    by_top: dict[str, list[int]] = {}
    for rel in texts:
        by_top.setdefault(rel.split("\\", 1)[0] if "\\" in rel else ".", [0, 0])[0] += 1
    for rel, _ in excluded:
        by_top.setdefault(rel.split("\\", 1)[0] if "\\" in rel else ".", [0, 0])[1] += 1
    inv = [f"# Inventaire de « A lire » ({day})", "",
           "| Dossier | Fichiers copiés (expurgés) | Fichiers exclus |", "|---|---|---|"]
    inv += [f"| `{k}` | {v[0]} | {v[1]} |" for k, v in sorted(by_top.items())]
    inv += ["", "## Dossiers non parcourus", ""] + ([f"- `{d}`" for d in skipped_dirs] or ["- aucun"])
    inv += ["", "## Fichiers exclus", ""] + [f"- `{rel}` : {r}" for rel, r in sorted(excluded)]
    tower.write_many({f"{OUT}\\rapport-secrets.md": "\n".join(rep).encode(),
                      f"{SB}\\inventaire-a-lire.md": "\n".join(inv).encode()})

    ctx["docs_haxome"] = {rel.split("\\", 1)[1]: t for rel, t in texts.items()
                          if rel.startswith(HAXOME + "\\") and rel.count("\\") == 1 and rel.endswith(".md")}
    hax = {_sha(t) for rel, t in texts.items() if rel.startswith(HAXOME + "\\")}
    ctx["profil_docs"] = [(rel, t) for rel, t in sorted(texts.items())
                          if not rel.startswith(HAXOME + "\\") and _sha(t) not in hax
                          and ("." + rel.rsplit(".", 1)[-1].lower()) in DOC_EXT]
    ctx["prep_ok"] = True
    return {"fichiers_copies": len(texts), "exclus": len(excluded), "dossiers_non_parcourus": len(skipped_dirs),
            "secrets": n_find, "fichiers_avec_secrets": len(findings), "docs_haxome": len(ctx["docs_haxome"]),
            "docs_profil": len(ctx["profil_docs"])}


# ---------------------------------------------------------------- étape 2 : index

def _t2(ctx: dict, step: Step) -> dict:
    idx = embed.build_index(ctx["docs_haxome"], should_stop=step.guard.abort)
    tower.write_text(f"{OUT}\\index.json", json.dumps(idx, ensure_ascii=False))
    top = embed.search(idx, "Sur quels ports écoute le broker MQTT ?", k=1)
    ctx["index_ok"] = True
    return {"modele": idx["model"], "morceaux": len(idx["chunks"]), "dims": idx["dims"],
            "embed_s": idx["embed_s"], "test": top[0][1]["file"] if top else None}


# ---------------------------------------------------------------- étape 1 : docs HAXOME

def _parts(text: str, size: int = MAP_CHARS) -> list[str]:
    out, cur = [], ""
    for para in text.split("\n\n"):
        if len(cur) + len(para) > size and cur:
            out.append(cur)
            cur = ""
        cur += para + "\n\n"
        while len(cur) > size * 1.5:
            out.append(cur[:size])
            cur = cur[size:]
    if cur.strip():
        out.append(cur)
    return out


def _sections(text: str) -> dict[str, list[str]]:
    sec: dict[str, list[str]] = {"INDEX": [], "FAITS": [], "PROFIL": []}
    cur = None
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^\**(INDEX|FAITS|PROFIL)\**\s*:\s*(.*)$", s, re.I)
        if m:
            cur = m.group(1).upper()
            if m.group(2).strip():
                sec[cur].append(m.group(2).strip())
            continue
        if cur and s.startswith(("-", "•", "*")):
            item = s.lstrip("-•* ").strip()
            if item and "[SECRET MASQUÉ" not in item:
                sec[cur].append(item)
    return sec


def _map_prompt(name: str, i: int, n: int, text: str) -> str:
    return (PRE + f"Voici un extrait du document « {name} » (partie {i}/{n}) du projet HAXOME.\n"
            "Produis EXACTEMENT ce format, sans rien d'autre :\n"
            "INDEX: <une phrase : de quoi parle cet extrait>\n"
            "FAITS:\n"
            f"- <fait stable et vérifiable : matériel, adresse IP, version, choix technique, décision datée…> [{name}]\n"
            "(10 à 25 faits, les plus utiles ; pas d'état temporaire ni de tâche à faire)\n"
            "PROFIL:\n"
            f"- <ce que l'extrait révèle sur son auteur : projets, compétences, équipement, préférences, façon de travailler> [{name}]\n"
            "(0 à 8 lignes ; rien sur des tiers au-delà de leur lien avec l'auteur ; aucune coordonnée)\n\n"
            f"--- DÉBUT ---\n{text}\n--- FIN ---")


def _t1(ctx: dict, step: Step) -> dict:
    st = ctx.setdefault("t1_haxome", {})
    docs = ctx["docs_haxome"]
    facts, index, profil = [], {}, []
    jobs = []
    for name in sorted(docs):
        parts = _parts(docs[name])
        jobs += [(name, i + 1, len(parts), part) for i, part in enumerate(parts)]
    done = 0
    for name, i, n, part in jobs:
        if step.remaining_s() < REDUCE_RESERVE_S:
            st["arret_lecture"] = "temps réservé à la synthèse"
            break
        r = step.turn(f"haxome-{done:02d}", _map_prompt(name, i, n, part), MAP_TURN)
        done += 1
        if r.status not in ("ok", "over_budget"):
            st.setdefault("tours_en_echec", []).append(f"{name} {i}/{n} : {r.status} {r.reason}"[:120])
            continue
        sec = _sections(r.output)
        if sec["INDEX"] and name not in index:
            index[name] = sec["INDEX"][0]
        facts += [f if "[" in f else f"{f} [{name}]" for f in sec["FAITS"]]
        profil += [p if "[" in p else f"{p} [{name}]" for p in sec["PROFIL"]]
        st.update(extraits_lus=done, extraits_total=len(jobs), faits=len(facts))
    ctx["profil_lines"] = profil
    if not facts:
        raise RuntimeError("aucun fait extrait")

    ask = (PRE + "Voici des faits extraits des documents du projet HAXOME, chacun avec sa source entre crochets.\n"
           "Rédige une fiche de faits stables en Markdown : un titre « # Fiche HAXOME », puis AU PLUS 40 lignes, "
           "des puces courtes groupées par thème (## Réseau, ## Machines, ## Audio, ## Domotique, "
           "## Impression 3D, ## Autres), chaque puce terminée par sa source entre crochets [fichier]. "
           "Quand deux faits se contredisent, garde l'information datée la plus récente et signale la "
           "contradiction. Réponds uniquement avec la fiche.\n\nFAITS :\n" + "\n".join(f"- {f}" for f in facts))
    r = step.turn("haxome-fiche", ask, {**MAP_TURN, "max_duration_s": 540})
    fiche = r.output.strip()
    body = [l for l in fiche.splitlines() if l.strip() and not l.startswith("#")]
    if r.status in ("ok", "over_budget") and len(body) > 40 and step.remaining_s() > 200:
        r2 = step.turn("haxome-fiche-court", PRE + "Raccourcis cette fiche à 40 lignes au plus (titres non "
                       "compris), en gardant les sources entre crochets. Réponds uniquement avec la fiche.\n\n"
                       + fiche, MAP_TURN)
        if r2.status in ("ok", "over_budget") and r2.output.strip():
            fiche = r2.output.strip()
    kept, n = [], 0
    for l in fiche.splitlines():
        if "[SECRET MASQUÉ" in l:
            continue
        if l.strip() and not l.startswith("#"):
            n += 1
            if n > 40:
                continue
        kept.append(l)
    day = NOW().strftime("%Y-%m-%d")
    tower.write_text(FICHE, f"<!-- Brouillon rédigé par JARVIS (job matinée tour, {day}) à partir de la copie "
                            f"expurgée des docs HAXOME. À relire. -->\n" + "\n".join(kept) + "\n")
    st.update(fiche_lignes=min(n, 40), fiche_tronquee=n > 40)

    rows = "\n".join(f"| `{name}` | {index.get(name, '(non lu)')} |" for name in sorted(docs))
    skill = SKILL_TEMPLATE.replace("{DAY}", day).replace("{ROWS}", rows).replace("{OWNER}", settings.owner_name())
    tower.write_text(SKILL, skill)
    st.update(skill="brouillon écrit", index_fichiers=len(index))
    return dict(st)


SKILL_TEMPLATE = """---
name: haxome-docs
description: Documentation du projet HAXOME (homelab audio et domotique de {OWNER}) — Proxmox et ses LXC, chaîne audio CamillaDSP, MQTT, Home Assistant, Klipper, machines et achats. Recherche sémantique, recherche texte et lecture des documents.
version: 0.1.0
platforms: [linux]
metadata:
  hermes:
    tags: [haxome, homelab, documentation]
    category: knowledge
    requires_toolsets: [terminal]
required_environment_variables: []
---

# haxome-docs

Brouillon généré le {DAY} par le job « matinée tour » (index rédigé par JARVIS). À relire avant
installation dans `/home/agent/skills-bras-droit/`.

## When to Use
- Une question porte sur le projet HAXOME : réseau et IP, conteneurs Proxmox, audio (CamillaDSP,
  DAC, ampli, exciters), MQTT et Home Assistant, ESP32, imprimante 3D et Klipper, machines,
  disques, achats et budget, décisions datées.

## When NOT to Use
- État en direct du homelab (utiliser `homelab-inventory`) ; les docs décrivent, elles ne mesurent pas.

## Procedure
1. Recherche sémantique : `cd /home/agent && python3 -m initiatives.haxome_docs cherche "<question>"`
2. Recherche texte : `cd /home/agent && python3 -m initiatives.haxome_docs grep "<mot>"`
3. Lecture : `cd /home/agent && python3 -m initiatives.haxome_docs lire <fichier> [début [fin]]`
4. Répondre court, avec la source entre crochets, ex. `[08_mqtt_topics.md]`.
5. Rien trouvé : dire que l'information n'est pas dans les documents. Ne pas compléter de mémoire.

## Index des documents

| Fichier | Contenu |
|---|---|
{ROWS}

## Pitfalls
- Les documents se contredisent parfois (versions successives) : préférer l'entrée datée la plus
  récente et signaler la contradiction.
- La copie lue est expurgée : `[SECRET MASQUÉ : …]` remplace les valeurs sensibles ; ne jamais
  chercher l'original.
- Les IP ne suivent pas les numéros de CT.

## Verification
- La réponse cite au moins un fichier de l'index, et la citation contient bien l'information.
"""


# ---------------------------------------------------------------- étape 3 : profil

PII = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?:\+33|0)[1-9](?:[ .-]?\d{2}){4}|"
                 r"\b\d{1,4}\s*(?:bis|ter)?\s*,?\s*(?:rue|avenue|av\.|boulevard|bd|chemin|allée|impasse|place)\b", re.I)


def _t3(ctx: dict, step: Step) -> dict:
    st = ctx.setdefault("t3_profil", {})
    who = settings.owner_name()
    obs = list(ctx.get("profil_lines") or [])
    groups, cur = [], ""
    for rel, text in ctx["profil_docs"]:
        block = f"=== {rel} ===\n{text[:MAP_CHARS]}\n"
        if len(cur) + len(block) > MAP_CHARS and cur:
            groups.append(cur)
            cur = ""
        cur += block
    if cur:
        groups.append(cur)
    for i, g in enumerate(groups):
        if step.remaining_s() < 360:
            st["arret_lecture"] = "temps réservé à la synthèse"
            break
        r = step.turn(f"profil-{i:02d}", PRE + f"Voici des fichiers du dossier « A lire » de {who} (chemin en tête "
                      f"de chaque fichier). Liste ce qu'ils révèlent sur {who} : projets, compétences, outils, "
                      "équipement, centres d'intérêt, façon de travailler, préférences. Format : une ligne par "
                      "élément « - <élément> [chemin du fichier] », 0 à 12 lignes, rien d'autre. Exclusions "
                      "strictes : aucun secret, aucun identifiant, aucune coordonnée (adresse, téléphone, "
                      "e-mail), rien de médical ni de financier personnel, rien sur des tiers au-delà de leur "
                      f"lien avec {who}. Si rien d'utile : « - (rien) ».\n\n" + g, MAP_TURN)
        if r.status in ("ok", "over_budget"):
            obs += [l.strip().lstrip("-•* ").strip() for l in r.output.splitlines()
                    if l.strip().startswith(("-", "•", "*")) and "(rien)" not in l]
        st.update(groupes_lus=i + 1, groupes_total=len(groups), observations=len(obs))
    obs = [o for o in obs if "[" in o and not PII.search(o) and "[SECRET MASQUÉ" not in o]
    if not obs:
        raise RuntimeError("aucune observation sourcée")
    r = step.turn("profil-synthese", PRE + f"Voici des observations sur {who} tirées de ses documents, chacune "
                  "avec sa source. Rédige un brouillon de profil en Markdown : titre « # Profil (brouillon) », "
                  "sections ## Projets, ## Compétences et outils, ## Équipement, ## Préférences et façon de "
                  "travailler, ## À vérifier. Chaque puce se termine par sa source [fichier] ; aucune puce sans "
                  "source ; au plus 60 lignes ; mêmes exclusions strictes (aucun secret, aucune coordonnée, rien "
                  "de médical ni de financier personnel, rien sur des tiers). Ne conclus rien que les sources ne "
                  "disent pas. Réponds uniquement avec le brouillon.\n\nOBSERVATIONS :\n"
                  + "\n".join(f"- {o}" for o in obs), {**MAP_TURN, "max_duration_s": 540})
    lines, dropped = [], 0
    for l in r.output.strip().splitlines():
        s = l.strip()
        if s.startswith(("-", "*", "•")) and ("[" not in s or PII.search(s) or "[SECRET MASQUÉ" in s):
            dropped += 1
            continue
        lines.append(l)
    day = NOW().strftime("%Y-%m-%d")
    tower.write_text(PROFIL, f"<!-- Brouillon rédigé par JARVIS (job matinée tour, {day}) depuis la copie expurgée "
                             f"de « A lire ». Rien n'a été mis en mémoire. Chaque ligne cite sa source. À relire. -->\n"
                             + "\n".join(lines) + "\n")
    st.update(lignes=sum(1 for l in lines if l.strip().startswith(("-", "*", "•"))), lignes_retirees=dropped)
    return dict(st)


# ---------------------------------------------------------------- étape 4 : banc

def _bench_prompt(q: dict, mode: str) -> str:
    tool = "cd /home/agent && python3 -m initiatives.haxome_docs"
    sem = (f"  {tool} cherche \"<question>\"   ← commence par celle-ci (recherche sémantique)\n"
           if mode == "avec" else "(la recherche sémantique n'est pas disponible pour cette question)\n")
    return ("Question d'évaluation sur la documentation du projet HAXOME (job automatique « matinée tour »).\n"
            "Règles : réponds uniquement à partir des documents HAXOME, avec l'outil ci-dessous (terminal) ; "
            "ne lis aucun autre fichier, n'écris rien, n'utilise pas la mémoire.\n"
            f"Outil :\n  {tool} liste\n  {tool} grep \"<mot ou expression>\"\n  {tool} lire <fichier> [début [fin]]\n"
            + sem +
            "Réponse : courte (1 à 3 phrases), en français, avec le fichier source entre crochets, "
            "ex. [08_mqtt_topics.md]. Si les documents ne contiennent pas l'information, réponds : "
            "« Je ne sais pas : ce n'est pas dans les documents. »\n\n"
            f"Question : {q['question']}")


def _contamination(events: list[dict], mode: str) -> list[str]:
    flags = set()
    for ev in events:
        t = json.dumps(ev.get("args"), ensure_ascii=False) + " " + str(ev.get("preview") or "")
        if re.search(r"bench|\.json\.z", t, re.I):
            flags.add("banc_consulté")
        if mode == "sans" and "haxome_docs" in t and re.search(r"\bcherche\b", t):
            flags.add("recherche_sémantique_en_mode_sans")
        if "haxome_docs" not in t and re.search(r"ssh|A lire|jarvis-sandbox", t, re.I):
            flags.add("lecture_hors_outil")
    return sorted(flags)


def _used_search(events: list[dict]) -> bool:
    # Essai du 23/09 : en mode « avec », JARVIS a fait liste/grep/lire sans appeler « cherche ».
    return any("haxome_docs" in json.dumps(ev.get("args"), ensure_ascii=False)
               and re.search(r"\bcherche\b", json.dumps(ev.get("args"), ensure_ascii=False)) for ev in events)


def _summary(results: list[dict], qs: dict) -> dict:
    done = {}
    for r in results:
        if r["status"] in ("ok", "over_budget"):
            done.setdefault(r["id"], set()).add(r["mode"])
    both = {i for i, m in done.items() if m == {"sans", "avec"}}
    out = {"questions_completes": len(both)}
    for mode in ("sans", "avec"):
        rows = [r for r in results if r["mode"] == mode and r["id"] in both]
        ans = [r for r in rows if qs[r["id"]].get("key_facts")]
        una = [r for r in rows if not qs[r["id"]].get("key_facts")]
        out[mode] = {
            "exactes": sum(r["exact"] for r in ans), "sur": len(ans),
            "score_moyen": round(sum(r["score"] for r in ans) / len(ans), 3) if ans else None,
            "abstentions_justes": sum(r["exact"] for r in una), "sans_reponse": len(una),
            "sources_citees": round(sum(bool(r["cited"]) for r in ans) / len(ans), 3) if ans else None,
            "duree_moy_s": round(sum(r["duration_s"] for r in rows) / len(rows), 1) if rows else None,
            "tokens": sum(r["tokens"] for r in rows),
            "contaminations": sum(1 for r in rows if r["contamination"]),
            "recherche_semantique_utilisee": sum(1 for r in rows if r.get("semantique")),
        }
    out["erreurs"] = sum(1 for r in results if r["status"] not in ("ok", "over_budget"))
    return out


def _t4(ctx: dict, step: Step) -> dict:
    st = ctx.setdefault("t4_banc", {})
    raw = tower.read_bytes(BENCH_PATH)
    bench = json.loads(raw.decode("utf-8"))
    errs = bench_score.validate(bench)
    if errs:
        raise RuntimeError("banc invalide : " + "; ".join(errs)[:200])
    qs = {q["id"]: q for q in bench["questions"]}
    missing = {q["id"]: bench_score.facts_in_corpus(q, ctx["docs_haxome"])
               for q in bench["questions"] if q.get("key_facts")}
    missing = {k: v for k, v in missing.items() if v}
    st.update(banc=bench.get("version"), questions=len(qs), faits_absents_du_corpus=missing)
    # Le banc (réponses attendues) est dans le sandbox, que JARVIS peut lire : on le masque pendant
    # le passage (copie compressée, illisible par grep) et on le remet ensuite, quoi qu'il arrive.
    tower.write_many({BENCH_HIDDEN: base64.b64encode(zlib.compress(raw))})
    tower.remove(BENCH_PATH)
    results: list[dict] = []
    day = NOW().strftime("%Y-%m-%d")
    try:
        for i, q in enumerate(bench["questions"]):
            for mode in (("sans", "avec") if i % 2 == 0 else ("avec", "sans")):
                if mode == "avec" and not ctx.get("index_ok"):
                    results.append({"id": q["id"], "mode": mode, "status": "non_fait", "reason": "pas d'index",
                                    "score": 0.0, "exact": False, "cited": None, "abstained": False,
                                    "duration_s": 0, "tokens": 0, "api_calls": 0, "contamination": [], "answer": ""})
                    continue
                events: list[dict] = []
                r = step.turn(f"banc-{q['id']}-{mode}", _bench_prompt(q, mode), BENCH_TURN, on_tool=events.append)
                ok = r.status in ("ok", "over_budget")
                s = bench_score.score(q, r.output) if ok else {"score": 0.0, "exact": False, "cited": None,
                                                                "abstained": False}
                results.append({"id": q["id"], "mode": mode, "status": r.status, "reason": r.reason[:120],
                                "score": s["score"], "exact": s["exact"], "cited": s.get("cited"),
                                "abstained": s.get("abstained"), "duration_s": r.duration_s, "tokens": r.tokens,
                                "api_calls": r.api_calls, "contamination": _contamination(events, mode),
                                "outils": len(events), "semantique": _used_search(events),
                                "answer": r.output[:1500]})
            st["resume"] = _summary(results, qs)
            st["passages"] = len(results)
            _progress("t4_banc", "en_cours", st)
    finally:
        try:
            tower.write_many({BENCH_PATH: raw})
            tower.remove(BENCH_HIDDEN)
        except Exception:  # noqa: BLE001  (report() réessaie à 12:00)
            log.exception("restauration du banc")
        if results:
            _write_results(bench, qs, results, st, day)
    return dict(st)


def _write_results(bench: dict, qs: dict, results: list[dict], st: dict, day: str) -> None:
    summ = _summary(results, qs)
    doc = {"banc": bench.get("version"), "date": day, "modele": "gpt-oss:20b (Hermes, reasoning high)",
           "embedding": embed.MODEL, "resume": summ, "faits_absents_du_corpus": st.get("faits_absents_du_corpus"),
           "resultats": results}
    md = [f"# Banc {bench.get('version')} — {day}", "",
          f"Questions complètes dans les deux modes : {summ['questions_completes']} / {len(qs)} ; erreurs : {summ['erreurs']}.", "",
          "| Mode | Exactes | Score moyen | Abstentions justes | Sources citées | Durée moy. | Tokens | Contaminations |",
          "|---|---|---|---|---|---|---|---|"]
    for mode in ("sans", "avec"):
        m = summ[mode]
        md.append(f"| {mode} | {m['exactes']}/{m['sur']} | {m['score_moyen']} | {m['abstentions_justes']}/{m['sans_reponse']} "
                  f"| {m['sources_citees']} | {m['duree_moy_s']} s | {m['tokens']} | {m['contaminations']} |")
    md += ["", "| Question | Mode | Score | Exacte | Source | Durée | Statut | Contamination |", "|---|---|---|---|---|---|---|---|"]
    for r in results:
        md.append(f"| {r['id']} | {r['mode']} | {r['score']} | {'oui' if r['exact'] else 'non'} | "
                  f"{'-' if r['cited'] is None else ('oui' if r['cited'] else 'non')} | {r['duration_s']} s | "
                  f"{r['status']} | {', '.join(r['contamination']) or '-'} |")
    tower.write_many({f"{SB}\\bench\\resultats-{day}.json": json.dumps(doc, ensure_ascii=False, indent=1).encode(),
                      f"{SB}\\bench\\resultats-{day}.md": "\n".join(md).encode()})


# ---------------------------------------------------------------- orchestration

STEPS = [("t0_preparation", _t0, None), ("t2_index", _t2, "t2"), ("t1_haxome", _t1, "t1"),
         ("t3_profil", _t3, "t3"), ("t4_banc", _t4, "t4")]


def _at(hm: tuple[int, int]) -> datetime:
    return NOW().replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)


def run() -> RunResult:
    t0 = time.time()
    _progress("demarrage", "en_cours", {"debut": NOW().strftime("%H:%M")})
    tries = 0
    while True:
        tries += 1
        ok_o, ok_t = hermes_client.ollama_up(), tower.ping()
        if ok_o and ok_t:
            break
        if NOW() + timedelta(seconds=RETRY_EVERY_S) > _at(RETRY_UNTIL):
            detail = {"essais": tries, "ollama": ok_o, "tour_ssh": ok_t, "abandon": NOW().strftime("%H:%M")}
            _progress("demarrage", "echec", detail)
            down = " et ".join(x for x, ok in (("Ollama", ok_o), ("la tour (SSH)", ok_t)) if not ok)
            verb = "ne répondent pas" if " et " in down else "ne répond pas"
            notify.publish(SOURCE, "warn", f"⚠️ *Matinée tour abandonnée* — à {detail['abandon']}, {down} "
                           f"{verb} après {tries} essais (toutes les 5 min depuis 08:05). Rien n'a été lancé.")
            return RunResult(status="error", reason="tour ou Ollama injoignable jusqu'à 09:00",
                             duration_s=round(time.time() - t0, 2))
        log.info("tour/Ollama indisponible (ollama=%s ssh=%s), nouvel essai dans %d s", ok_o, ok_t, RETRY_EVERY_S)
        SLEEP(RETRY_EVERY_S)
    _progress("demarrage", "ok", {"essais": tries, "lancement": NOW().strftime("%H:%M")})

    guard = Guard(_at(DEADLINE))
    ctx: dict = {}
    total_tokens = 0
    for name, fn, key in STEPS:
        if guard.reason:
            _progress(name, "non_fait", {"raison": guard.reason})
            continue
        if name != "t0_preparation" and not ctx.get("prep_ok"):
            _progress(name, "non_fait", {"raison": "préparation en échec"})
            continue
        tokens, minutes = BUDGETS.get(key, (0, None)) if key else (0, None)
        step = Step(name, guard, tokens, minutes)
        _progress(name, "en_cours", {})
        try:
            detail, status = fn(ctx, step), "ok"
        except (StepOver, Abort) as e:
            detail = dict(ctx.get(name) or {})
            status = "partiel" if detail else "echec"
            detail["arret"] = str(e)
        except Exception as e:  # noqa: BLE001
            log.exception("[%s]", name)
            detail = dict(ctx.get(name) or {})
            detail["erreur"] = f"{type(e).__name__}: {e}"[:300]
            status = "partiel" if len(detail) > 1 else "echec"
        detail.update(tokens=step.tokens, tours=step.turns,
                      duree_min=round((NOW() - step.t0).total_seconds() / 60, 1))
        total_tokens += step.tokens
        _progress(name, status, detail)
        log.info("[%s] %s %s", name, status, json.dumps(detail, ensure_ascii=False)[:300])

    if guard.reason == "ollama_hors_ligne" and not guard.notified:
        notify.publish(SOURCE, "warn", f"⚠️ *Matinée tour arrêtée à {NOW().strftime('%H:%M')}* — Ollama ne répond "
                       "plus. Arrêt propre ; le rapport de 12:00 dira ce qui est fait.")
    _progress("fin", "ok" if not guard.reason or guard.reason == "heure_limite" else "echec",
              {"heure": NOW().strftime("%H:%M"), "raison": guard.reason})
    return RunResult(status="ok" if not guard.reason else "stopped", reason=guard.reason or "terminé",
                     tokens=total_tokens, duration_s=round(time.time() - t0, 2))


# ---------------------------------------------------------------- rapport de 12:00

LABELS = {"t0_preparation": "0. Préparation (inventaire, secrets, copie expurgée)",
          "t1_haxome": "1. Docs HAXOME (fiche, skill)", "t2_index": "2. Index sémantique",
          "t3_profil": "3. Profil (brouillon)", "t4_banc": "4. Banc d'évaluation"}
ICON = {"ok": "✅", "partiel": "🟠", "echec": "❌", "non_fait": "⏭️", "en_cours": "⏳"}


def _line(step: str, p: dict) -> str:
    d = p["detail"]
    extra = ""
    if step == "t0_preparation" and "fichiers_copies" in d:
        extra = (f"{d['fichiers_copies']} fichiers copiés, {d['exclus']} exclus ; secrets : {d['secrets']} "
                 f"constat(s) dans {d['fichiers_avec_secrets']} fichier(s)")
    elif step == "t2_index" and "morceaux" in d:
        extra = f"{d['morceaux']} morceaux, {d['embed_s']} s"
    elif step == "t1_haxome":
        extra = ", ".join(x for x in [f"{d.get('extraits_lus', 0)}/{d.get('extraits_total', '?')} extraits lus",
                                      f"fiche {d['fiche_lignes']} lignes" if "fiche_lignes" in d else "",
                                      "skill écrit" if d.get("skill") else ""] if x)
    elif step == "t3_profil":
        extra = f"{d['lignes']} lignes" if "lignes" in d else f"{d.get('observations', 0)} observations"
    elif step == "t4_banc" and d.get("resume"):
        s = d["resume"]
        a, b = s["sans"], s["avec"]
        extra = (f"{s['questions_completes']} questions dans les 2 modes — sans recherche : {a['exactes']}/{a['sur']} "
                 f"exactes, {a['abstentions_justes']}/{a['sans_reponse']} « je ne sais pas » ; avec : "
                 f"{b['exactes']}/{b['sur']}, {b['abstentions_justes']}/{b['sans_reponse']} (recherche sémantique "
                 f"lancée {b.get('recherche_semantique_utilisee', 0)}/{b['sur'] + b['sans_reponse']} fois)")
        if a["contaminations"] or b["contaminations"]:
            extra += f" ; ⚠️ {a['contaminations'] + b['contaminations']} réponse(s) contaminée(s)"
    why = d.get("arret") or d.get("erreur") or d.get("raison")
    if why:
        extra += f" — {why}" if extra else str(why)
    return f"{ICON.get(p['status'], '•')} {LABELS[step]} : {extra or p['status']}"[:400]


REASONS = {"ollama_hors_ligne": "Ollama hors ligne", "heure_limite": "heure limite de 11:50",
           "memoire_modifiee": "mémoire de Hermes modifiée"}


def _tg_escape(text: str) -> str:
    """Markdown « legacy » de Telegram : un _ ou un [ hors `code` casse tout le message."""
    for k, v in REASONS.items():
        text = text.replace(k, v)
    parts = text.split("`")
    for i in range(0, len(parts), 2):
        parts[i] = parts[i].replace("_", "\\_").replace("[", "\\[")
    return "`".join(parts)


def report() -> RunResult:
    t0 = time.time()
    prog = {p["step"]: p for p in models.get_progress(JOB)}
    try:  # filet : remettre le banc s'il est resté masqué
        if tower.exists(BENCH_HIDDEN) and not tower.exists(BENCH_PATH):
            raw = zlib.decompress(base64.b64decode(tower.read_bytes(BENCH_HIDDEN)))
            tower.write_many({BENCH_PATH: raw})
            tower.remove(BENCH_HIDDEN)
    except Exception:  # noqa: BLE001
        log.exception("restauration du banc au rapport")
    lines = ["🤖 *Matinée tour — rapport de 12:00*"]
    start = prog.get("demarrage")
    if not start:
        lines.append("❌ Le job ne s'est pas lancé (aucune trace dans l'avancement).")
    elif start["status"] == "echec":
        d = start["detail"]
        lines.append(f"❌ Abandon à {d.get('abandon')} : Ollama {'OK' if d.get('ollama') else 'injoignable'}, "
                     f"tour {'OK' if d.get('tour_ssh') else 'injoignable'} ({d.get('essais')} essais).")
    else:
        lines.append(f"Lancé à {start['detail'].get('lancement')} ({start['detail'].get('essais')} essai(s)).")
        for step in ("t0_preparation", "t1_haxome", "t2_index", "t3_profil", "t4_banc"):
            if step in prog:
                lines.append(_line(step, prog[step]))
        fin = prog.get("fin")
        if fin:
            why = fin["detail"].get("raison")
            lines.append(f"Fin à {fin['detail'].get('heure')}" + (f" (arrêt : {why})." if why else "."))
        elif any(p["status"] == "en_cours" for p in prog.values()):
            lines.append("⏳ Le job tourne encore ou s'est interrompu sans se terminer.")
        if "memoire" in prog:
            lines.append("🚨 La mémoire de Hermes a changé pendant un tour : diff dans l'étape `memoire`.")
        # Pas de « \ » juste avant un ` : Telegram le lit comme un échappement et refuse le
        # message entier (HTTP 400 « can't parse entities », rapport du 24/09).
        lines.append("Fichiers dans `C:\\jarvis-sandbox` : fiche-haxome.md, profil-brouillon.md, haxome/, "
                     "skills/haxome-docs/, bench/resultats-*.")
    raw_text = "\n".join(lines)
    text = _tg_escape(raw_text)
    statuses = [p["status"] for k, p in prog.items() if k.startswith("t")]
    level = ("success" if statuses and all(s == "ok" for s in statuses)
             else "warn" if any(s in ("ok", "partiel") for s in statuses) else "error")
    notify.publish(SOURCE, level, text)
    try:
        tower.write_text(f"{SB}\\rapport-matinee-{NOW().strftime('%Y-%m-%d')}.md", raw_text.replace("*", "") + "\n")
    except Exception:  # noqa: BLE001
        log.exception("écriture du rapport dans le sandbox")
    return RunResult(status="ok", reason=f"rapport {level}", duration_s=round(time.time() - t0, 2), output=text)
