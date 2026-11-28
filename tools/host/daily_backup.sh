#!/bin/bash
# Backup quotidien des LXC sur volume dedie /mnt/backups (stockage Proxmox « backups »)
# Logs : /var/log/backup.log
#
# v3 (proposee le 2026-09-23) :
#  - PATH explicite : lance par le crontab de root (PATH /usr/bin:/bin), pct (/usr/sbin) etait
#    introuvable ; chaque CT etait declare « inexistant » et rien n'etait sauvegarde depuis le
#    2026-09-20, avec « 0 erreur(s) » au journal.
#  - Un CT absent compte comme une ERREUR (plus jamais de nuit silencieuse).
#  - CT 109 (bras-droit : memoire Hermes, state.db des initiatives, config) ajoute.
#  - Retention par nombre, geree par vzdump (--prune-backups), appliquee CT par CT et
#    seulement apres une sauvegarde reussie : si les sauvegardes s'arretent, les dernieres
#    archives restent. Archives dans /mnt/backups/dump (visibles dans l'interface Proxmox et
#    via l'API, donc restaurables en deux clics et controlables par une initiative).

set -uo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

# === Configuration ===
BACKUP_DIR="/mnt/backups"
STORAGE="backups"                      # stockage Proxmox pointant sur $BACKUP_DIR (dump/)
LXC_LIST=(100 101 102 103 104 105 106 107 109)
PRUNE_DEFAULT="keep-daily=7"            # meme empreinte qu'avant : 7 jours
declare -A PRUNE_CT=(
    [109]="keep-daily=7,keep-weekly=4,keep-monthly=3"   # etat non reconstructible, archive ~1-2 Go
)
LEGACY_RETENTION_DAYS=7                 # anciennes archives a la racine de $BACKUP_DIR
LOG_FILE="/var/log/backup.log"
MIN_FREE_GB=40

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG_FILE"
}

log "=================================="
log "=== Debut backup quotidien ==="

# 0. Garde-fou : sans ce test, un volume non monte fait ecrire sur /
if ! mountpoint -q "$BACKUP_DIR"; then
    log "ERREUR : $BACKUP_DIR n'est pas monte, backup ANNULE"
    exit 2
fi

# 1. Verif espace
AVAILABLE_GB=$(df -BG "$BACKUP_DIR" | awk 'NR==2 {gsub("G",""); print $4}')
log "Espace libre dans $BACKUP_DIR : ${AVAILABLE_GB} GB"
if [ "$AVAILABLE_GB" -lt "$MIN_FREE_GB" ]; then
    log "ERREUR : moins de ${MIN_FREE_GB} GB libres, backup ANNULE"
    exit 1
fi

# 2. Backup (mode snapshot = pas de downtime) + retention par CT apres succes
FAILED=0
for ct in "${LXC_LIST[@]}"; do
    if [ ! -f "/etc/pve/lxc/${ct}.conf" ]; then
        log "ERREUR : LXC ${ct} introuvable (/etc/pve/lxc/${ct}.conf absent)"
        FAILED=$((FAILED+1))
        continue
    fi
    prune="${PRUNE_CT[$ct]:-$PRUNE_DEFAULT}"
    log "--- Backup LXC ${ct} (retention : ${prune}) ---"
    if vzdump "$ct" \
        --compress zstd \
        --mode snapshot \
        --storage "$STORAGE" \
        --prune-backups "$prune" \
        >> "$LOG_FILE" 2>&1; then
        log "Backup LXC ${ct} : OK"
    else
        log "ERREUR backup LXC ${ct}"
        FAILED=$((FAILED+1))
    fi
done

# 3. Anciennes archives a la racine (avant v3) : purgees seulement si toute la nuit a reussi,
#    et seulement a la racine (-maxdepth 1) : dump/ est gere par vzdump.
if [ "$FAILED" -eq 0 ]; then
    log "--- Purge des anciennes archives racine > ${LEGACY_RETENTION_DAYS} jours ---"
    find "$BACKUP_DIR" -maxdepth 1 \
        \( -name "vzdump-lxc-*.tar.zst" -o -name "vzdump-lxc-*.log" \
           -o -name "vzdump-lxc-*.notes" -o -name "vzdump-lxc-*.sha256" \) \
        -mtime +${LEGACY_RETENTION_DAYS} -print -delete >> "$LOG_FILE" 2>&1
else
    log "Purge des anciennes archives racine SAUTEE (${FAILED} erreur(s) cette nuit)"
fi

# 4. Checksums : archives pas encore hachees ; empreintes orphelines retirees
cd "$BACKUP_DIR/dump" || exit 3
for f in vzdump-lxc-*.tar.zst; do
    [ -e "$f" ] || continue
    [ -e "${f}.sha256" ] && continue
    sha256sum "$f" > "${f}.sha256" && log "Checksum : ${f}.sha256"
done
for s in vzdump-lxc-*.tar.zst.sha256; do
    [ -e "$s" ] || continue
    [ -e "${s%.sha256}" ] || { rm -f "$s"; log "Empreinte orpheline retiree : $s"; }
done

# 5. Recapitulatif
log "--- Recapitulatif ---"
log "$(du -sh "$BACKUP_DIR" | cut -f1) utilises dans $BACKUP_DIR"
log "=== Fin backup (${FAILED} erreur(s)) ==="

exit $FAILED
