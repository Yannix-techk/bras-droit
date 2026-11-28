"""Accès à la tour PC-TOUR par SSH, compte Windows `jarvis` (clé du CT 109).

Lecture : là où `jarvis` a le droit (dont « A lire », en lecture seule par ACL).
Écriture et suppression : UNIQUEMENT sous C:\\jarvis-sandbox, vérifié ici avant chaque appel
(les ACL Windows refusent de toute façon l'écriture ailleurs).

Les scripts PowerShell passent en -EncodedCommand (aucun problème de guillemets) ; les données
passent par stdin en lignes base64 (ConvertFrom-Json de PowerShell 5.1 plafonne vers 2 Mo)."""
import base64
import json
import re
import subprocess

from . import settings

# Compte SSH de la tour (TOWER_SSH, par exemple jarvis@<tour>) et clé : dans le .env.
DEFAULT_KEY = "/home/agent/.ssh/id_ed25519_tour"
SANDBOX = "C:\\jarvis-sandbox"
_PRE = ("$ProgressPreference='SilentlyContinue';"
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ErrorActionPreference='Stop';")


class TowerError(RuntimeError):
    pass


def _clean_err(raw: bytes) -> str:
    s = raw.decode("utf-8", "replace")
    if "CLIXML" in s:  # erreurs PowerShell sérialisées
        parts = re.findall(r'<S S="Error">(.*?)</S>', s, re.S)
        s = "".join(parts).replace("_x000D__x000A_", " ")
    return " ".join(s.split())[:300]


def ps(script: str, stdin: bytes | None = None, timeout: float = 180, retries: int = 0) -> str:
    """Exécute un script PowerShell sur la tour. `retries` : nouvelles tentatives après un délai
    dépassé, pour les appels idempotents. Mesuré le 23/09 : ~13 % des appels qui envoient des
    données sur stdin restent bloqués (jamais ceux sans données) ; ils répondent sinon en 0,3 s."""
    enc = base64.b64encode((_PRE + script).encode("utf-16-le")).decode()
    host = settings.get("TOWER_SSH")
    if not host:
        raise TowerError(f"TOWER_SSH absent de {settings.ENV_PATH} (voir .env.example)")
    cmd = ["ssh", "-i", settings.get("TOWER_SSH_KEY", DEFAULT_KEY), "-o", "BatchMode=yes",
           "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=15", host,
           f"powershell -NoProfile -NonInteractive -EncodedCommand {enc}"]
    for attempt in range(retries + 1):
        try:
            r = subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired as e:
            if attempt < retries:
                continue
            raise TowerError(f"timeout {timeout}s ({retries + 1} essais)") from e
        if r.returncode != 0:
            raise TowerError(f"rc={r.returncode}: {_clean_err(r.stderr)}")
        return r.stdout.decode("utf-8", "replace")
    raise TowerError("inatteignable")


def q(path: str) -> str:
    """Littéral PowerShell entre apostrophes."""
    return "'" + path.replace("'", "''") + "'"


def in_sandbox(path: str) -> bool:
    p = path.replace("/", "\\")
    parts = p.split("\\")
    return p.lower().startswith(SANDBOX.lower() + "\\") and ".." not in parts


def _require_sandbox(path: str) -> None:
    if not in_sandbox(path):
        raise PermissionError(f"écriture hors du sandbox refusée : {path}")


def ping() -> bool:
    try:
        return ps("'ok'", timeout=20).strip() == "ok"
    except Exception:  # noqa: BLE001
        return False


def list_tree(root: str, exclude_dirs: list[str]) -> list[dict]:
    """Fichiers sous root (récursif) ; les dossiers exclus ne sont pas parcourus et sont
    renvoyés avec dir=True. Chaque entrée : path, size, dir."""
    ex = ",".join(q(d) for d in exclude_dirs)
    script = f"""$ex=@({ex})
function W($d) {{ Get-ChildItem -LiteralPath $d -Force | ForEach-Object {{
  if ($_.PSIsContainer) {{ if ($ex -contains $_.Name) {{ [pscustomobject]@{{p=$_.FullName;d=1;s=0}} }} else {{ W $_.FullName }} }}
  else {{ [pscustomobject]@{{p=$_.FullName;d=0;s=$_.Length}} }} }} }}
@(W {q(root)}) | ConvertTo-Json -Compress"""
    out = ps(script, timeout=180, retries=1).strip()
    if not out:
        return []
    data = json.loads(out)
    if isinstance(data, dict):
        data = [data]
    return [{"path": e["p"], "size": int(e["s"]), "dir": bool(e["d"])} for e in data]


def read_many(paths: list[str]) -> dict[str, bytes]:
    if not paths:
        return {}
    stdin = "\n".join(base64.b64encode(p.encode()).decode() for p in paths).encode()
    script = r"""$in=[Console]::In.ReadToEnd() -split "`n"
foreach ($l in $in) { $l=$l.Trim(); if (-not $l) { continue }
  $p=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($l))
  $b=[Convert]::ToBase64String([IO.File]::ReadAllBytes($p))
  [Console]::Out.Write($l + "`t" + $b + "`n") }"""
    out: dict[str, bytes] = {}
    for line in ps(script, stdin=stdin, timeout=40, retries=2).splitlines():
        if "\t" not in line:
            continue
        k, v = line.split("\t", 1)
        out[base64.b64decode(k).decode()] = base64.b64decode(v)
    missing = set(paths) - set(out)
    if missing:
        raise TowerError(f"{len(missing)} fichier(s) non lus")
    return out


def read_bytes(path: str) -> bytes:
    return read_many([path])[path]


def write_many(files: dict[str, bytes], batch_bytes: int = 300_000) -> int:
    """Écrit les fichiers (dossiers créés au besoin). Tout chemin hors sandbox => PermissionError,
    avant le moindre envoi."""
    for p in files:
        _require_sandbox(p)
    # Lignes « chemin<TAB>offset<TAB>taille totale<TAB>données » : chaque morceau s'écrit à sa
    # position (pas d'ajout en fin), donc un appel rejoué après un blocage ne duplique rien ; le
    # dernier morceau fixe la taille (tronque une ancienne version plus longue).
    script = r"""$in=[Console]::In.ReadToEnd() -split "`n"; $n=0
foreach ($l in $in) { $l=$l.TrimEnd([char]13); if (-not $l) { continue }
  $k,$o,$t,$v=$l -split "`t",4
  $p=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($k))
  $b=[Convert]::FromBase64String($v); $o=[long]$o; $t=[long]$t
  $dir=Split-Path -Parent $p; if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
  $f=[IO.File]::Open($p,[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::Write)
  [void]$f.Seek($o,[IO.SeekOrigin]::Begin); $f.Write($b,0,$b.Length)
  if ($o + $b.Length -ge $t) { $f.SetLength($t); $n++ }
  $f.Close() }
$n"""
    piece = 150_000
    lines: list[tuple[str, int]] = []
    for p, data in files.items():
        k = base64.b64encode(p.encode()).decode()
        for j in range(0, max(len(data), 1), piece):
            chunk = data[j:j + piece]
            lines.append((f"{k}\t{j}\t{len(data)}\t{base64.b64encode(chunk).decode()}", len(chunk)))
    written, batch, size = 0, [], 0
    for i, (line, n) in enumerate(lines):
        batch.append(line)
        size += n
        if size >= batch_bytes or i == len(lines) - 1:
            written += int(ps(script, stdin="\n".join(batch).encode(), timeout=30, retries=3).strip() or 0)
            batch, size = [], 0
    return written


def write_text(path: str, text: str) -> None:
    write_many({path: text.encode("utf-8")})


def exists(path: str) -> bool:
    return ps(f"Test-Path -LiteralPath {q(path)}", timeout=30, retries=2).strip() == "True"


def remove(path: str, recurse: bool = False) -> None:
    _require_sandbox(path)
    flag = " -Recurse" if recurse else ""
    ps(f"if (Test-Path -LiteralPath {q(path)}) {{ Remove-Item -LiteralPath {q(path)} -Force{flag} }}", timeout=60, retries=2)
