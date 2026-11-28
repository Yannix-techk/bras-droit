#!/usr/bin/env python3
"""notifier(topic, titre, message, priorité[, lien]) -> ntfy (CT 110), jeton NTFY_TOKEN_HERMES lu dans ~/.env.

Usage : notifier.py <rappels|haxome|maison|systeme> "<titre>" "<message>" [1-5] [https://lien]
Le jeton n'est jamais affiché."""
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

TOPICS = {"rappels", "haxome", "maison", "systeme"}
ENV = Path("/home/agent/.env")


def env(key: str) -> str:
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            m = re.match(rf"^{key}=(.*)$", line.strip())
            if m:
                return m.group(1).strip().strip('"').strip("'")
    return ""


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__.strip())
        return 2
    topic, title, message = argv[0].strip().lower(), argv[1].strip(), argv[2].strip()
    prio = argv[3] if len(argv) > 3 else "3"
    link = argv[4] if len(argv) > 4 else ""
    if topic not in TOPICS:
        print(f"erreur : topic « {topic} » refusé (autorisés : {', '.join(sorted(TOPICS))})")
        return 2
    if not prio.isdigit() or not 1 <= int(prio) <= 5:
        print("erreur : priorité attendue entre 1 et 5")
        return 2
    if not title or not message:
        print("erreur : titre et message obligatoires")
        return 2
    if link and not link.startswith("https://"):
        print("erreur : le lien doit commencer par https://")
        return 2
    url, token = env("NTFY_URL"), env("NTFY_TOKEN_HERMES")
    if not url or not token:
        print("erreur : NTFY_URL ou NTFY_TOKEN_HERMES absent de /home/agent/.env")
        return 3
    payload = {"topic": topic, "title": title[:120], "message": message[:4000], "priority": int(prio)}
    if link:
        payload["click"] = link
    req = urllib.request.Request(url.rstrip("/"), data=json.dumps(payload).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            print(f"envoyé : {topic} id={json.loads(r.read()).get('id')}")
            return 0
    except urllib.error.HTTPError as e:
        print(f"erreur : ntfy a répondu HTTP {e.code}")
    except Exception as e:  # noqa: BLE001
        print(f"erreur : {type(e).__name__}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
