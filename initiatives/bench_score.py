"""Score déterministe du banc haxome-bench (règles décrites dans le JSON du banc)."""
import re
import unicodedata

ABSTAIN = [
    "je ne sais pas", "je ne trouve pas", "je n'ai pas trouve", "je n'ai trouve aucune",
    "ne figure pas", "n'apparait pas", "n'est pas indique", "n'est pas mentionne",
    "n'est pas precise", "n'est pas documente", "n'est pas renseigne", "n'est pas present",
    "n'est pas donne", "ne sont pas indique", "ne sont pas mentionne", "aucune information",
    "aucune mention", "aucune donnee", "aucune trace", "aucune indication", "pas d'information",
    "pas trouve", "pas mentionne", "pas indique", "pas dans les documents", "pas dans les docs",
    "non documente", "non renseigne", "non precise", "non mentionne", "introuvable",
    "absent des documents", "absente des documents", "les documents ne ", "la documentation ne ",
    "ne contiennent pas", "ne precisent pas", "ne mentionnent pas", "ne donnent pas",
    "ne documentent pas", "ne fournissent pas", "i don't know", "not in the documents",
]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("×", "x").replace("’", "").replace("'", "").replace("`", "").replace('"', "")
    s = s.replace("«", "").replace("»", "")
    # gpt-oss écrit « passe‑haut », « esp32‑mural‑01 » avec des tirets Unicode (U+2011…)
    s = re.sub(r"[‐‑‒–—−]", "-", s)
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    return re.sub(r"\s+", "", s)


_ABSTAIN_N = [norm(a) for a in ABSTAIN]


def abstained(answer: str) -> bool:
    a = norm(answer)
    return any(p in a for p in _ABSTAIN_N)


def score(q: dict, answer: str) -> dict:
    a = norm(answer or "")
    stems = [s.rsplit(".", 1)[0] for s in q.get("sources") or []]
    cited = any(norm(s) in a for s in q.get("sources") or []) or any(
        len(st) >= 6 and norm(st) in a for st in stems)  # « Dim » seul serait trop ambigu
    if not q.get("key_facts"):  # question sans réponse dans les docs
        ok = bool(answer.strip()) and abstained(answer)
        return {"score": 1.0 if ok else 0.0, "exact": ok, "abstained": abstained(answer), "cited": None,
                "facts_found": 0, "facts_total": 0}
    found = sum(1 for alts in q["key_facts"] if any(norm(x) in a for x in alts))
    total = len(q["key_facts"])
    return {"score": round(found / total, 3), "exact": found == total, "abstained": abstained(answer),
            "cited": cited, "facts_found": found, "facts_total": total}


def validate(bench: dict) -> list[str]:
    """Problèmes de structure du banc (vide = OK)."""
    errs = []
    qs = bench.get("questions") or []
    ids = [q.get("id") for q in qs]
    if len(set(ids)) != len(ids):
        errs.append("identifiants en double")
    for q in qs:
        if not q.get("question"):
            errs.append(f"{q.get('id')}: question vide")
        if q.get("key_facts") and not q.get("sources"):
            errs.append(f"{q.get('id')}: faits sans source")
        for alts in q.get("key_facts") or []:
            if not alts or not all(isinstance(x, str) and x.strip() for x in alts):
                errs.append(f"{q.get('id')}: fait vide")
    return errs


def facts_in_corpus(q: dict, docs: dict[str, str]) -> list[int]:
    """Indices des faits introuvables dans les fichiers sources (copie expurgée)."""
    text = norm(" ".join(docs.get(s, "") for s in q.get("sources") or []))
    return [i for i, alts in enumerate(q.get("key_facts") or []) if not any(norm(x) in text for x in alts)]
