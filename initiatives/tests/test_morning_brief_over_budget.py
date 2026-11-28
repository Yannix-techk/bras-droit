"""Test d'intégration (vrai homelab ; ignoré sans ses variables). Test 2 : simule un dépassement de budget sur le briefing.
On appelle directement hermes_client.run_turn avec max_api_calls=1 et un prompt
qui pousse le LLM à faire plusieurs appels (recherche web + skill). Verdict = status='stopped'."""
import argparse

from initiatives.tests import _isolate  # noqa: F401  (base temporaire, avant tout le reste)
from initiatives import hermes_client, telegram
from initiatives.tests import _integration


LONG_PROMPT = """Fais deux tâches à la suite, en français :

1. Recherche web : 'nouveautés Proxmox VE 9.1' avec l'outil web_search, cite 2 URLs.
2. Puis appelle ton skill homelab-inventory pour compter mes CT.

Utilise autant d'appels que tu veux."""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-send", action="store_true")
    args = ap.parse_args()
    _integration.exiger("API_SERVER_KEY")

    if args.no_send:
        telegram.send = lambda text, **kw: (print("[TG-MOCK]", text[:200].replace("\n", " | ")), True)[1]

    r = hermes_client.run_turn(
        objective="test dépassement budget",
        message=LONG_PROMPT,
        max_tokens=1_000_000,       # tokens : non contraint (on veut voir la coupe par api_calls)
        max_duration_s=300,
        max_api_calls=1,             # PRIORITAIRE : force un stop dès le 2e appel
        session_title="over-budget-test",
    )
    print(f"status={r.status} reason={r.reason} tokens={r.tokens} api={r.api_calls} dur={r.duration_s}s")
    print(f"session={r.session_id}")
    if r.output:
        print("---output---")
        print(r.output[:500])
    # Verdict : soit 'stopped' avec reason 'api_calls>1', soit 'ok' si le LLM a répondu en 1 appel.
    # On accepte les deux, mais le premier prouve le garde-fou.
    if r.status == "stopped" and "api_calls" in r.reason:
        print("\nVERDICT : PASS (garde-fou déclenché)")
        return 0
    elif r.status == "ok" and r.api_calls <= 1:
        print("\nVERDICT : PASS-marginal (LLM a fini en <=1 appel, garde-fou non testé)")
        return 0
    else:
        print("\nVERDICT : FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
