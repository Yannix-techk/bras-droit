"""SQLite: journalisation des runs et état déterministe (CT + alertes)."""
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Optional

DB_PATH = Path(__file__).parent / "state.db"
MAX_AUTONOMY = 1  # plafond dur, indépendant du config.yaml


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    initiative TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    status TEXT,             -- ok | refused | over_budget | stopped | error
    reason TEXT,
    tokens INTEGER DEFAULT 0,
    api_calls INTEGER DEFAULT 0,
    duration_s REAL DEFAULT 0,
    session_id TEXT,
    output TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_initiative ON runs(initiative, started_at DESC);

CREATE TABLE IF NOT EXISTS ct_state (
    vmid INTEGER PRIMARY KEY,
    name TEXT,
    onboot INTEGER DEFAULT 0,
    status TEXT,
    updated_at REAL
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vmid INTEGER,
    incident_id TEXT UNIQUE,   -- <vmid>:<epoch_of_first_stopped_seen>
    opened_at REAL,
    closed_at REAL
);

-- File de notifications lue par l'UI web (bras-droit-web) : persiste si l'UI est fermée
-- ou le bridge arrêté ; l'UI rattrape les non-lues à la connexion.
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL NOT NULL,
    level TEXT NOT NULL,       -- info | success | warn | error
    source TEXT NOT NULL,      -- nom de l'initiative
    content TEXT NOT NULL,     -- markdown court
    read_at REAL               -- NULL = non lue
);
CREATE INDEX IF NOT EXISTS idx_notif_unread ON notifications(read_at, id);

-- Demandes de validation (actions au-delà de l'autonomie autorisée).
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL NOT NULL,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | rejected | expired
    expires_at REAL,
    decided_at REAL,
    decided_via TEXT                          -- web | telegram
);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status, id);

-- Incidents « sauvegarde trop ancienne » (initiative backup_freshness), un par CT.
-- vmid = -1 : l'historique des tâches Proxmox est illisible.
CREATE TABLE IF NOT EXISTS backup_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vmid INTEGER NOT NULL,
    opened_at REAL NOT NULL,
    closed_at REAL
);

-- Avancement des jobs longs (matinée tour) : lu par le rapport, même si le job a planté.
CREATE TABLE IF NOT EXISTS job_progress (
    job TEXT NOT NULL,
    step TEXT NOT NULL,
    status TEXT NOT NULL,      -- en_cours | ok | partiel | echec | non_fait
    detail TEXT,               -- JSON
    started_at REAL,
    updated_at REAL,
    PRIMARY KEY (job, step)
);
"""


@dataclass
class Initiative:
    name: str
    handler: str
    trigger: dict = field(default_factory=dict)
    autonomy: int = 0
    max_cost: dict = field(default_factory=dict)
    objective: str = ""
    state: str = "enabled"

    def capped_autonomy(self) -> int:
        return min(self.autonomy, MAX_AUTONOMY)


@dataclass
class RunResult:
    status: str
    reason: str = ""
    tokens: int = 0
    api_calls: int = 0
    duration_s: float = 0.0
    session_id: Optional[str] = None
    output: str = ""


@contextmanager
def _conn() -> Iterator[sqlite3.Connection]:
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _conn() as c:
        c.executescript(SCHEMA)


def record_run(initiative: str, started_at: float, r: RunResult) -> int:
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO runs (initiative, started_at, ended_at, status, reason, tokens, api_calls, duration_s, session_id, output) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (initiative, started_at, time.time(), r.status, r.reason[:2000], r.tokens, r.api_calls, r.duration_s,
             r.session_id, (r.output or "")[:8000]))
        return int(cur.lastrowid)


def upsert_ct_state(vmid: int, name: str, onboot: int, status: str) -> Optional[str]:
    """Enregistre l'état d'un CT et retourne la transition observée (running->stopped, stopped->running) ou None."""
    now = time.time()
    with _conn() as c:
        prev = c.execute("SELECT status FROM ct_state WHERE vmid=?", (vmid,)).fetchone()
        prev_status = prev["status"] if prev else None
        c.execute("INSERT OR REPLACE INTO ct_state (vmid, name, onboot, status, updated_at) VALUES (?, ?, ?, ?, ?)",
                  (vmid, name, onboot, status, now))
        if prev_status and prev_status != status:
            return f"{prev_status}->{status}"
        return None


def open_incident(vmid: int) -> Optional[str]:
    """Crée un incident si aucun n'est ouvert pour ce vmid. Retourne l'incident_id ; None si un incident est déjà ouvert."""
    incident_id = f"{vmid}:{int(time.time())}"
    with _conn() as c:
        opened = c.execute("SELECT incident_id FROM alerts WHERE vmid=? AND closed_at IS NULL", (vmid,)).fetchone()
        if opened:
            return None
        c.execute("INSERT INTO alerts (vmid, incident_id, opened_at) VALUES (?, ?, ?)",
                  (vmid, incident_id, time.time()))
        return incident_id


def set_progress(job: str, step: str, status: str, detail: dict | None = None) -> None:
    import json
    now = time.time()
    with _conn() as c:
        row = c.execute("SELECT started_at, status FROM job_progress WHERE job=? AND step=?", (job, step)).fetchone()
        # Début conservé pendant l'étape (mises à jour « en_cours » successives) ; remis à zéro si
        # l'étape redémarre après un état final.
        started = row["started_at"] if row and (status != "en_cours" or row["status"] == "en_cours") else now
        c.execute("INSERT OR REPLACE INTO job_progress (job, step, status, detail, started_at, updated_at) "
                  "VALUES (?, ?, ?, ?, ?, ?)",
                  (job, step, status, json.dumps(detail or {}, ensure_ascii=False), started, now))


def get_progress(job: str) -> list[dict]:
    import json
    with _conn() as c:
        rows = c.execute("SELECT step, status, detail, started_at, updated_at FROM job_progress "
                         "WHERE job=? ORDER BY started_at, step", (job,)).fetchall()
    return [{"step": r["step"], "status": r["status"], "detail": json.loads(r["detail"] or "{}"),
             "started_at": r["started_at"], "updated_at": r["updated_at"]} for r in rows]


def open_backup_incident(vmid: int) -> bool:
    """Ouvre un incident « sauvegarde trop ancienne » ; False si un incident est déjà ouvert."""
    with _conn() as c:
        if c.execute("SELECT 1 FROM backup_alerts WHERE vmid=? AND closed_at IS NULL", (vmid,)).fetchone():
            return False
        c.execute("INSERT INTO backup_alerts (vmid, opened_at) VALUES (?, ?)", (vmid, time.time()))
        return True


def close_backup_incident(vmid: int) -> bool:
    """Ferme l'incident ouvert de ce vmid ; False s'il n'y en avait pas."""
    with _conn() as c:
        cur = c.execute("UPDATE backup_alerts SET closed_at=? WHERE vmid=? AND closed_at IS NULL",
                        (time.time(), vmid))
        return cur.rowcount > 0


def close_incident(vmid: int) -> Optional[str]:
    """Ferme le dernier incident ouvert pour ce vmid. Retourne l'incident_id fermé, ou None."""
    with _conn() as c:
        row = c.execute("SELECT id, incident_id FROM alerts WHERE vmid=? AND closed_at IS NULL ORDER BY id DESC LIMIT 1",
                        (vmid,)).fetchone()
        if not row:
            return None
        c.execute("UPDATE alerts SET closed_at=? WHERE id=?", (time.time(), row["id"]))
        return row["incident_id"]
