# Security Review Log — StoneCrusher ERP

**Last Updated:** 2026-12-26  
**Baseline Reference:** [docs/06-threat-model.md](docs/06-threat-model.md)  
**Target Standard:** OWASP Top 10 (2021), OWASP API Security Top 10 (2023), OWASP ASVS Level 2

## Final Phase 10 Control Verification

| Area | Status | Evidence / Notes |
|---|---|---|
| Static Security Analysis (`bandit`) | **PASS (0 issues)** | Scanned 11,515 LOC (3 explicit `# nosec B105` on empty-string MFA secret wipes) |
| Python Lint Security Rules (`ruff S*`) | **PASS** | Zero errors |
| Backend Dependency Scan (`pip-audit`) | **1 upstream unpatched** | Remediated 84/85 (`Django 5.2.20`, `DRF 3.18.2`, `Pillow 13.0.0`). Open: `pillow 13.0.0 GHSA-rr9w-vmjp-9cg9` (no upstream fix published yet). |
| Frontend Prod Dependency Scan (`npm audit --omit=dev`) | **PASS (0 vulns)** | Upgraded `zod` to `>=4.6.7`. 5 dev-only test advisories (`vitest`, `jsdom`, `parse5`, `tinypool`, `@vitest/mocker`) tracked. |
| Auth / Session / MFA / Lockout / Throttle | **Tested** | Argon2id, HttpOnly+SameSite+Secure(prod), `cycle_key()`, 5/min throttle, 5-fail lockout, RFC 6238 TOTP + hashed single-use recovery codes, recent re-auth |
| Multi-Org / Multi-Plant RBAC & IDOR | **Tested** | Deny-by-default permissions, `404` on foreign UUIDs, mass-assignment blocked, role-masked employees/dashboard/notifications |
| Financial & Inventory Integrity | **Tested (SQLite)** | `Decimal` arithmetic, balanced double-entry journals, `Idempotency-Key`, append-only `StockMovement`/`AuditLog`, `InsufficientStockError`, **AC-01..AC-15** |
| Spreadsheet Formula Injection (**AC-15**) | **Tested** | Neutralized `=`, `+`, `-`, `@`, `\t`, `\r` in OpenPyXL `.xlsx` exports |
| DB-Layer Hardening Script | **Delivered (unrun locally)** | `scripts/harden_postgres_roles.sql` (`REVOKE UPDATE/DELETE/TRUNCATE` + deferred balanced-journal trigger) |
| Container / DAST / Secret Scanning | **CI / Pre-Prod Pending** | Non-root Dockerfiles, internal-only DB/Redis, Nginx CSP headers, Gitleaks workflow ready; `trivy`/`semgrep`/ZAP not run locally |

## Explicit Disclaimer

Passing automated unit tests, `bandit`, `ruff`, and `npm audit --omit=dev` does **not** prove the system is vulnerability-free. Before live commercial deployment, complete every pending item in [docs/11-production-readiness-checklist.md](docs/11-production-readiness-checklist.md) including PostgreSQL concurrency testing, encrypted backup restore drill, DAST scanning, CA review, and legal/DPDP review.
