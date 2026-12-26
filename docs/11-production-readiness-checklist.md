# Production Readiness Checklist — StoneCrusher ERP

Use this honest gate list before declaring the application ready for real-world plant operations.

| Gate Item | Status | Notes |
|---|---|---|
| Modular monolith backend (15 Django apps) & migrations | **Implemented** | Migrations generated & checked (`--check --dry-run`) |
| React + TypeScript strict UI (all 21 ERP views) | **Implemented** | ESLint 0 warnings, `tsc` clean, Vite build green |
| Zero hardcoded KPIs / dummy production charts | **Verified** | Live ORM dashboard reconciles with `cash-flow` |
| Mandatory Acceptance Scenarios AC-01 to AC-15 | **Verified (SQLite unit/integration)** | True multi-connection PostgreSQL race tests pending PG host |
| `bandit` & `ruff` security/lint scans | **PASS (0 issues)** | Re-run in CI on every push |
| `npm audit --omit=dev` | **PASS (0 vulnerabilities)** | 5 dev-only test-runner advisories tracked |
| `pip-audit -r requirements/prod.txt` | **1 upstream unpatched** | `pillow 13.0.0 GHSA-rr9w-vmjp-9cg9` — monitor for fix |
| Docker Compose + PostgreSQL 16 + Redis 7 live test | **PENDING** | Requires Docker/PG host or GitHub Actions CI run |
| `scripts/harden_postgres_roles.sql` applied & tested | **PENDING** | Run during PG provisioning |
| Field-level encryption for `mfa_secret` at rest | **PENDING** | Recommended before live prod rollout |
| Playwright E2E (desktop + mobile) executed | **PENDING** | Spec ready in `frontend/tests/e2e/smoke.spec.ts` |
| `semgrep`, `gitleaks`, `trivy`, OWASP ZAP DAST | **PENDING** | Gitleaks wired in CI; run ZAP against staging |
| Encrypted backup restore drill executed | **PENDING** | Scripts created; backup unverified until restored |
| CA review (GST, HSN, PF/ESI/TDS, COGS valuation) | **PENDING** | External professional sign-off required |
| Legal / DPDP Act privacy & retention review | **PENDING** | External legal review required |
| Plant UAT & owner sign-off on approval thresholds | **PENDING** | Resolve open questions in `docs/01-srs.md §5` |
