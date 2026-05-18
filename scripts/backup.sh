#!/usr/bin/env bash
# Daily pg_dump backup for ДипломатAI.
# Run inside the docker container or from a host with pg_dump access.
# Stores compressed dumps in ./backups/, keeps last 7 files.
#
# Usage (cron example, daily at 03:00):
#   0 3 * * * /app/scripts/backup.sh >> /var/log/backup.log 2>&1

set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
DB_URL="${DATABASE_URL:-postgresql://diplomat:diplomat@localhost:5432/diplomat_ai}"
KEEP_DAYS="${KEEP_DAYS:-7}"

mkdir -p "$BACKUP_DIR"

TIMESTAMP=$(date -u +"%Y%m%d_%H%M%S")
FILE="$BACKUP_DIR/diplomat_ai_${TIMESTAMP}.sql.gz"

echo "[backup] starting dump → $FILE"
pg_dump "$DB_URL" | gzip > "$FILE"
echo "[backup] done: $(du -sh "$FILE" | cut -f1)"

# Rotate: delete dumps older than KEEP_DAYS days
find "$BACKUP_DIR" -name "diplomat_ai_*.sql.gz" -mtime +"$KEEP_DAYS" -delete
echo "[backup] rotated files older than ${KEEP_DAYS} days"
