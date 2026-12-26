# Known Limitations & Future Roadmap — StoneCrusher ERP

## Explicit Limitations (v1)

1. **No Live Bank / UPI Execution:** Recording salary, customer, or supplier payments records bookkeeping entries only — no real money transfers occur.
2. **No Legal / Tax / Statutory Compliance Claim:** Configurable GST fields, optional GSTIN metadata, and payroll rules do not constitute GST, PF, ESI, TDS, labour-law, or DPDP Act compliance. Engage a qualified CA and legal counsel.
3. **Manual Weighbridge Only:** Live serial/TCP weighbridge hardware integration is outside v1 scope.
4. **Application-Level Audit Immutability:** `AuditLog` blocks ORM updates/deletes and `harden_postgres_roles.sql` revokes DB role rights, but privileged DB/host administrators can still modify records without off-host write-once log forwarding.
5. **No Full Offline Financial Sync:** Connectivity banner warns users when offline and prevents blind retries on non-idempotent actions; full CRDT/offline sync queue is post-v1.
6. **Inventory Costing:** Tracks quantity ledger accurately; full FIFO/LIFO/weighted-average financial COGS valuation for audited balance sheets requires CA-configured accounting rules.
7. **Local Environment Verification Gap:** Development workstation lacked Docker, PostgreSQL, and Redis; PostgreSQL row-locking concurrency tests and Playwright E2E must execute in CI or a Docker host prior to production go-live.

## Post-v1 Roadmap

- Full Hindi (`hi`) & Marathi (`mr`) translation dictionaries in `frontend/src/utils/i18n.ts`
- Encrypted field storage (KMS/Fernet) for `mfa_secret` + WebAuthn hardware keys
- Celery async job UI + signed expiring download links for > 5,000-row exports
- ClamAV malware scanning for uploaded attachments
- Serial/TCP weighbridge reader agent & WhatsApp/SMS payment/dispatch alerts
- Bank statement CSV reconciliation helper
