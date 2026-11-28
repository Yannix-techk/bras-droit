# Phase 1 — CT 109 `bras-droit` (2026-09-21)

- LXC 109, Debian 12, non privilégié, nesting=1, onboot=1, 2 vCPU / 3 Go / 1 Go swap, rootfs 20 Go local-lvm.
- IP 192.168.50.20/24, gw 192.168.50.1, DNS 192.168.50.1.
- Base : git, curl, xz-utils, build-essential, python3 (système), Node v24.21.0 LTS (/usr/local, tarball vérifié SHA256), uv 0.12.17 (user agent), locale en_US.UTF-8.
- User `agent` (uid 1000), sans sudo, mot de passe verrouillé. root du CT accessible uniquement via `pct exec` depuis l'hôte (aucune clé SSH déposée dans le CT).
- CT 108 (ancien essai) : arrêté proprement, onboot=0, conservé.
