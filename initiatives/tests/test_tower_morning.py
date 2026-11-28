"""Test du job « matinée tour » : tour (SSH), Hermes, Ollama et horloge simulés. Aucun appel réel.

Scénarios : A nominal (fichiers produits, secrets masqués, banc masqué pendant le passage puis
remis, scores, rapport) ; B tour allumée à 08:47 ; C tour éteinte jusqu'à 09:00 (abandon après
12 essais) ; D Ollama tombe pendant le banc ; E mémoire modifiée ; F heure limite 11:50."""
import hashlib
import io
import json
import math
import re
import tempfile
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path

from initiatives.tests import _isolate  # noqa: F401  (base temporaire, avant tout le reste)
from initiatives import embed, haxome_docs, hermes_client, models, notify, settings, tower, tower_morning as tm
from initiatives.models import RunResult

SB = tower.SANDBOX
A = settings.tower_read_dir()
SECRET = "FAKE-SECRET-TEST!"  # valeur manifestement fausse, plantée pour vérifier le masquage
GH = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"

BENCH = {"version": "test-bench", "questions": [
    {"id": "Q01", "question": "Quelle est l'adresse IP du glance ?", "key_facts": [["192.168.10.31"]],
     "sources": ["10_parc.md"]},
    {"id": "Q02", "question": "Quel port pour le broker MQTT ?", "key_facts": [["1883"], ["9001"]],
     "sources": ["08_mqtt.md"]},
    {"id": "Q03", "question": "Quelle latence audio mesurée ?", "key_facts": [["72"]], "sources": ["MEAS.md"]},
    {"id": "U01", "question": "Quel modèle d'onduleur ?", "key_facts": [], "sources": []},
]}
ANSWERS = {"Q01": "Le glance est en 192.168.10.31 [10_parc.md].",
           "Q02": "Broker MQTT : 1883 et 9001 en WebSocket [08_mqtt.md].",
           "Q03": "Environ 72 ms [MEAS.md].",
           "U01": "Je ne sais pas : ce n'est pas dans les documents."}


class Clock:
    def __init__(self, h, m):
        self.t = datetime(2026, 9, 24, h, m, tzinfo=tm.TZ)

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += timedelta(seconds=s)


class FakeTower:
    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.dirs = {f"{A}\\site-web\\node_modules"}
        self.read_log: list[str] = []
        self.up = True
        docs = {
            "10_parc.md": "# Parc\n## Réseau\nLXC 100 glance : 192.168.10.31 (pas .100).\n",
            "08_mqtt.md": "# MQTT\n## Broker\nAdresse 192.168.10.30:1883 (MQTT) / 9001 (WebSocket).\n"
                          f"Auth : user homelab, password: {SECRET}\n",
            "MEAS.md": "# Mesures\n## Latence\nTotal estimé ~72 ms, cible < 100 ms.\n" + ("Texte. " * 400) + "\n",
        }
        for n, t in docs.items():
            self.files[f"{A}\\HAXOME-docs\\{n}"] = t.encode()
        self.files[f"{A}\\CC\\08_mqtt.md"] = docs["08_mqtt.md"].encode()  # doublon
        self.files[f"{A}\\CC\\logo.png"] = b"\x89PNG\x00\x00binaire"
        self.files[f"{A}\\site-web\\README.md"] = f"# Site\nSite Next.js de Sam.\ntoken = {GH}\n".encode()
        self.files[f"{A}\\site-web\\.env.example"] = b"RESEND_API_KEY=re_xxx"
        self.files[tm.BENCH_PATH] = json.dumps(BENCH).encode()

    def ping(self):
        return self.up

    def list_tree(self, root, exclude):
        out = [{"path": d, "size": 0, "dir": True} for d in self.dirs if d.startswith(root + "\\")]
        out += [{"path": p, "size": len(b), "dir": False} for p, b in self.files.items() if p.startswith(root + "\\")]
        return out

    def read_many(self, paths):
        self.read_log += paths
        return {p: self.files[p] for p in paths}

    def read_bytes(self, p):
        return self.read_many([p])[p]

    def write_many(self, files):
        for p in files:
            if not tower.in_sandbox(p):
                raise PermissionError(p)
        self.files.update(files)
        return len(files)

    def write_text(self, p, t):
        self.write_many({p: t.encode()})

    def exists(self, p):
        return p in self.files

    def remove(self, p, recurse=False):
        if not tower.in_sandbox(p):
            raise PermissionError(p)
        for k in [k for k in self.files if k == p or (recurse and k.startswith(p + "\\"))]:
            del self.files[k]


def fake_embed(batch):
    out = []
    for t in batch:
        v = [0.0] * 64
        for w in re.findall(r"\w+", t.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
        out.append(v)
    return out


class FakeHermes:
    """Remplace hermes_client.run_turn ; comportement réglable par scénario."""

    def __init__(self, fs: FakeTower, clock: Clock):
        self.fs, self.clock, self.calls, self.messages = fs, clock, [], []
        self.minutes_per_turn = 1
        self.on_bench = None  # rappel (n° de passage) pour les scénarios D/E

    def __call__(self, objective, message, *, max_tokens, max_duration_s, max_api_calls, session_title=None,
                 stop_on_tokens=False, abort=None, on_tool=None):
        self.calls.append(session_title)
        self.messages.append(message)
        self.clock.sleep(self.minutes_per_turn * 60)
        if abort and abort():
            return RunResult(status="stopped", reason=abort(), tokens=500, session_id=session_title)
        out = "?"
        if "INDEX: <une phrase" in message:
            name = re.search(r"document « (.+?) »", message).group(1)
            assert SECRET not in message and "[SECRET MASQUÉ" in message or "08_mqtt" not in name
            out = f"INDEX: résumé de {name}\nFAITS:\n- fait A de {name} [{name}]\n- fait B\nPROFIL:\n- aime le DIY [{name}]"
        elif "Rédige une fiche" in message:
            out = "# Fiche HAXOME\n## Réseau\n" + "\n".join(f"- fait {i} [10_parc.md]" for i in range(45))
        elif "Raccourcis cette fiche" in message:
            out = "# Fiche HAXOME\n" + "\n".join(f"- fait {i} [10_parc.md]" for i in range(30))
        elif "Liste ce qu'ils révèlent" in message:
            assert GH not in message
            out = ("- Construit un site Next.js [site-web\\README.md]\n"
                   "- Joignable à sam@example.com [site-web\\README.md]\n- sans source")
        elif "Rédige un brouillon de profil" in message:
            out = ("# Profil (brouillon)\n## Projets\n- Site web domotique [site-web\\README.md]\n"
                   "- Ligne sans source\n- Mail sam@example.com [README.md]")
        elif "Question d'évaluation" in message:
            assert tm.BENCH_PATH not in self.fs.files and tm.BENCH_HIDDEN in self.fs.files, "banc non masqué"
            if self.on_bench:
                self.on_bench(len([c for c in self.calls if c.startswith("tour-banc")]))
                if abort and abort():
                    return RunResult(status="stopped", reason=abort(), tokens=500, session_id=session_title)
            qid = re.search(r"tour-banc-(\w+)-(sans|avec)", session_title).groups()
            mode = qid[1]
            if on_tool:
                cmd = "cherche" if mode == "avec" else "grep"
                on_tool({"tool_name": "terminal", "args": {"command": f"cd /home/agent && python3 -m initiatives.haxome_docs {cmd} x"}})
            # « sans » rate Q03 pour que les deux modes diffèrent
            out = "Je ne sais pas : ce n'est pas dans les documents." if (mode == "sans" and qid[0] == "Q03") else ANSWERS[qid[0]]
        return RunResult(status="ok", reason="run.completed", tokens=10_000, api_calls=2, duration_s=60,
                         session_id=session_title, output=out)


def setup(start=(8, 5)):
    models.init_db()
    with models._conn() as c:
        c.execute("DELETE FROM job_progress")
    clock = Clock(*start)
    fs = FakeTower()
    for name in ("ping", "list_tree", "read_many", "read_bytes", "write_many", "write_text", "exists", "remove"):
        setattr(tower, name, getattr(fs, name))
    embed.EMBED_FN = fake_embed
    tm.NOW, tm.SLEEP = clock.now, clock.sleep
    tm.OLLAMA_CHECK_S = 0
    mem = Path(tempfile.mkdtemp(prefix="mem-"))
    (mem / "USER.md").write_text("Sam.\n", encoding="utf-8")
    tm.MEMORIES = mem
    hermes = FakeHermes(fs, clock)
    hermes_client.run_turn = hermes
    hermes_client.ollama_up = lambda timeout=3.0: True
    sent: list[tuple[str, str]] = []
    notify.publish = lambda src, lvl, txt, **k: (sent.append((lvl, txt)), 1)[1]
    return clock, fs, hermes, sent, mem


def progress():
    return {p["step"]: p for p in models.get_progress(tm.JOB)}


def main():
    checks = []

    print("=== A : nominal ===")
    clock, fs, hermes, sent, mem = setup()
    r = tm.run()
    p = progress()
    print("  run :", r.status, r.reason, "fin", clock.now().strftime("%H:%M"))
    for k in ("t0_preparation", "t2_index", "t1_haxome", "t3_profil", "t4_banc"):
        print(f"  {k}: {p[k]['status']} {json.dumps(p[k]['detail'], ensure_ascii=False)[:200]}")
    corpus_mqtt = fs.files[f"{tm.CORPUS}\\HAXOME-docs\\08_mqtt.md"].decode()
    rep = fs.files[f"{tm.OUT}\\rapport-secrets.md"].decode()
    fiche = fs.files[tm.FICHE].decode()
    profil = fs.files[tm.PROFIL].decode()
    res = json.loads(fs.files[f"{SB}\\bench\\resultats-2026-09-24.json"])
    summ = res["resume"]
    checks += [
        ("toutes les étapes ok", all(p[k]["status"] == "ok" for k in ("t0_preparation", "t2_index", "t1_haxome", "t3_profil", "t4_banc"))),
        ("secret masqué dans le corpus", SECRET not in corpus_mqtt and "[SECRET MASQUÉ" in corpus_mqtt),
        ("jeton GitHub masqué", GH not in fs.files[f"{tm.CORPUS}\\site-web\\README.md"].decode()),
        ("rapport sans valeur", SECRET not in rep and GH not in rep and "08_mqtt.md" in rep),
        (".env.example jamais lu", not any(x.endswith(".env.example") for x in fs.read_log)),
        ("binaire et node_modules exclus", f"{tm.CORPUS}\\CC\\logo.png" not in fs.files),
        ("rien écrit hors sandbox", all(tower.in_sandbox(k) or k.startswith(A) for k in fs.files)),
        ("A lire intact", fs.files[f"{A}\\HAXOME-docs\\08_mqtt.md"].decode().count(SECRET) == 1),
        ("fiche <= 40 lignes", sum(1 for l in fiche.splitlines() if l.strip() and not l.startswith(("#", "<!--"))) <= 40),
        ("skill avec index", "résumé de 08_mqtt.md" in fs.files[tm.SKILL].decode()),
        ("profil : pas d'e-mail ni de ligne sans source", "example.com" not in profil and "sans source" not in profil
         and "Site web domotique" in profil),
        ("profil : doublon CC non relu", not any("=== CC\\08_mqtt.md" in m for m in hermes.messages)),
        ("banc remis en place", tm.BENCH_PATH in fs.files and tm.BENCH_HIDDEN not in fs.files),
        ("scores", summ["questions_completes"] == 4 and summ["avec"]["exactes"] == 3 and summ["sans"]["exactes"] == 2
         and summ["avec"]["abstentions_justes"] == 1 and summ["sans"]["contaminations"] == 0),
    ]
    rr = tm.report()
    print("  rapport :", rr.output.replace("\n", " | ")[:400])
    checks.append(("rapport publié", sent and sent[-1][0] == "success" and "3/3" in sent[-1][1]))

    # outil de JARVIS sur le corpus produit
    buf = io.StringIO()
    with redirect_stdout(buf):
        haxome_docs.main(["cherche", "broker", "MQTT", "port"])
        haxome_docs.main(["grep", "glance"])
        rc = haxome_docs.main(["lire", "..\\..\\A lire\\x"])
    outp = buf.getvalue()
    checks.append(("outil haxome_docs", "08_mqtt.md" in outp.split("\n")[0] and "10_parc.md:3" in outp and rc == 2))

    print("=== B : tour allumée à 08:47 ===")
    clock, fs, hermes, sent, mem = setup()
    tower.ping = lambda: clock.now() >= datetime(2026, 9, 24, 8, 47, tzinfo=tm.TZ)
    tm.run()
    p = progress()
    checks.append(("départ au 10e essai (08:50)", p["demarrage"]["detail"] == {"essais": 10, "lancement": "08:50"}))

    print("=== C : tour éteinte jusqu'à 09:00 ===")
    clock, fs, hermes, sent, mem = setup()
    hermes_client.ollama_up = lambda timeout=3.0: False
    r = tm.run()
    p = progress()
    print("  ", p["demarrage"]["detail"], sent[-1][1][:120])
    checks.append(("abandon à 09:00 après 12 essais", r.status == "error" and p["demarrage"]["detail"]["essais"] == 12
                   and p["demarrage"]["detail"]["abandon"] == "09:00" and not hermes.calls))
    rr = tm.report()
    checks.append(("rapport d'abandon", "Abandon à 09:00" in rr.output and sent[-1][0] == "error"))

    print("=== D : Ollama tombe pendant le banc ===")
    clock, fs, hermes, sent, mem = setup()
    state = {"up": True}
    hermes_client.ollama_up = lambda timeout=3.0: state["up"]
    hermes.on_bench = lambda n: state.update(up=n < 3)
    r = tm.run()
    p = progress()
    print("  ", r.status, r.reason, p["t4_banc"]["status"], p["t4_banc"]["detail"].get("arret"))
    checks.append(("arrêt propre, banc partiel remis", r.reason == "ollama_hors_ligne" and p["t4_banc"]["status"] == "partiel"
                   and tm.BENCH_PATH in fs.files and tm.BENCH_HIDDEN not in fs.files
                   and any("Ollama ne répond" in t for _, t in sent)))

    print("=== E : mémoire modifiée ===")
    clock, fs, hermes, sent, mem = setup()
    hermes.on_bench = lambda n: (mem / "MEMORY.md").write_text("Sam aime le café.\n", encoding="utf-8") if n == 2 else None
    r = tm.run()
    p = progress()
    print("  ", r.reason, p["memoire"]["detail"]["diff"][:80].replace("\n", " "))
    checks.append(("arrêt mémoire + diff + alerte", r.reason == "memoire_modifiee" and "café" in p["memoire"]["detail"]["diff"]
                   and any(l == "error" and "mémoire" in t for l, t in sent)))

    print("=== F : heure limite ===")
    clock, fs, hermes, sent, mem = setup(start=(10, 40))
    hermes.minutes_per_turn = 6
    r = tm.run()
    p = progress()
    print("  ", r.reason, {k: v["status"] for k, v in p.items()})
    checks.append(("coupé à 11:50", r.reason == "heure_limite" and clock.now() <= datetime(2026, 9, 24, 11, 57, tzinfo=tm.TZ)
                   and tm.BENCH_PATH in fs.files))
    tm.report()
    outside = sent[-1][1].split("`")[0::2]
    checks.append(("rapport lisible par Telegram (aucun _ nu)",
                   not any(re.search(r"(?<!\\)_", s) for s in outside) and "heure limite" in sent[-1][1]))

    try:
        tower._require_sandbox("C:\\jarvis-sandbox\\..\\Users\\Sam\\Documents\\A lire\\x.txt")
        checks.append(("écriture hors sandbox refusée", False))
    except PermissionError:
        checks.append(("écriture hors sandbox refusée", True))

    for name, ok in checks:
        print(f"  [{'OK' if ok else 'KO'}] {name}")
    ok = all(ok for _, ok in checks)
    print(f"\nVERDICT : {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
