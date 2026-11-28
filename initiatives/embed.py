"""Index sémantique des docs HAXOME : découpage Markdown par titres, embeddings Ollama
(qwen3-embedding:0.6b sur le CPU de la tour : gpt-oss occupe déjà le GPU), recherche cosinus.
Sans numpy : ~250 morceaux × 1024 dimensions, une requête se calcule en quelques ms."""
import array
import base64
import json
import math
import re
import time
import urllib.request

from . import settings

MODEL = "qwen3-embedding:0.6b"
# num_gpu 0 : sur le CPU, gpt-oss garde sa place en VRAM. num_ctx 2048 : 2,1 Go de RAM au lieu
# de 5,8 Go avec le contexte par défaut (32K) ; un morceau fait au plus ~500 tokens.
OPTIONS = {"num_gpu": 0, "num_ctx": 2048}
QUERY_PREFIX = ("Instruct: Given a question about a home-lab project, retrieve the documentation "
                "passages that answer it\nQuery: ")
MAX_CHARS = 1500
BATCH = 16

EMBED_FN = None  # injectable pour les tests : list[str] -> list[list[float]]


def _post(texts: list[str], timeout: float) -> list[list[float]]:
    body = json.dumps({"model": MODEL, "input": texts, "options": OPTIONS,
                       "keep_alive": "10m", "truncate": True}).encode()
    req = urllib.request.Request(f"{settings.ollama_url()}/api/embed", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())["embeddings"]


def _norm(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embed(texts: list[str], timeout: float = 300) -> list[list[float]]:
    fn = EMBED_FN or (lambda b: _post(b, timeout))
    out: list[list[float]] = []
    for i in range(0, len(texts), BATCH):
        out.extend(_norm(v) for v in fn(texts[i:i + BATCH]))
    return out


def chunk_markdown(fname: str, text: str, max_chars: int = MAX_CHARS) -> list[dict]:
    """Morceaux {file, heading, start, end, text} ; lignes numérotées à partir de 1."""
    lines = text.split("\n")
    sections: list[tuple[list[str], int, list[str]]] = []  # (titres, première ligne, lignes)
    path: list[str] = []
    cur: list[str] = []
    start = 1
    fence = False
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            if any(x.strip() for x in cur):
                sections.append((list(path), start, cur))
            level = len(m.group(1))
            path = path[:level - 1] + [m.group(2).strip()]
            cur, start = [line], i
        else:
            cur.append(line)
    if any(x.strip() for x in cur):
        sections.append((list(path), start, cur))

    chunks = []
    for titles, first, sec in sections:
        heading = " > ".join(titles) or fname
        buf: list[str] = []
        buf_start = first
        size = 0

        def flush(end_line: int) -> None:
            body = "\n".join(buf).strip()
            if body:
                chunks.append({"file": fname, "heading": heading, "start": buf_start,
                               "end": end_line, "text": body})

        for j, line in enumerate(sec):
            ln = first + j
            pieces = [line[k:k + max_chars] for k in range(0, len(line), max_chars)] or [""]
            for piece in pieces:
                if size + len(piece) > max_chars and buf:
                    flush(ln - 1 if piece is pieces[0] else ln)
                    buf, size, buf_start = [], 0, ln
                buf.append(piece)
                size += len(piece) + 1
        flush(first + len(sec) - 1)
    return chunks


def _pack(v: list[float]) -> str:
    return base64.b64encode(array.array("f", v).tobytes()).decode()


def _unpack(s: str) -> list[float]:
    a = array.array("f")
    a.frombytes(base64.b64decode(s))
    return a.tolist()


def build_index(docs: dict[str, str], should_stop=None) -> dict:
    chunks = [c for name in sorted(docs) for c in chunk_markdown(name, docs[name])]
    texts = [f"{c['file']} — {c['heading']}\n{c['text']}" for c in chunks]
    t0 = time.time()
    vecs: list[list[float]] = []
    for i in range(0, len(texts), BATCH):
        if should_stop and should_stop():
            raise RuntimeError(f"arrêt demandé pendant l'indexation ({should_stop()})")
        vecs.extend(embed(texts[i:i + BATCH]))
    for c, v in zip(chunks, vecs):
        c["vec"] = _pack(v)
    return {"model": MODEL, "created": time.strftime("%Y-%m-%d %H:%M:%S"), "dims": len(vecs[0]) if vecs else 0,
            "embed_s": round(time.time() - t0, 1), "chunks": chunks}


def search(index: dict, query: str, k: int = 5) -> list[tuple[float, dict]]:
    qv = embed([QUERY_PREFIX + query])[0]
    scored = []
    for c in index["chunks"]:
        v = _unpack(c["vec"])
        scored.append((sum(a * b for a, b in zip(qv, v)), c))
    scored.sort(key=lambda x: -x[0])
    return scored[:k]
