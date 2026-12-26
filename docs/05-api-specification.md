# REST API Specification — StoneCrusher ERP

**Document ID:** SC-ERP-API-001  
**Version:** 1.0 (Phase 0 Baseline)  
**Base URL:** `/api/v1/` (same-origin behind Nginx)  
**Schema:** Auto-generated OpenAPI 3.0 via `drf-spectacular` at `/api/schema/` and Swagger/ReDoc (restricted in production).

---

## 1. Security & Transport Conventions

- **Authentication:** Django server-side session cookie (`sessionid`, `HttpOnly`, `SameSite=Lax`, `Secure` in prod). No bearer tokens in `localStorage`.
- **CSRF:** Unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) require `X-CSRFToken` matching `csrftoken` cookie.
- **Session Rotation:** Session key is regenerated on login and privilege/MFA elevation; all sessions invalidate on password change.
- **Idempotency:** Required header `Idempotency-Key: <UUIDv4>` on payment, bulk payment, fuel transaction, dispatch approval, stock adjustment, and journal posting endpoints.
- **Content-Type:** `application/json` (except `multipart/form-data` for strictly validated attachments). Max body size enforced at Nginx + Django (`DATA_UPLOAD_MAX_MEMORY_SIZE`).

---

## 2. Standard Pagination, Filtering, Sorting & Errors

- **List query params:** `?page=1&page_size=25` (max `100`), `?search=<term>`, `?ordering=-created_at`, plus domain filters via `django-filter` (e.g., `?plant=<uuid>&status=approved&date_from=2026-12-01&date_to=2026-12-31`).
- **List envelope:**
```json
{
  "count": 142,
  "next": "/api/v1/employees/?page=2",
  "previous": null,
  "results": []
}
```
- **Error envelope (never exposes tracebacks or SQL):**
```json
{
  "error": {
    "code": "insufficient_stock",
    "message": "Available stock (20.000 MT) is less than requested dispatch (80.000 MT).",
    "details": {},
    "request_id": "9f8e7d6c-5b4a-3210-9876-543210abcdef"
  }
}
```
- **HTTP Statuses:** `200`, `201`, `202` (async export), `204`, `400` (validation), `401` (unauthenticated), `403` (forbidden), `404` (not found / cross-tenant hidden), `409` (conflict / idempotency mismatch / insufficient stock / duplicate), `422` (domain rule), `429` (rate limit), `500` (generic safe error).

---

## 3. Rate Limits (Baseline)

| Endpoint Class | Limit |
|---|---|
| `POST /api/v1/auth/login/` | `5 / minute` per IP + account lockout/backoff |
| `POST /api/v1/auth/password-reset/` | `3 / hour` per IP |
| `POST /api/v1/auth/mfa/verify/` | `5 / minute` per session |
| Standard authenticated API | `120 / minute` per user |
| Report PDF/Excel export endpoints | `10 / minute` per user |

---

## 4. Endpoint Catalog (`/api/v1/`)

### Health (outside `/api/v1/`)
- `GET /health/live` — liveness probe (public)
- `GET /health/ready` — DB + Redis readiness probe (restricted/internal)

### Auth & Accounts (`accounts`)
- `GET  /api/v1/auth/csrf/` — issue CSRF cookie
- `POST /api/v1/auth/login/` — authenticate (sets rotated session cookie)
- `POST /api/v1/auth/logout/` — destroy session
- `GET  /api/v1/auth/me/` — current user, allowed plants, effective permissions
- `POST /api/v1/auth/reauthenticate/` — confirm password/MFA for sensitive action window
- `POST /api/v1/auth/password-change/` — rotate password & invalidate other sessions
- `POST /api/v1/auth/mfa/setup/` | `/verify/` | `/disable/` — TOTP MFA management
- `GET/POST/PATCH /api/v1/users/` — Owner user management (strictly role-scoped)
- `GET  /api/v1/roles/` — role & permission catalog

### Organizations & Plants (`organizations`)
- `GET/PATCH /api/v1/organization/settings/`
- `GET/POST/PATCH /api/v1/plants/`
- `GET/POST/PATCH /api/v1/plants/{id}/memberships/`

### Employees (`employees`)
- `GET/POST /api/v1/employees/`
- `GET/PATCH /api/v1/employees/{id}/`
- `POST /api/v1/employees/{id}/deactivate/`
- `GET/POST /api/v1/employees/{id}/salary-rates/` (append-only effective-dated rates)
- `GET  /api/v1/employees/{id}/summary/` (role-masked employment/attendance/payroll/advance summary)

### Attendance (`attendance`)
- `GET/POST /api/v1/attendance/`
- `POST /api/v1/attendance/bulk/` (atomic bulk marking)
- `GET  /api/v1/attendance/calendar/` (monthly matrix)
- `GET/POST /api/v1/attendance/corrections/`
- `POST /api/v1/attendance/corrections/{id}/approve/` | `/reject/`

### Payroll & Bulk Payments (`payroll`)
- `GET/POST /api/v1/payroll/periods/`
- `POST /api/v1/payroll/periods/{id}/generate/` (compute draft snapshots)
- `GET  /api/v1/payroll/periods/{id}/records/`
- `POST /api/v1/payroll/records/{id}/review/` | `/approve/` | `/reverse/`
- `GET  /api/v1/payroll/records/{id}/slip.pdf`
- `GET/POST /api/v1/payroll/advances/` | `/{id}/approve/`
- `GET/POST /api/v1/payroll/payments/` (`Idempotency-Key` required)
- `POST /api/v1/payroll/payments/{id}/reverse/`
- `POST /api/v1/payroll/payment-batches/preview/` (read-only total preview)
- `GET/POST /api/v1/payroll/payment-batches/` (`Idempotency-Key` required)
- `POST /api/v1/payroll/payment-batches/{id}/confirm/` | `/approve/` | `/receipt.pdf`

### Fleet (`fleet`)
- `GET/POST/PATCH /api/v1/vehicles/`
- `GET/POST/PATCH /api/v1/drivers/`
- `GET/POST /api/v1/driver-assignments/` | `/{id}/end/`
- `GET/POST /api/v1/trips/`

### Fuel & Diesel (`fuel`)
- `GET/POST/PATCH /api/v1/fuel/tanks/`
- `GET/POST /api/v1/fuel/transactions/` (`Idempotency-Key` required)
- `POST /api/v1/fuel/transactions/{id}/approve/` | `/reverse/`
- `GET  /api/v1/fuel/movements/` (read-only tank ledger)
- `GET  /api/v1/fuel/analytics/` (km/L & L/hr where valid data exists)

### Materials & Inventory (`inventory`)
- `GET/POST/PATCH /api/v1/materials/`
- `GET/POST/PATCH /api/v1/storage-locations/`
- `GET  /api/v1/inventory/balances/` (read-only projection)
- `GET  /api/v1/inventory/movements/` (read-only authoritative ledger)
- `GET/POST /api/v1/inventory/adjustments/` (`Idempotency-Key` required)
- `POST /api/v1/inventory/adjustments/{id}/approve/` | `/reject/`

### Production (`production`)
- `GET/POST/PATCH /api/v1/production/shifts/`
- `GET/POST/PATCH /api/v1/production/records/`
- `POST /api/v1/production/records/{id}/approve/` | `/reverse/`
- `GET  /api/v1/production/analytics/`

### Sales, Dispatch, Customers & Suppliers (`sales`)
- `GET/POST/PATCH /api/v1/customers/` | `/{id}/ledger/`
- `GET/POST/PATCH /api/v1/suppliers/` | `/{id}/ledger/`
- `GET/POST/PATCH /api/v1/sales-orders/`
- `GET/POST /api/v1/dispatches/` (weighbridge validation)
- `POST /api/v1/dispatches/{id}/approve/` | `/reverse/` (`Idempotency-Key` required)
- `GET/POST /api/v1/invoices/` | `/{id}/issue/` | `/{id}/pdf/`
- `GET/POST /api/v1/customer-payments/` (`Idempotency-Key` required)
- `GET/POST /api/v1/supplier-payments/` (`Idempotency-Key` required)

### Finance (`finance`)
- `GET/POST/PATCH /api/v1/finance/accounts/` (Chart of Accounts)
- `GET/POST /api/v1/finance/journal-entries/` (`Idempotency-Key` required)
- `POST /api/v1/finance/journal-entries/{id}/reverse/`
- `GET/POST /api/v1/finance/expenses/` | `/{id}/approve/` | `/{id}/reverse/`
- `GET/POST /api/v1/finance/income/` | `/{id}/approve/` | `/{id}/reverse/`
- `GET  /api/v1/finance/cash-flow/`

### Maintenance (`maintenance`)
- `GET/POST/PATCH /api/v1/maintenance/`
- `POST /api/v1/maintenance/{id}/approve/` | `/complete/`

### Dashboard, Reports, Notifications, Audit & Attachments
- `GET  /api/v1/dashboard/summary/` (date_from, date_to, plant, granularity)
- `GET  /api/v1/reports/{report_type}/` (JSON preview)
- `POST /api/v1/reports/{report_type}/export/` (PDF/XLSX — sync small, `202` async Celery job for large)
- `GET  /api/v1/reports/jobs/{job_id}/` | `/download/` (authorized)
- `GET  /api/v1/notifications/` | `POST /{id}/read/` | `POST /read-all/`
- `GET  /api/v1/audit-logs/` (read-only)
- `POST /api/v1/attachments/` | `GET /api/v1/attachments/{id}/download/` (authorized streaming)
