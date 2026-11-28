"""Test d'intégration (vrai homelab ; ignoré sans ses variables). Test 3 : simule que la tour est éteinte (Ollama injoignable).
On monkey-patch hermes_client.ollama_up pour retourner False, on exécute morning_brief.run(),
on vérifie qu'un message fallback est envoyé + partie déterministe des CT présente."""
import argparse

from initiatives.tests import _isolate  # noqa: F401  (base temporaire, avant tout le reste)
from initiatives import hermes_client, morning_brief, telegram
from initiatives.tests import _integration


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-send", action="store_true")
    args = ap.parse_args()
    _integration.exiger("PROXMOX_TOKEN_ID", "PROXMOX_TOKEN_SECRET")
    if not args.no_send:
        _integration.exiger("TELEGRAM_BOT_TOKEN")

    captured = []
    orig = telegram.send

    def _capture(text, **kw):
        captured.append(text)
        if args.no_send:
            print("[TG-MOCK]", text[:200].replace("\n", " | "))
            return True
        return orig(f"[TEST ollama-down] {text}", **kw)

    telegram.send = _capture
    hermes_client.ollama_up = lambda timeout=3.0: False  # mock

    r = morning_brief.run()
    print(f"status={r.status} reason={r.reason} dur={r.duration_s}s")

    if not captured:
        print("VERDICT : FAIL (aucun message Telegram capturé)")
        return 1

    msg = captured[0]
    print("---message capturé (extrait) ---")
    print(msg[:600])
    ok = ("Briefing" in msg and ("hors ligne" in msg.lower() or "impossible" in msg.lower())
          and "vmid" in msg.lower())
    print(f"\nVERDICT : {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
