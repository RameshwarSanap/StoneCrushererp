# ADR-0001: Modular Monolith Architecture & Technology Stack

- **Status:** Accepted (Phase 0)
- **Date:** 2026-12-26

## Context
StoneCrusher ERP manages tightly coupled industrial workflows (attendance → payroll → finance, production → inventory → dispatch → invoicing) where strong ACID consistency and maintainable operations for SME teams matter most.

## Decision
Build a **modular monolith**:
- Backend: Python / Django + Django REST Framework + Celery + Redis + `drf-spectacular`
- Database: PostgreSQL 16+ (primary source of truth)
- Frontend: React + TypeScript (strict) + Vite + Tailwind CSS + shadcn/ui + TanStack Query + React Hook Form + Zod + Recharts + Lucide
- Deployment: Docker Compose + Nginx + Gunicorn (no Kubernetes or microservices)

## Consequences
- **Positive:** Single ACID transaction boundary for financial/inventory updates, simpler deployment/debugging, lower hosting cost.
- **Trade-off:** Requires strict discipline keeping domain logic in app-level `services.py` and avoiding circular imports across Django apps.
