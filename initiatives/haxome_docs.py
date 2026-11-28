"""Outil de lecture des docs HAXOME pour JARVIS (lecture seule, copie expurgée dans le sandbox).

    python3 -m initiatives.haxome_docs liste
    python3 -m initiatives.haxome_docs grep "<motif>"             # insensible à la casse, 40 lignes max
    python3 -m initiatives.haxome_docs lire <fichier> [début [fin]]  # 200 lignes max
    python3 -m initiatives.haxome_docs cherche "<question>"       # recherche sémantique, 5 passages

Ne lit que C:\\jarvis-sandbox\\corpus\\HAXOME-docs (et l'index C:\\jarvis-sandbox\\haxome\\index.json).
N'écrit rien."""
import json
import re
import sys

from . import embed, tower

DOCS_DIR = tower.SANDBOX + "\\corpus\\HAXOME-docs"
INDEX = tower.SANDBOX + "\\haxome\\index.json"
MAX_GREP = 40
MAX_LINES = 200


def _names() -> list[str]:
    return sorted(e["path"].rsplit("\\", 1)[1] for e in tower.list_tree(DOCS_DIR, []) if not e["dir"])


def _docs() -> dict[str, str]:
    names = _names()
    raw = tower.read_many([f"{DOCS_DIR}\\{n}" for n in names])
    return {n: raw[f"{DOCS_DIR}\\{n}"].decode("utf-8", "replace") for n in names}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("liste", "grep", "lire", "cherche"):
        print(__doc__.strip())
        return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "liste":
        for n in _names():
            print(n)
        return 0
    if cmd == "grep":
        if not args:
            print("motif manquant")
            return 2
        pat = re.compile(re.escape(" ".join(args)), re.I)
        n = 0
        for name, text in _docs().items():
            for i, line in enumerate(text.splitlines(), 1):
                if pat.search(line):
                    print(f"{name}:{i}: {line.strip()[:300]}")
                    n += 1
                    if n >= MAX_GREP:
                        print(f"… (limite de {MAX_GREP} lignes atteinte)")
                        return 0
        if not n:
            print("aucune ligne trouvée")
        return 0
    if cmd == "lire":
        if not args or "\\" in args[0] or "/" in args[0] or args[0] not in _names():
            print("fichier inconnu ; voir : liste")
            return 2
        lines = tower.read_bytes(f"{DOCS_DIR}\\{args[0]}").decode("utf-8", "replace").splitlines()
        a = max(1, int(args[1])) if len(args) > 1 else 1
        b = min(len(lines), int(args[2]) if len(args) > 2 else a + MAX_LINES - 1, a + MAX_LINES - 1)
        for i in range(a, b + 1):
            print(f"{i}: {lines[i - 1]}")
        if b < len(lines):
            print(f"… ({len(lines)} lignes au total ; suite : lire {args[0]} {b + 1})")
        return 0
    # cherche
    if not args:
        print("question manquante")
        return 2
    index = json.loads(tower.read_bytes(INDEX).decode("utf-8"))
    for s, c in embed.search(index, " ".join(args)):
        print(f"### {c['file']} lignes {c['start']}-{c['end']} — {c['heading']} (score {s:.2f})")
        print(c["text"][:1200])
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
