#!/usr/bin/env bash
# Automated encrypted PostgreSQL backup script for StoneCrusher ERP.
# Usage:
#   BACKUP_PASSPHRASE="..." POSTGRES_DB=... POSTGRES_USER=... PGPASSWORD=... ./scripts/backup_postgres.sh /path/to/backups
# Schedule off-host copy + integrity verification; test restores regularly (RPO <= 24h, RTO <= 4h target).

set -euo pipefail

BACKUP_DIR="${1:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
DB_HOST="${POSTGRES_HOST:-127.0.0.1}"
DB_PORT="${POSTGRES_PORT:-5432}"
DB_NAME="${POSTGRES_DB:?POSTGRES_DB is required}"
DB_USER="${POSTGRES_USER:?POSTGRES_USER is required}"
: "${BACKUP_PASSPHRASE:?BACKUP_PASSPHRASE is required for AES-256 encryption}"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/${DB_NAME}_${TIMESTAMP}.dump.gpg"
CHECKSUM_FILE="${OUT_FILE}.sha256"

echo "Starting encrypted backup of ${DB_NAME}..."
pg_dump --format=custom --no-owner --no-acl -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$DB_NAME" \
  | gpg --batch --yes --passphrase "$BACKUP_PASSPHRASE" --symmetric --cipher-algo AES256 -o "$OUT_FILE"

sha256sum "$OUT_FILE" > "$CHECKSUM_FILE"
chmod 600 "$OUT_FILE" "$CHECKSUM_FILE"

echo "Backup written: ${OUT_FILE}"
echo "Checksum written: ${CHECKSUM_FILE}"

# Prune backups older than retention window
find "$BACKUP_DIR" -type f \( -name "*.dump.gpg" -o -name "*.sha256" \) -mtime +"$RETENTION_DAYS" -delete
echo "Retention cleanup complete (kept last ${RETENTION_DAYS} days)."
