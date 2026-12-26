# StoneCrusher ERP – Smart Plant Management System

A secure, modular-monolith industrial ERP built for Indian stone crusher and aggregate manufacturing businesses. Replaces manual registers and spreadsheets with an audited, PostgreSQL-ready Django + React platform covering all 14 business modules.

> **Current Status:** Phases 0–11 implementation & documentation **complete** (local verification green; PostgreSQL/Docker runtime, Playwright E2E, DAST, and external CA/legal reviews remain pre-production gates — see [docs/11-production-readiness-checklist.md](docs/11-production-readiness-checklist.md)).

## Technology Stack

- **Backend:** Python 3.13, Django `5.2.20`, DRF `3.18.2`, Celery, Redis, `django-filter`, `drf-spectacular`, Argon2id
- **Database:** PostgreSQL 16+ (constraints, row locks, append-only ledgers, deferred double-entry trigger)
- **Frontend:** React 18, TypeScript (strict), Vite 6, Tailwind CSS, shadcn/ui-style primitives, React Router 7, TanStack Query, Zod 4, Recharts, Lucide Icons
- **Reports:** OpenPyXL (formula-injection safe), ReportLab (PDF salary slips & reports)
- **Testing:** Pytest (`pytest-django`, `pytest-cov`), Vitest, React Testing Library, Playwright E2E spec
- **Infrastructure:** Docker Compose, Nginx (same-origin proxy), Gunicorn, GitHub Actions CI, encrypted GPG backup/restore scripts

## Quick Start (Docker Compose)

```bash
cp .env.example .env   # set strong secrets first
docker compose up --build -d
docker compose exec backend python manage.py migrate --noinput
docker compose exec backend python manage.py seed_rbac
docker compose exec backend python manage.py createsuperuser
```

Optional synthetic demo data (local evaluation only, never production):

```bash
DEMO_USER_PASSWORD="ReplaceWithStrongPassword123!" \
  python backend/manage.py seed_demo_data --allow-demo
```

## Documentation Index

- [01 — SRS & Acceptance Criteria (AC-01..AC-18)](docs/01-srs.md)
- [02 — System Architecture](docs/02-architecture.md)
- [03 — Database Design & ER Diagrams](docs/03-database-design.md)
- [04 — RBAC Permission Matrix](docs/04-rbac-permission-matrix.md)
- [05 — REST API Specification (`/api/v1/`)](docs/05-api-specification.md)
- [06 — Security Threat Model](docs/06-threat-model.md)
- [07 — UI/UX Design System](docs/07-ui-design-system.md)
- [08 — Roadmap & Risk Register](docs/08-roadmap-and-backlog.md)
- [09 — User Manual](docs/09-user-manual.md)
- [10 — Deployment, Backup & DR Guide](docs/10-deployment-and-dr-guide.md)
- [11 — Production Readiness Checklist](docs/11-production-readiness-checklist.md)
- [12 — Known Limitations & Future Roadmap](docs/12-known-limitations-and-roadmap.md)
- [ADRs](docs/adr/) • [PROJECT_STATUS.md](PROJECT_STATUS.md) • [SECURITY_REVIEW.md](SECURITY_REVIEW.md) • [SECURITY.md](SECURITY.md)

## Important Disclaimers

- Recording payments inside this ERP does **not** execute real bank or UPI transfers.
- Optional GST fields and configurable payroll rules do **not** claim legal, tax, labour-law, or DPDP Act compliance. Engage a qualified Chartered Accountant and legal counsel before commercial deployment.
