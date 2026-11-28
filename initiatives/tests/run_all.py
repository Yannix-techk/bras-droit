"""Lance tous les tests des initiatives et résume : python3 -m initiatives.tests.run_all
Les tests d'intégration sans leurs variables sont comptés « ignorés ». Code de sortie 1 au moindre échec."""
import os
import re
import subprocess
import sys
from pathlib import Path

TESTS = sorted(p.stem for p in Path(__file__).parent.glob("test_*.py"))


def main() -> int:
    bilan = {}
    for t in TESTS:
        r = subprocess.run([sys.executable, "-m", f"initiatives.tests.{t}", "--no-send"] if t.startswith("test_morning_brief")
                           else [sys.executable, "-m", f"initiatives.tests.{t}"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})  # Windows : sortie en UTF-8
        m = re.search(r"VERDICT : (\S+)", r.stdout)
        verdict = m.group(1) if m else "FAIL"
        if r.returncode != 0:
            verdict = "FAIL"
        bilan[t] = verdict
        print(f"{verdict:<15} {t}")
    echecs = [t for t, v in bilan.items() if v == "FAIL"]
    print(f"\n{len(bilan)} tests : {sum(v.startswith('PASS') for v in bilan.values())} réussis, "
          f"{sum(v == 'SKIP' for v in bilan.values())} ignorés, {len(echecs)} en échec")
    return 1 if echecs else 0


if __name__ == "__main__":
    raise SystemExit(main())
