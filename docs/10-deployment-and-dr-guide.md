# Deployment, Backup & Disaster Recovery Guide

## 1. Local / Staging Stack (Docker Compose)

Prerequisites: Docker Engine + Docker Compose v2.

```bash
cp .env.example .env
# Edit .env with strong unique secrets (DJANGO_SECRET_KEY >= 50 chars, POSTGRES_PASSWORD)
docker compose up --build -d
docker compose exec backend python manage.py migrate --noinput
docker compose exec backend python manage.py seed_rbac
docker compose exec backend python manage.py collectstatic --noinput
docker compose exec backend python manage.py createsuperuser
```

## 2. Production Hardening Steps

1. Terminate **HTTPS (TLS 1.2/1.3)** in front of Nginx and enable HSTS (`SECURE_SSL_REDIRECT=true`, `SESSION_COOKIE_SECURE=true`, `CSRF_COOKIE_SECURE=true`).
2. Restrict `/admin/` to VPN or trusted office IPs at the reverse proxy.
3. Run PostgreSQL hardening script as DB admin:
   ```bash
   psql -h <host> -U <admin_user> -d <db_name> -f scripts/harden_postgres_roles.sql
   ```
   This revokes `UPDATE/DELETE/TRUNCATE` on `audit_logs`, `stock_movements`, `fuel_inventory_movements`, and `journal_lines` from the app role, and installs the deferred balanced-journal constraint trigger.
4. Confirm `DJANGO_DEBUG=false`, `DJANGO_ALLOWED_HOSTS` restricted to your domain, and `postgres`/`redis` remain on `internal: true` network (zero public ports).
5. Enable encrypted off-host log shipping and malware scanning (e.g., ClamAV) before allowing external file uploads.

## 3. Encrypted Backups & Recovery Drill

- Initial targets (validate with business owner): **RPO ≤ 24 hours**, **RTO ≤ 4 hours**.
- Daily cron backup (encrypted AES-256 GPG + SHA-256 checksum):
  ```bash
  BACKUP_PASSPHRASE="..." POSTGRES_DB=stonecrusher_erp POSTGRES_USER=stonecrusher_app \
    PGPASSWORD="..." ./scripts/backup_postgres.sh /secure/backups
  ```
- Copy `*.dump.gpg` + `*.sha256` off-host to encrypted object storage (S3/B2/GCS with versioning).
- For shorter RPO on high-volume financial plants, enable PostgreSQL WAL archiving / managed PITR.
- **Verify every backup quarterly** by restoring to a disposable DB:
  ```bash
  BACKUP_PASSPHRASE="..." TARGET_DB=restore_drill POSTGRES_USER=stonecrusher_app \
    PGPASSWORD="..." ./scripts/restore_postgres.sh /secure/backups/<file>.dump.gpg
  ```
