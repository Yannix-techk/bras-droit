"""Test : file de notifications et validations (base temporaire, Telegram simulé)."""
import time

from initiatives.tests import _isolate  # noqa: F401  (base temporaire, avant tout le reste)
from initiatives import models, notify, telegram

sent = []
telegram.send = lambda text, **kw: (sent.append(text), True)[1]


def check(label, cond):
    print(f"  {'OK ' if cond else 'KO '} {label}")
    return cond


def main():
    ok = True
    nid = notify.publish("test", "warn", "alerte de test")
    with models._conn() as c:
        row = c.execute("SELECT * FROM notifications WHERE id=?", (nid,)).fetchone()
    ok &= check("notification enregistrée non lue", row and row["read_at"] is None and row["level"] == "warn")
    ok &= check("envoyée aussi sur Telegram", sent[-1] == "alerte de test")

    telegram.send = lambda text, **kw: False  # Telegram en panne : la file garde la notification
    nid2 = notify.publish("test", "nimporte", "telegram en panne")
    with models._conn() as c:
        lvl = c.execute("SELECT level FROM notifications WHERE id=?", (nid2,)).fetchone()["level"]
    ok &= check("en file même si Telegram échoue ; niveau inconnu -> info", lvl == "info")

    aid = notify.request_approval("test", "Redémarrer le CT 104", "klipper ne répond plus", ttl_s=3600)
    ok &= check("validation en attente", notify.approval_status(aid) == "pending")
    aid_old = notify.request_approval("test", "Ancienne demande", "échue", ttl_s=-1)
    ok &= check("validation échue vue comme expirée", notify.approval_status(aid_old) == "expired")

    now = time.time()
    with models._conn() as c:
        c.execute("UPDATE notifications SET read_at=? WHERE id=?", (now - 31 * 86400, nid))
        c.execute("INSERT INTO notifications (created_at, level, source, content) VALUES (?,?,?,?)",
                  (now - 61 * 86400, "info", "test", "trop vieille"))
    r = notify.purge()
    print("  purge :", r.reason)
    with models._conn() as c:
        left = [x["content"] for x in c.execute("SELECT content FROM notifications ORDER BY id")]
        st = c.execute("SELECT status FROM approvals WHERE id=?", (aid_old,)).fetchone()["status"]
    ok &= check("purge : lue > 30 j et > 60 j supprimées, récente gardée", left == ["telegram en panne"])
    ok &= check("purge : validation échue marquée expired", st == "expired")
    ok &= check("purge : validation en cours intacte", notify.approval_status(aid) == "pending")

    print(f"\nVERDICT : {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
