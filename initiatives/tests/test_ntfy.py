"""Test du canal ntfy : titre/corps/tags, priorité, lien vers l'UI, routage par source. Aucun envoi réel."""
import json

from initiatives.tests import _isolate  # noqa: F401
from initiatives import notify, settings, telegram
import importlib
import initiatives.ntfy as ntfy_mod

ntfy = importlib.reload(ntfy_mod)  # module réel (le _isolate l'a remplacé pour les autres tests)


class Resp:
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False


def main():
    sent, tg = [], []
    ntfy.urllib.request.urlopen = lambda req, timeout=0: (sent.append(req), Resp())[1]
    settings._cache = {"NTFY_URL": "http://ntfy.test", "NTFY_TOKEN_INITIATIVES": "tk_test",
                       "WEB_UI_URL": "https://interface.test/"}
    telegram.send = lambda text, **kw: (tg.append(text), True)[1]
    checks = []

    ok = ntfy.send("systeme", "⚠️ *CT arrêté* — `glance` (vmid 100)\nonboot=1 : à vérifier.", level="warn")
    p = json.loads(sent[-1].data)
    checks += [("envoi ok", ok),
               ("titre sans Markdown ni émoji", p["title"] == "CT arrêté — glance (vmid 100)" and p["tags"] == ["warning"]),
               ("corps", p["message"] == "onboot=1 : à vérifier." and p["priority"] == 4 and p["topic"] == "systeme"),
               ("jeton en Bearer", sent[-1].get_header("Authorization") == "Bearer tk_test")]

    notify.ntfy = ntfy
    notify.publish("ct_stopped_alert", "error", "🚨 Proxmox indisponible\ndétail")
    checks.append(("routage ct_stopped_alert -> ntfy systeme", json.loads(sent[-1].data)["topic"] == "systeme" and not tg))
    notify.publish("morning_brief", "info", "Brief\ntexte")
    checks.append(("brief -> Telegram", tg and tg[-1].startswith("Brief")))
    notify.request_approval("test", "Action X", "Détail")
    p = json.loads(sent[-1].data)
    checks.append(("validation -> ntfy rappels + lien UI", p["topic"] == "rappels" and p["click"] == ntfy.ui_url()
                   and p["actions"][0]["url"] == ntfy.ui_url()))

    def boom(req, timeout=0):
        raise OSError("down")
    ntfy.urllib.request.urlopen = boom
    n_tg = len(tg)
    notify.publish("backup_freshness", "warn", "⚠️ Sauvegarde trop ancienne\nCT 109")
    checks.append(("ntfy en panne -> repli Telegram", len(tg) == n_tg + 1))

    for name, ok in checks:
        print(f"  [{'OK' if ok else 'KO'}] {name}")
    ok = all(c for _, c in checks)
    print(f"\nVERDICT : {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
