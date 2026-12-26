#!/usr/bin/env bash
# Verified PostgreSQL restore script for StoneCrusher ERP.
# NEVER run against a live production database without explicit approval and a fresh safety backup.
# Usage:
#   BACKUP_PASSPHRASE="..." TARGET_DB=restore_test POSTGRES_USER=... PGPASSWORD=... ./scripts/restore_postgres.sh backup.dump.gpg

set -euo pipefail

BACKUP_FILE="${1:?Path to .dump.gpg backup file is required}"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
DB_HOST="${POSTGRES_HOST:-127.0.0.1}"
DB_PORT="${POSTGRES_PORT:-5432}"
TARGET_DB="${TARGET_DB:?TARGET_DB is required}"
DB_USER="${POSTGRES_USER:?POSTGRES_USER is required}"
: "${BACKUP_PASSPHRASE:?BACKUP_PASSPHRASE is required}"

if [ -f "$CHECKSUM_FILE" ]; then
  echo "Verifying SHA-256 checksum..."
  sha256sum -c "$CHECKSUM_FILE"
else
  echo "WARNING: Checksum file ${CHECKSUM_FILE} not found." >&2
fi

echo "Restoring ${BACKUP_FILE} into ${TARGET_DB}..."
gpg --batch --yes --passphrase "$BACKUP_PASSPHRASE" --decrypt "$BACKUP_FILE" \
  | pg_restore --no-owner --no-acl --clean --if-exists -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$TARGET_DB"

echo "Restore complete into ${TARGET_DB}. Verify row counts and run readiness checks."
