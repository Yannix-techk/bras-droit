"""Test : alerte « sauvegarde trop ancienne », sources injectées (aucun appel Proxmox ni Telegram).
Scénario : CT 100 à jour, CT 109 vieux de 40 h avec un échec depuis, CT 108 onboot=0 ignoré ;
dédoublonnage ; retour à la normale ; historique illisible 3 fois => une seule alerte."""
from initiatives.tests import _isolate  # noqa: F401  (base temporaire, avant tout le reste)
from initiatives import backup_freshness as bf, models, telegram

H = 3600
NOW = 2_000_000_000.0
sent: list[str] = []
telegram.send = lambda text, **kw: (sent.append(text), True)[1]

CTS = [
    {"vmid": 100, "name": "glance", "node": "serveur", "onboot": 1},
    {"vmid": 108, "name": "jarvis", "node": "serveur", "onboot": 0},
    {"vmid": 109, "name": "bras-droit", "node": "serveur", "onboot": 1},
]


def task(vmid, end_h_ago, status="OK"):
    return {"id": str(vmid), "starttime": NOW - end_h_ago * H - 60, "endtime": NOW - end_h_ago * H,
            "status": status}


def run(tasks):
    bf.TASK_PROVIDER = lambda node, since: tasks
    r = bf.run()
    print(f"  status={r.status} reason={r.reason} output={r.output}")
    return r


def main():
    bf.NOW = lambda: NOW
    bf.CT_PROVIDER = lambda: CTS
    checks = []

    print("=== 1 : 109 à 40 h + échec ensuite, 108 onboot=0 sans archive ===")
    r = run([task(100, 5), task(109, 40), task(109, 16, "unable to create temporary directory"),
             {"id": "", "endtime": NOW - H, "status": "OK"}, {"id": "100", "status": None}])
    checks += [("alerte 109 seule", "new_alerts=1" in r.reason and "fresh=1" in r.reason),
               ("message", len(sent) == 1 and "bras-droit" in sent[0] and "glance" not in sent[0]
                and "jarvis" not in sent[0] and "échec" in sent[0])]

    print("=== 2 : même état, dédoublonnage ===")
    r = run([task(100, 6), task(109, 41)])
    checks.append(("pas de doublon", "new_alerts=0" in r.reason and len(sent) == 1))

    print("=== 3 : 109 sauvegardé ===")
    r = run([task(100, 6), task(109, 1, "WARNINGS: 1")])
    checks.append(("retour à la normale", "recoveries=1" in r.reason and len(sent) == 2
                   and "à jour" in sent[1]))

    print("=== 4 : aucune tâche pour 100 ===")
    r = run([task(109, 1)])
    checks.append(("aucune sauvegarde", "new_alerts=1" in r.reason and "aucune réussie" in sent[-1]))

    print("=== 5 : historique illisible x3 puis x1 ===")
    def boom(node, since):
        raise TimeoutError("timed out")
    bf.TASK_PROVIDER = boom
    n0 = len(sent)
    for _ in range(4):
        r = bf.run()
        models.record_run(bf.SOURCE, NOW, r)
    checks.append(("une alerte après 3 erreurs", len(sent) == n0 + 1 and "impossible" in sent[-1]))
    run([task(100, 1), task(109, 1)])
    checks.append(("récupération", "rétabli" in sent[-2] and "à jour" in sent[-1]))

    for name, ok in checks:
        print(f"  [{'OK' if ok else 'KO'}] {name}")
    ok = all(ok for _, ok in checks)
    print(f"\nVERDICT : {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
