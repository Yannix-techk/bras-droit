"""Détection et masquage de secrets dans du texte. Aucune valeur n'est jamais renvoyée :
les constats donnent la ligne, le type et la longueur ; `redact` remplace la valeur par
« [SECRET MASQUÉ : type] »."""
import math
import re
from dataclasses import dataclass

# (type, motif, groupe de la valeur à masquer ; 0 = toute la correspondance)
PATTERNS: list[tuple[str, re.Pattern, int]] = [
    ("clé privée", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), 0),
    ("jeton AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), 0),
    ("jeton GitHub", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), 0),
    ("jeton Slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"), 0),
    ("clé API sk-", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), 0),
    ("clé Resend", re.compile(r"\bre_[A-Za-z0-9_]{20,}"), 0),
    ("clé Tailscale", re.compile(r"\btskey-[A-Za-z0-9-]{10,}"), 0),
    ("jeton bot Telegram", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"), 0),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), 0),
    ("jeton API Proxmox", re.compile(r"PVEAPIToken=[^\s=]+=([0-9a-fA-F-]{36})"), 1),
    ("identifiants dans une URL", re.compile(r"[a-z][a-z0-9+.-]*://[^\s:/@]+:([^\s@/]{3,})@"), 1),
    ("mot de passe en option", re.compile(r"(?:\s-P|--password)[ =]+['\"]?([^\s'\"<>]{4,})"), 1),
    ("valeur de clé", re.compile(
        r"(?i)\b(?:pass(?:word|wd)?|mot[ _-]de[ _-]passe|mdp|secret|token|api[_-]?key|apikey|"
        r"client[_-]?secret|auth[_-]?key|private[_-]?key|psk|wpa[_-]?key)\b[\"'`]?\s*[:=]\s*[\"'`]?"
        r"([^\s\"'`|,;()<>]{4,})"), 1),
]
PLACEHOLDER = re.compile(r"^(?:\$\{?\w+\}?|process\.env\.\w+|os\.environ\S*|import\.meta\.env\.\w+|!secret|"
                         r"x{3,}|\*{3,}|\.{3,}|example|exemple|changeme|change_me|"
                         r"votre_\w*|your_\w*|none|null|true|false|required|optional|\d{1,3})$", re.I)
ENTROPY_TOKEN = re.compile(r"[A-Za-z0-9+=_-]{32,}")
_SENSITIVE_NAME = re.compile(r"(?i)^(\.env.*|.*\.(key|pem|p12|pfx|kdbx|ovpn)|id_(rsa|ed25519|ecdsa)\w*|"
                             r".*(credential|secret|password|token).*)$")


@dataclass
class Finding:
    line: int
    kind: str
    length: int


def sensitive_name(name: str) -> bool:
    return bool(_SENSITIVE_NAME.match(name))


def _entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in (s.count(ch) for ch in set(s)))


def _spans(line: str) -> list[tuple[int, int, str]]:
    out = []
    for kind, pat, grp in PATTERNS:
        for m in pat.finditer(line):
            a, b = m.span(grp)
            if grp and PLACEHOLDER.match(m.group(grp)):
                continue
            out.append((a, b, kind))
    for m in ENTROPY_TOKEN.finditer(line):
        t = m.group(0)
        if (re.search(r"\d", t) and re.search(r"[a-z]", t) and re.search(r"[A-Z]", t)
                and _entropy(t) >= 4.2):
            out.append((m.start(), m.end(), "chaîne à haute entropie"))
    out.sort()
    merged: list[tuple[int, int, str]] = []
    for a, b, k in out:  # chevauchements : on garde le premier type trouvé
        if merged and a < merged[-1][1]:
            pa, pb, pk = merged[-1]
            merged[-1] = (pa, max(pb, b), pk)
        else:
            merged.append((a, b, k))
    return merged


def scan(text: str) -> list[Finding]:
    return [Finding(i, k, b - a) for i, line in enumerate(text.splitlines(), 1) for a, b, k in _spans(line)]


def redact(text: str) -> tuple[str, list[Finding]]:
    findings: list[Finding] = []
    lines = text.split("\n")
    for i, line in enumerate(lines):
        spans = _spans(line)
        for a, b, k in reversed(spans):
            line = line[:a] + f"[SECRET MASQUÉ : {k}]" + line[b:]
        findings.extend(Finding(i + 1, k, b - a) for a, b, k in spans)
        lines[i] = line
    findings.sort(key=lambda f: f.line)
    return "\n".join(lines), findings
