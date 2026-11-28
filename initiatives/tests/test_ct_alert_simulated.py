"""Test 1 : simule un CT (glance, vmid 100) qui passe de running -> stopped -> running.
AUCUNE action réelle : on injecte une source déterministe via ct_alert.CT_PROVIDER.
Vérifie : alerte envoyée une seule fois par incident, message de retour à la normale, dédoublonnage."""
import argparse

from initiatives.tests import _isolate  # noqa: F401  (base temporaire, avant tout le reste)
from initiatives import ct_alert, models, telegram

FAKE_CT_RUNNING = {"vmid": 100, "name": "glance", "node": "serveur", "status": "running", "onboot": 1, "tags": ""}
FAKE_CT_STOPPED = dict(FAKE_CT_RUNNING, status="stopped")


def _wrap_send(prefix: str):
    """Wrappe telegram.send pour préfixer et logguer sans changer le comportement."""
    orig = telegram.send

    def _send(text, **kw):
        return orig(f"[TEST {prefix}] {text}", **kw)
    telegram.send = _send
    return orig


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-send", action="store_true", help="ne pas envoyer sur Telegram, tout logguer local")
    args = ap.parse_args()

    if args.no_send:
        telegram.send = lambda text, **kw: (print("[TG-MOCK]", text[:120].replace("\n", " | ")), True)[1]
    else:
        _wrap_send("ct_alert")

    models.init_db()

    # Pré-condition : DB dit "running" pour CT 100. On force cet état.
    models.upsert_ct_state(100, "glance", 1, "running")

    print("\n=== Etape 1 : injecte STOPPED, attend alerte ===")
    ct_alert.CT_PROVIDER = lambda: [FAKE_CT_STOPPED]
    r1 = ct_alert.run()
    print(f"  status={r1.status} reason={r1.reason} dur={r1.duration_s}s")

    print("\n=== Etape 2 : re-injecte STOPPED, dedup doit bloquer ===")
    r2 = ct_alert.run()
    print(f"  status={r2.status} reason={r2.reason} dur={r2.duration_s}s")

    print("\n=== Etape 3 : injecte RUNNING (recovery), doit fermer incident ===")
    ct_alert.CT_PROVIDER = lambda: [FAKE_CT_RUNNING]
    r3 = ct_alert.run()
    print(f"  status={r3.status} reason={r3.reason} dur={r3.duration_s}s")

    print("\n=== Etape 4 : re-injecte RUNNING, rien à faire ===")
    r4 = ct_alert.run()
    print(f"  status={r4.status} reason={r4.reason} dur={r4.duration_s}s")

    # Verdict : reason "alerts=1" à l'étape 1, "alerts=0" (dedup) à l'étape 2,
    # "recoveries=1" à l'étape 3, "recoveries=0" à l'étape 4.
    ok = ("alerts=1" in r1.reason and "alerts=0" in r2.reason
          and "recoveries=1" in r3.reason and "recoveries=0" in r4.reason)
    print(f"\nVERDICT : {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
