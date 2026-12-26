# Development Roadmap, Backlog & Risk Register — StoneCrusher ERP

**Document ID:** SC-ERP-PLAN-001  
**Version:** 1.0 (Phase 0 Baseline)

---

## 1. Execution Roadmap (Phases 0–11)

| Phase | Name | Primary Deliverables | Exit Gate |
|---|---|---|---|
| **0** | Requirements & Design | SRS, Architecture, ER/DB schema, RBAC matrix, API spec, Threat model, UI design system, ADRs, repo scaffold | All Phase 0 docs reviewed & consistent |
| **1** | Project Foundation | Django + React + TS + Vite + Tailwind skeleton, Docker Compose (PG 16, Redis 7, Nginx), `.env.example`, GitHub Actions CI, pytest/vitest setup, logging, `/health/*` | Local tests/lint/typecheck/build pass |
| **2** | Auth & Core Security | Custom User, Argon2id, session+CSRF, MFA (TOTP), Organizations, Plants, RBAC, object-level permissions, AuditLog | Security tests for auth/RBAC/isolation pass |
| **3** | Employee & Attendance | Employees, salary rate history, daily/bulk attendance, calendar, correction approval, period locking | AC-13 & RBAC tests pass |
| **4** | Finance Core & Payroll | Chart of Accounts, balanced JournalEntries, PayrollPeriod/Records snapshots, advances, bulk payments + idempotency | AC-01, AC-02, AC-03, AC-07, AC-09, AC-11, AC-12 pass |
| **5** | Fleet & Diesel | Vehicles, drivers, exclusive assignments, trips, diesel tanks, fuel purchases/dispensing, efficiency analytics | AC-04, AC-10 pass |
| **6** | Production & Inventory | Materials, locations, StockBalances/Movements ledger, shifts, production atomic posting, negative-stock lock | AC-05, AC-06 pass |
| **7** | Sales & Commercial Finance | Customers, suppliers, sales orders, weighbridge dispatch, invoices, income/expense, AR/AP | AC-14 & ledger reconciliation pass |
| **8** | Maintenance & Notifications | Preventive/breakdown maintenance + expense posting, deduplicated in-app alerts, Celery beat checks | Expense no-dup & role-filtered alert tests pass |
| **9** | Dashboard & Reports | Live DB-backed Executive Dashboard + Recharts, 17 reports, PDF (ReportLab) & Excel (OpenPyXL sanitized), async exports | Dashboard-to-report reconciliation & AC-15 pass |
| **10** | Hardening & Testing | SAST/SCA/secret scans, concurrency stress tests, Playwright E2E (desktop+mobile), benchmarks, backup restore test | Zero unresolved critical/high defects |
| **11** | Deployment & Docs | Prod Docker/Nginx/HTTPS, migration & backup scripts, User Manual, Dev Guide, Deployment Checklist, synthetic demo seed | Full release readiness review |

---

## 2. Initial Risk Register

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R-01 | **Local dev environment lacks Docker, PostgreSQL & Redis** (verified in Phase 0: `docker`, `docker-compose`, `psql`, `pnpm` not installed on PATH) | High | High | Use `npm` instead of `pnpm` locally; ship complete Docker Compose + PostgreSQL 16 + Redis 7 config; clearly distinguish any SQLite-free tests vs PostgreSQL-required concurrency/constraint tests. Recommend installing Docker Desktop or PostgreSQL 16 locally before running full integration/concurrency suites. |
| R-02 | Financial calculation drift or double-posting across modules | Medium | Critical | Strict `Decimal` arithmetic, immutable snapshots, DB `UNIQUE (source_type, source_id, posting_event)`, deferred balanced-journal trigger. |
| R-03 | Concurrent overselling / duplicate salary payouts | Medium | Critical | `SELECT ... FOR UPDATE` row locks in deterministic ID order + `Idempotency-Key` + `CHECK (quantity_on_hand >= 0)`. |
| R-04 | Scope creep across 14 ERP modules delaying quality | High | Medium | Deliver vertically tested phases; do not advance past failing security/financial tests. |
| R-05 | Statutory / GST / Labour-law non-compliance if assumptions treated as legal advice | Medium | High | Keep tax/statutory fields configurable and disabled by default; require CA/legal review prior to live rollout. |
| R-06 | Python 3.13 / Node 26 package wheel compatibility | Low | Medium | Pin mutually compatible stable versions in `requirements/` and `package-lock.json`; verify clean installs during Phase 1. |
| R-07 | Data loss or untested backups | Low | Critical | Automated encrypted PostgreSQL backups (`pg_dump` / WAL archiving), RPO `<= 24h`, RTO `<= 4h` initial targets, mandatory restore drill in Phase 10. |

---

## 3. Testing Targets & Definition of Done

- **Backend unit & service tests:** `>= 85%` coverage on critical financial, payroll, fuel, inventory, and journal services.
- **Integration tests:** Every cross-module link (Attendance→Payroll→Payment→Journal, Fuel purchase→Tank→Dispense, Production→Stock, Dispatch→Stock→Invoice→AR, Maintenance→Journal).
- **Security tests:** Auth, CSRF, IDOR/BOLA, cross-org/plant, privilege escalation, mass assignment, file uploads, formula injection.
- **Concurrency tests:** PostgreSQL-backed simultaneous dispatches, duplicate idempotent payments, concurrent approvals.
- **Frontend tests:** Vitest + React Testing Library for forms, formatters, RBAC UX guards, and critical flows.
- **E2E tests:** Playwright across desktop (`1280×800`) and mobile (`390×844`) viewports.
- **Honesty rule:** Never mark unexecuted tests (e.g., PG-only concurrency tests when PG is absent) as passed.
