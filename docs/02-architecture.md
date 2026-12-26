# System Architecture — StoneCrusher ERP

**Document ID:** SC-ERP-ARCH-001  
**Version:** 1.0 (Phase 0 Baseline)  
**Architecture Style:** Modular Monolith (Django + React SPA + PostgreSQL + Redis/Celery behind Nginx)

---

## 1. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["User Devices (Desktop / Tablet / Mobile)"]
        Browser["React 18+ TypeScript SPA\n(Vite, Tailwind, shadcn/ui, TanStack Query)"]
    end

    subgraph Edge["Same-Origin Reverse Proxy"]
        Nginx["Nginx\nTLS Termination, Security Headers,\nStatic SPA Assets, Rate Limit"]
    end

    subgraph App["Application Tier (Non-Root Containers)"]
        Gunicorn["Django + DRF (Gunicorn)\n/api/v1/*, Session+CSRF, RBAC, Services"]
        Worker["Celery Worker\nLarge Reports, Alerts, Email/Tasks"]
        Beat["Celery Beat\nExpiry Checks, Low-Stock Scans"]
    end

    subgraph Data["Private Data Tier (No Public Ports)"]
        PG[("PostgreSQL 16+\nPrimary Store, Constraints,\nLocks, Ledgers, Audit Logs")]
        Redis[("Redis 7+\nCache (org-scoped), Sessions,\nCelery Broker, Rate Limits")]
        Storage[("Private Object/Volume Storage\nAttachments, Generated Reports")]
    end

    Browser -- "HTTPS (Same-Origin Cookie + CSRF)" --> Nginx
    Nginx -- "/api/* & /health/*" --> Gunicorn
    Nginx -- "/* (SPA bundle)" --> Browser
    Gunicorn --> PG
    Gunicorn --> Redis
    Gunicorn --> Storage
    Gunicorn -- "Enqueue Jobs" --> Redis
    Worker --> Redis
    Worker --> PG
    Worker --> Storage
    Beat --> Redis
```

---

## 2. Why Modular Monolith (Not Microservices / Kubernetes)

- **ACID consistency**: Production → inventory → sales → finance → payroll workflows require strong single-database transactions and `SELECT ... FOR UPDATE` row locks.
- **Operational simplicity**: Indian SME stone crusher deployments typically run on a single VPS/VM or managed Docker host; Kubernetes introduces unnecessary complexity and failure modes.
- **Clear evolution path**: Each business domain lives in an isolated Django app under `backend/apps/` communicating through explicit service functions, never raw cross-app model mutation shortcuts.

---

## 3. Layered Backend Architecture

Every request traverses strict layers inside `backend/`:

```mermaid
flowchart LR
    Req["HTTP Request"] --> MW["Middleware\n(Request-ID, Security Headers,\nSession/CSRF, Rate Limit)"]
    MW --> API["DRF ViewSet / APIView\n(Thin Controller)"]
    API --> AuthZ["Permissions & Scoping\n(Deny-by-default RBAC +\nOrg/Plant Queryset Filter)"]
    AuthZ --> Ser["DRF Serializer\n(Strict Input Validation &\nExplicit Allow-Listed Fields)"]
    Ser --> Svc["Domain Service Layer\n(transaction.atomic, Decimal,\nRow Locks, Business Rules)"]
    Svc --> ORM["Django ORM\n(Parameterized Queries,\nselect_related/prefetch)"]
    Svc --> Audit["Audit Service\n(Append-only AuditLog)"]
    ORM --> DB[("PostgreSQL")]
```

### Layer Rules
1. **Views (`views.py`)**: Parse params, enforce permissions, call serializer + service, return response. **No financial math or multi-model writes.**
2. **Serializers (`serializers.py`)**: Explicit `fields` (never `__all__`). Read-only protection on `id`, `organization`, `created_by`, `status`, `approved_by`, totals.
3. **Services (`services.py`)**: Pure business logic wrapped in `transaction.atomic()`. Use `Decimal`, `select_for_update()`, idempotency checks, and emit `AuditLog` entries.
4. **Selectors (`selectors.py`)**: Optimized read queries using `select_related` / `prefetch_related` and mandatory `organization_id` + allowed `plant_id` scoping.
5. **Models (`models.py`)**: Schema integrity — foreign keys, unique constraints, check constraints, indexes, UTC timestamps.

---

## 4. Django Domain Apps

| App | Responsibility |
|---|---|
| `accounts` | Custom User model, authentication, session management, MFA (TOTP), password policies, roles |
| `organizations` | Organization, Plant, OrganizationSettings, PlantUserMembership |
| `employees` | Employee master, EmployeeSalaryRate (effective-dated), documents/photo |
| `attendance` | Attendance records, bulk entry, correction requests, period locking |
| `payroll` | PayrollPeriod, PayrollRecord (snapshot), EmployeeAdvance, PaymentBatch, SalaryPayment, PaymentAllocation |
| `fleet` | Vehicle, Driver, DriverAssignment, VehicleTrip |
| `fuel` | FuelTank, FuelTransaction, FuelInventoryMovement, efficiency analytics |
| `inventory` | Material, StorageLocation, StockBalance (projection), StockMovement (authoritative ledger) |
| `production` | ProductionShift, ProductionRecord, raw-to-finished atomic posting |
| `sales` | Customer, Supplier, SalesOrder, Dispatch (weighbridge), Invoice, CustomerPayment, SupplierPayment |
| `finance` | Account (Chart of Accounts), JournalEntry, JournalLine, Expense, Income, BankAccount |
| `maintenance` | MaintenanceRecord, schedules, spare parts, finance posting |
| `reports` | Dashboard KPI selectors, PDF (ReportLab), Excel (OpenPyXL with formula sanitization), async exports |
| `notifications` | Alert rules, deduplicated Notifications, read/unread state |
| `audit` | Append-only AuditLog service, correlation IDs, read-only query API |

---

## 5. Multi-Organization & Multi-Plant Isolation

- Every plant-owned model inherits from `PlantScopedModel` (FK to `Organization` + FK to `Plant`, `created_at`, `updated_at`, `created_by`, `updated_by`).
- `organization` and `plant` are **never** accepted blindly from request bodies; they are derived from the authenticated user's verified `PlantMembership` scope.
- Default base manager helpers require explicit scoping in selectors/views:
  - **Unscoped list views are forbidden.**
  - Cross-plant/cross-org UUID lookup yields `404 Not Found` (preventing ID enumeration) or `403 Forbidden` depending on endpoint context.
- Redis cache keys ALWAYS include `org:{org_id}:plant:{plant_id}:role_scope:{hash}:`.
- Celery background tasks receive `actor_id`, `organization_id`, and `plant_ids`, re-verifying permissions inside the worker before executing exports or sensitive operations.

---

## 6. Transactional Integrity & Concurrency Pattern

Critical financial and inventory mutations follow a strict deterministic pattern:

1. **Idempotency Guard**: Check `IdempotencyRecord(organization, endpoint, idempotency_key)` before mutating (returning cached result if payload hash matches, `409` if payload differs).
2. **Deterministic Lock Order**: Acquire `SELECT ... FOR UPDATE` on parent rows ordered by primary key (`order_by('id')`) to avoid deadlocks.
3. **Invariant Verification**: Validate `available_stock >= requested_qty`, `pending_salary >= payment_amount`, `sum(debit) == sum(credit)`.
4. **Immutable Ledger Write**: Insert `StockMovement` / `JournalEntry` / `SalaryPayment` rows; update locked projection rows (`StockBalance`, `PayrollRecord.paid_amount`).
5. **Audit Record**: Write `AuditLog` in the same DB transaction so a rolled-back mutation leaves no phantom audit success (failed security/auth attempts log via separate non-rolled-back transaction).

---

## 7. Frontend Architecture

```text
frontend/src/
├── app/         # Router, QueryClient, AuthProvider, i18n, ErrorBoundary
├── components/  # Reusable UI (shadcn/ui primitives, DataTable, Currency, ConfirmDialog)
├── features/    # Domain modules (employees, payroll, fuel, inventory, etc.)
├── layouts/     # AuthLayout, AppShell (Slate sidebar + Amber accent + responsive drawer)
├── hooks/       # useAuth, usePermissions, usePlantScope, useOnlineStatus
├── services/    # Typed Axios/Fetch client (credentials: 'include', CSRF header)
├── types/       # OpenAPI-derived strict TypeScript interfaces
└── utils/       # INR formatting, unit formatters, safe date helpers (Asia/Kolkata)
```

- Same-origin cookie auth: `credentials: 'include'`, Django `csrftoken` cookie echoed in `X-CSRFToken`. Zero tokens stored in `localStorage` or `sessionStorage`.
- Route-level code splitting via `React.lazy()` + `Suspense`.
- TanStack Query handles caching, background refetch, invalidation, and request deduplication; mutations for money/stock NEVER auto-retry without an `Idempotency-Key`.

---

## 8. Timezone, Currency & Precision Standards

- **Database timestamps**: `TIMESTAMPTZ` stored in UTC (`USE_TZ = True`).
- **Business dates**: `DATE` fields interpreted in the plant's configured timezone (`Asia/Kolkata`).
- **Money**: `NUMERIC(14, 2)` in PostgreSQL, `Decimal` with `ROUND_HALF_UP` in Python.
- **Unit rates / prices**: `NUMERIC(14, 4)` to avoid rounding drift (e.g., ₹94.8750/L diesel).
- **Quantities (MT, kg, L, hrs, km)**: `NUMERIC(14, 3)`.

---

## 9. Observability & Health Endpoints

- Structured JSON logs with `request_id` (correlation ID), `user_id`, `org_id`, `plant_id`, `method`, `path`, `status`, `duration_ms` — strictly scrubbed of passwords, cookies, CSRF tokens, and PII.
- `GET /health/live`: Lightweight process check (`200 OK`).
- `GET /health/ready`: Verifies PostgreSQL connectivity (`SELECT 1`), pending migrations check (optional warn), and Redis ping (`200 OK` or `503 Service Unavailable`).
