#!/bin/sh
# PostgreSQL backups for docker-compose.prod.yml (docs/operations/backup-restore.md).
#   backup.sh once   take one backup now
#   backup.sh loop   take one at BACKUP_HOUR_UTC every day, deleting ones older than
#                    BACKUP_RETENTION_DAYS
#   backup.sh check  exit 1 if the newest backup is older than BACKUP_MAX_AGE_HOURS
#                    (the container's health check, i.e. the backup monitor)
#
# Runs as the database owner/superuser: tenant tables force row-level security, and pg_dump
# refuses to dump them (instead of silently dumping nothing) for a role without BYPASSRLS.
set -eu

DIR="${BACKUP_DIR:-/backups}"
RETENTION="${BACKUP_RETENTION_DAYS:-14}"
MAX_AGE_H="${BACKUP_MAX_AGE_HOURS:-26}"
HOUR="${BACKUP_HOUR_UTC:-3}"

log() { printf '{"time":"%s","service":"backup","event":"%s"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1"; }

once() {
    mkdir -p "$DIR"
    stamp="$(date -u +%Y%m%dT%H%M%SZ)"
    tmp="$DIR/.cairn-$stamp.dump.partial"
    # Custom format: compressed, and pg_restore can restore single tables. Ownership and
    # grants are kept: the API role's table privileges come from migrations, and a restore
    # without them would leave the API unable to read anything.
    if pg_dump --format=custom --file="$tmp"; then
        pg_restore --list "$tmp" >/dev/null  # the archive is readable
        mv "$tmp" "$DIR/cairn-$stamp.dump"
        date -u +%s > "$DIR/last-success"
        log "backup_succeeded file=cairn-$stamp.dump bytes=$(wc -c < "$DIR/cairn-$stamp.dump")"
        find "$DIR" -name 'cairn-*.dump' -mtime +"$RETENTION" -delete
    else
        rm -f "$tmp"
        log "backup_failed"
        return 1
    fi
}

check() {
    [ -f "$DIR/last-success" ] || { echo "no successful backup yet"; exit 1; }
    age=$(( $(date -u +%s) - $(cat "$DIR/last-success") ))
    if [ "$age" -gt $(( MAX_AGE_H * 3600 )) ]; then
        echo "newest backup is $(( age / 3600 ))h old (limit ${MAX_AGE_H}h)"
        exit 1
    fi
    echo "newest backup is $(( age / 60 )) minutes old"
}

case "${1:-once}" in
    once) once ;;
    check) check ;;
    loop)
        # A first backup at start, so the monitor has a baseline after deployment.
        [ -f "$DIR/last-success" ] || once || true
        while :; do
            if [ "$(date -u +%H)" -eq "$HOUR" ] && [ "$(cat "$DIR/last-day" 2>/dev/null)" != "$(date -u +%F)" ]; then
                once && date -u +%F > "$DIR/last-day" || true
            fi
            sleep 300
        done
        ;;
    *) echo "usage: $0 once|loop|check" >&2; exit 2 ;;
esac
