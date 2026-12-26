# Software Requirements Specification (SRS) — StoneCrusher ERP

**Document ID:** SC-ERP-SRS-001  
**Version:** 1.0 (Phase 0 Baseline)  
**Date:** 2026-12-26  
**Project:** StoneCrusher ERP – Smart Plant Management System  
**Primary Market:** Indian stone crusher and aggregate manufacturing businesses  
**Defaults:** Currency `INR (₹)`, Time Zone `Asia/Kolkata` (stored as UTC), Locale `en-IN`, Units: Metric Tonnes (`MT`), Kilograms (`kg`), Litres (`L`), Kilometres (`km`), Machine Operating Hours (`hrs`).

---

## 1. Purpose & System Understanding

StoneCrusher ERP is a secure, multi-plant-ready web ERP built as a **modular monolith** to digitize day-to-day operations of Indian stone crusher plants. It replaces disconnected paper registers and spreadsheets with a single PostgreSQL-backed source of truth covering:

- Workforce lifecycle (employees, wage rate history, attendance, payroll, advances, bulk payment recording)
- Fleet & energy (vehicles, drivers, assignments, trips, diesel tank & direct fuel purchases, consumption analytics)
- Core plant operations (raw stone / aggregate masters, immutable stock ledger, daily shift production)
- Commercial & financial accounting (customers, suppliers, sales orders, weighbridge dispatches, invoices, income/expenses, receivables/payables, balanced double-entry journal ledger)
- Reliability & governance (maintenance, notifications, append-only audit logs, PDF/Excel reports, executive dashboard)

All KPIs, charts, and reports are computed directly from authorized database records. Recording a payment never executes real bank/UPI transfers.

---

## 2. Target Users & Roles

| Role | Primary Responsibility |
|---|---|
| **Owner** | Multi-plant oversight, financial approvals, user & role governance, audit review, plant settings |
| **Plant Manager** | Assigned-plant operations, employees, vehicles, production, inventory review, permitted approvals |
| **Accountant** | Payroll calculation, payment recording, invoices, income/expense ledger, receivables/payables, financial reports |
| **Supervisor** | Attendance entry, daily production, fuel dispensing/usage, machinery issue reporting |
| **Data Entry Operator** | Permitted operational record creation within assigned plant; zero approval or admin rights |
| **Auditor / Read-Only** | Time- or scope-limited read-only access to specifically authorized records and reports |
| **Technical Superuser** | Infrastructure/Django admin maintenance only — separated from ordinary business roles |

---

## 3. Functional Requirements

### 3.1 Module 1 — Executive Dashboard (`FR-DASH`)
- `FR-DASH-01`: Display live KPI cards computed from authorized PostgreSQL records: active employees, present/absent today, pending salaries, total salary paid, today's & monthly production, available material stock, diesel consumed today & monthly diesel expenses, active vs maintenance vehicles, today's income/expenses, customer receivables, supplier payables, operating cash surplus/deficit, low-stock alerts, upcoming maintenance alerts, recent transactions.
- `FR-DASH-02`: Support date-range filters, plant selector, and daily/weekly/monthly/yearly aggregation.
- `FR-DASH-03`: Provide production trends, income vs expense, diesel consumption trends, material stock, and payroll summary charts.
- `FR-DASH-04`: KPI cards link directly to filtered detail views.
- `FR-DASH-05`: Explicitly separate **cash flow**, **revenue**, **expenses**, and **operating surplus/deficit**; never label `income - cash expenses` as "net profit".
- `FR-DASH-06`: Dashboard totals MUST reconcile with corresponding detailed report totals for identical filters.

### 3.2 Module 2 — Employee Management (`FR-EMP`)
- `FR-EMP-01`: CRUD (with soft deactivation, no destructive delete) for employees: unique employee ID, full name, mobile, address, designation, department, employment type (`permanent`, `temporary`, `contract`, `daily_wage`), joining date, salary type (`monthly`, `daily_wage`), assigned plant, status, optional emergency contact, optional validated photo.
- `FR-EMP-02`: Maintain effective-dated `EmployeeSalaryRate` history; updates append a new rate record rather than mutating past rates.
- `FR-EMP-03`: Employee profile aggregates employment, attendance, salary, and advance histories (gated by role).
- `FR-EMP-04`: Data minimization: do **not** collect Aadhaar, PAN, or bank account numbers unless explicitly authorized by an approved business requirement.

### 3.3 Module 3 — Attendance Management (`FR-ATT`)
- `FR-ATT-01`: Support statuses: `present`, `absent`, `half_day`, `paid_leave`, `unpaid_leave`, `holiday`, `weekly_off`, plus numeric `overtime_hours`.
- `FR-ATT-02`: Single and bulk daily attendance marking (optimized for mobile), monthly calendar view, employee history, and reports.
- `FR-ATT-03`: Enforce DB-level unique constraint on `(employee_id, attendance_date)`.
- `FR-ATT-04`: Reject future attendance dates unless plant policy explicitly enables pre-marking holidays/leave.
- `FR-ATT-05`: Lock attendance periods after payroll finalization; post-lock changes require an audited `AttendanceCorrectionRequest` with approval.

### 3.4 Module 4 — Salary & Payroll Management (`FR-PAY`)
- `FR-PAY-01`: Support monthly and daily-wage payroll with configurable payable-day policy (never hardcode 30 days).
- `FR-PAY-02`: Daily-wage formula (using Python `Decimal` & PostgreSQL `NUMERIC`):
  - `gross = payable_units × daily_rate + overtime_pay + allowances + bonuses`
  - `net_payable = gross - approved_deductions - allocated_advance_recoveries`
  - `pending = net_payable - allocated_confirmed_payments`
- `FR-PAY-03`: Prevent double-counting advance recoveries via explicit allocation records (`AdvanceRecovery`).
- `FR-PAY-04`: Store immutable finalized payroll snapshots (`rate_snapshot`, `payable_units_snapshot`, component totals) so future salary-rate changes never alter history.
- `FR-PAY-05`: Lifecycle states: `draft` → `under_review` → `approved` → `partially_paid` → `paid`, plus `reversed` via compensating entries only.
- `FR-PAY-06`: Generate salary slips (PDF), pending salary views, payment history, and payroll exports.
- `FR-PAY-07`: Statutory rules (PF/ESI/TDS/professional tax) are configurable opt-in parameters — system does **not** claim statutory compliance without professional validation.

### 3.5 Module 5 — Bulk Employee Payments (`FR-BPAY`)
- `FR-BPAY-01`: Select multiple employees and payroll period, preview pending amounts and batch total, select method (`cash`, `bank_transfer`, `upi`, `cheque`), enter reference, confirm batch via explicit confirmation step.
- `FR-BPAY-02`: Recording a payment does **not** initiate real bank/UPI transfers.
- `FR-BPAY-03`: Enforce atomic DB transactions, required `Idempotency-Key` header, row-level locking (`SELECT ... FOR UPDATE`), unique `(org, idempotency_key)` constraint, and maker-checker approval when configured.
- `FR-BPAY-04`: Distinguish payment statuses: `recorded`, `pending`, `confirmed`, `failed`, `reversed`.
- `FR-BPAY-05`: Generate batch payment receipts and exportable payment history.

### 3.6 Module 6 — Vehicle & Driver Management (`FR-FLT`)
- `FR-FLT-01`: Support `truck`, `dumper`, `jcb`, `excavator`, `loader`, `tractor`, `other`.
- `FR-FLT-02`: Track registration number, specs, fuel type, tank capacity, plant, assigned driver, odometer, engine hours, status (`active`, `under_maintenance`, `inactive`), insurance/permit/fitness expiry, maintenance schedule.
- `FR-FLT-03`: Track drivers (ID, name, contact, licence number/class/expiry, employment status) and assignment history.
- `FR-FLT-04`: Prevent overlapping exclusive active driver-to-vehicle assignments (when exclusivity flag enabled).
- `FR-FLT-05`: Trip logs, availability view, operating expense aggregation, document expiry reminders.

### 3.7 Module 7 — Diesel & Fuel Management (`FR-FUEL`)
- `FR-FUEL-01`: Support `direct_external` purchase, `tank_purchase` (into internal diesel tank), `internal_dispense` (tank → vehicle/machine), and approved `adjustment`.
- `FR-FUEL-02`: Calculate `total_cost = quantity_litres × price_per_litre` using `Decimal`.
- `FR-FUEL-03`: Maintain internal diesel tank ledger (`FuelInventoryMovement`); prevent negative tank balance using transactional locking.
- `FR-FUEL-04`: Prevent double-counting fuel expense: `tank_purchase` recognizes stock & expense/AP; `internal_dispense` moves cost/consumption operationally without recording a second purchase expense.
- `FR-FUEL-05`: Compute `km/L` only when valid odometer deltas exist; compute `L/hr` for hour-meter machinery. Flag unusual consumption/odometer drops for manual review (neutral phrasing — no fraud accusation).

### 3.8 Module 8 — Material & Inventory Management (`FR-INV`)
- `FR-INV-01`: Configurable materials (6 mm, 10 mm, 20 mm, 40 mm aggregates, stone dust, M-sand, GSB, raw stone, custom) with explicit base UOM and conversion factors.
- `FR-INV-02`: Authoritative append-only `StockMovement` ledger per `(plant, storage_location, material)`.
- `FR-INV-03`: Closing stock = opening + incoming − outgoing ± approved adjustments. Direct balance edits are strictly forbidden.
- `FR-INV-04`: Prevent negative stock via `SELECT ... FOR UPDATE` row lock on the balance projection row inside the movement transaction.
- `FR-INV-05`: Require reason + approval for adjustments and damaged material write-offs. Low-stock threshold alerts.

### 3.9 Module 9 — Daily Production Monitoring (`FR-PROD`)
- `FR-PROD-01`: Record date, plant, shift, machine/asset, operator, raw material consumed, finished material grade & quantity, operating hours, downtime hours, rejected material, notes.
- `FR-PROD-02`: Approving a production record atomically creates outgoing raw-material and incoming finished-material `StockMovement` rows.
- `FR-PROD-03`: Shift-wise, material-wise, machine-wise analytics, target vs actual, downtime analysis, configurable production-loss tolerance flagging.
- `FR-PROD-04`: Never fabricate efficiency metrics if target or input quantity is absent.

### 3.10 Module 10 — Income, Expense & Core Accounting (`FR-FIN`)
- `FR-FIN-01`: Configurable Chart of Accounts (`asset`, `liability`, `equity`, `income`, `expense`).
- `FR-FIN-02`: Balanced double-entry `JournalEntry` + `JournalLine` postings (`SUM(debit) == SUM(credit)` enforced in service & DB check/constraint trigger).
- `FR-FIN-03`: Daily income & expense entries, cash/bank accounts, partial payments, payment references, authorized file attachments, approval workflow.
- `FR-FIN-04`: Prevent duplicate journal postings via unique `(source_type, source_id, posting_event)` constraint across payroll, fuel, sales, and maintenance modules.
- `FR-FIN-05`: Outstanding invoices/receivables are never counted as received cash.
- `FR-FIN-06`: Finalized entries cannot be deleted or overwritten; corrections use linked reversal + adjustment entries with reason and audit trail.

### 3.11 Module 11 — Customers, Suppliers, Sales & Dispatch (`FR-SAL`)
- `FR-SAL-01`: Customer & supplier masters with contact details, optional GSTIN, opening balance, live outstanding balance, transaction history.
- `FR-SAL-02`: Sales orders with line items, discounts, configurable tax rates (GST fields configurable; no legal compliance claim).
- `FR-SAL-03`: Separate, linked lifecycle events: **Sales Order → Dispatch (with optional weighbridge gross/tare/net) → Invoice → Payment**.
- `FR-SAL-04`: Weighbridge validation: `net_weight = gross_weight - tare_weight`, must be `> 0`.
- `FR-SAL-05`: Approved dispatch atomically deducts inventory once (unique source link prevents duplicate deduction).

### 3.12 Module 12 — Vehicle & Machinery Maintenance (`FR-MNT`)
- `FR-MNT-01`: Support `preventive`, `corrective`, `breakdown`, `scheduled_service`.
- `FR-MNT-02`: Auto-calculate `total_cost = labour_cost + spare_part_cost`.
- `FR-MNT-03`: Track technician, downtime, next service date/odometer/hour thresholds, status workflow, and reminders.
- `FR-MNT-04`: Approved maintenance expense posts once to the finance ledger (`source_type='maintenance'`).

### 3.13 Module 13 — Reports & Business Analytics (`FR-RPT`)
- `FR-RPT-01`: All 17 required reports (daily plant summary, attendance, monthly payroll, payment history, pending salary, vehicle diesel, diesel stock, production, material stock, sales, dispatch, income/expense, cash flow, customer outstanding, supplier outstanding, maintenance, audit).
- `FR-RPT-02`: Filter by date range, plant, employee, vehicle, material.
- `FR-RPT-03`: Backend-generated PDF (ReportLab) and Excel (OpenPyXL) + print-friendly views.
- `FR-RPT-04`: Sanitize spreadsheet cells against formula injection (`=`, `+`, `-`, `@`, `\t`, `\r` prefix neutralization).
- `FR-RPT-05`: Enforce row/time limits; offload large exports to Celery background tasks with authorized download links.

### 3.14 Module 14 — Notifications & Alerts (`FR-NOTIF`)
- `FR-NOTIF-01`: Deduplicated in-app alerts for pending salaries, low material/diesel stock, upcoming maintenance, expiring vehicle docs/driver licences, pending approvals, overdue customer receivables, failed background jobs.
- `FR-NOTIF-02`: Read/unread state, configurable thresholds, strict role/plant filtering so sensitive financial alerts never leak to unauthorized roles.

---

## 4. Non-Functional Requirements (`NFR`)

| Category | Requirement |
|---|---|
| **Security** | OWASP Top 10, API Top 10, ASVS L2 aligned. Argon2id hashing, server-side HttpOnly/SameSite/Secure session cookies, CSRF protection, deny-by-default RBAC, org/plant object-level isolation, MFA for Owner/Admin accounts in production, append-only audit logs. |
| **Financial Accuracy** | Zero binary floats for currency/quantities; Python `Decimal` + PostgreSQL `NUMERIC`. Balanced journal entries, atomic transactions, idempotent mutations. |
| **Performance** | Server-side pagination (default 25, max 100), indexed queries, zero N+1 on list endpoints, lazy-loaded React routes. Target p95 API latency `< 300ms` for standard CRUD/list endpoints under benchmarked hardware (to be measured in Phase 10, never fabricated). |
| **Reliability** | Health (`/health/live`) & readiness (`/health/ready`) endpoints, connectivity banner in UI, safe retry for idempotent requests only, RPO `<= 24h`, RTO `<= 4h` initial target. |
| **Accessibility** | WCAG 2.2 AA-oriented: semantic HTML, keyboard navigation, focus states, ARIA labels, contrast >= 4.5:1, responsive desktop/tablet/mobile layouts. |
| **Internationalization** | English default (`en-IN` number/date formatting), string externalization structure (`i18next`-compatible or typed dictionary structure) ready for Hindi (`hi`) and Marathi (`mr`). |
| **Maintainability** | Modular monolith, strict TypeScript, OpenAPI 3 schema via `drf-spectacular`, pinned dependencies, automated CI checks, ADR records. |
| **Privacy** | Data minimization, sensitive field masking, encrypted backups, DPDP Act review before real deployment. |

---

## 5. Missing Business Requirements & Open Questions

Before real-world production rollout, the business owner/accountant must confirm:

1. **GST & Tax Rules**: Exact HSN codes, CGST/SGST/IGST rates, e-invoicing / e-way bill thresholds, and invoice numbering series format per plant/FY.
2. **Statutory Payroll**: Whether PF, ESI, PT, TDS, gratuity, or Minimum Wages Act apply to permanent/contract staff and exact slab tables.
3. **Monthly Payable-Day Policy**: Calendar days vs fixed 26/30 days vs working days (excluding weekly offs/holidays) per plant.
4. **Overtime Multipliers**: Flat hourly rate vs `1.5x` / `2x` shift rate, and daily OT caps.
5. **Weighbridge Integration**: Confirm manual entry only for v1 vs future RS-232/TCP hardware integration specs.
6. **Inventory Costing Method**: Weighted Average vs FIFO for COGS/valuation (v1 tracks quantity ledger + operational expenses; full COGS/inventory valuation accounting requires CA sign-off).
7. **Approval Thresholds**: Exact ₹ thresholds requiring Owner co-approval (e.g., expenses > ₹25,000, salary batches > ₹1,00,000, stock adjustments > 5 MT).
8. **Multi-Company vs Multi-Plant**: Whether one legal entity owns all plants or separate GSTINs/legal entities share one installation.
9. **Backup Infrastructure**: Target cloud/off-host storage provider, KMS key ownership, and retention duration (Indian accounting typically requires 6–8 years retention).
10. **MFA Enforcement Policy**: TOTP authenticator app vs hardware key, recovery code custody, and admin reset SLA.

---

## 6. Safe Documented Assumptions (Phase 0 Defaults)

| # | Assumption | Reversible? |
|---|---|---|
| A1 | Single-organization default deployment with full `organization_id` + `plant_id` scoping built in for multi-org/multi-plant expansion. | Yes |
| A2 | Default currency `INR (₹)`, timezone `Asia/Kolkata`, financial year `April 1 – March 31`. | Yes |
| A3 | Monthly payable-day policy defaults to `calendar_days` (configurable per plant to `fixed_26`, `fixed_30`, or `working_days`). | Yes |
| A4 | Statutory deductions (PF/ESI/TDS) default to `disabled / 0` with configurable manual deduction lines until validated by a CA. | Yes |
| A5 | Stock ledger enforces `closing >= 0` strictly (no negative stock allowed). | Yes (via explicit approved adjustment) |
| A6 | Diesel tank accounting uses **purchase-time expense/inventory recognition**; internal dispenses allocate consumption to vehicles/machines without double-posting expense. | Yes |
| A7 | Recording salary/supplier/customer payments does NOT connect to live banking/UPI rails. | Yes |
| A8 | GST fields (tax %, HSN, GSTIN) are optional/configurable metadata; no legal tax compliance claim is made. | Yes |
| A9 | Inventory quantities use base units (`MT` for aggregates, `L` for fuel, `hrs` for machine hours, `km` for distance) with `DECIMAL(14,3)`. Currency uses `DECIMAL(14,2)`. Unit prices use `DECIMAL(14,4)` where needed. | Yes |
| A10 | Local development environment lacks Docker/PostgreSQL/Redis; Phase 1 will deliver full Docker Compose + PostgreSQL config AND support documented local verification caveats until Postgres/Docker is installed. | Yes |

---

## 7. Acceptance Criteria & Mandatory Test Scenarios

| ID | Scenario | Expected Outcome |
|---|---|---|
| AC-01 | Daily-wage employee works 20 payable days @ ₹500/day | Gross earnings = `₹10,000.00` before adjustments |
| AC-02 | Finalized net payable ₹15,000, confirmed payment ₹10,000 | Pending salary = `₹5,000.00` |
| AC-03 | Same salary payment request submitted twice with identical `Idempotency-Key` | Exactly one payment created; second returns original result safely |
| AC-04 | Vehicle receives 50 L diesel @ ₹95/L | Total fuel cost = `₹4,750.00` |
| AC-05 | Opening stock 100 MT + approved production 50 MT − dispatch 30 MT | Closing stock = `120.000 MT` |
| AC-06 | Two concurrent users dispatch 80 MT each when 100 MT available | One succeeds (20 MT left), one fails cleanly with `409 Conflict`; stock never goes negative |
| AC-07 | Supervisor attempts to approve salary payment | Backend returns `403 Forbidden`; no state mutation |
| AC-08 | Plant A user requests Plant B record by altering UUID in URL | Backend returns `403 Forbidden` or `404 Not Found` (no data leak) |
| AC-09 | Employee salary rate changes after payroll is finalized | Finalized payroll snapshot and slip remain unchanged |
| AC-10 | Diesel purchased into internal tank, later dispensed to dumper | Purchase expense recorded once; dispense moves tank stock only (zero duplicate expense) |
| AC-11 | Finalized financial journal/transaction needs correction | Original remains intact; linked reversal + adjustment entry created with audit log |
| AC-12 | Network drops during payment POST; client retries with same idempotency key | Zero duplicate payments |
| AC-13 | Duplicate attendance submitted for same employee + date | DB unique constraint blocks second record (`409` / `400`) |
| AC-14 | Weighbridge dispatch with `tare_weight >= gross_weight` | Rejected (`400 Bad Request`) |
| AC-15 | Excel export contains cell starting with `=cmd|'/C calc'` | Prefixed/neutralized so Excel does not execute formula |
| AC-16 | Unauthenticated user calls private `/api/v1/*` or export download | Rejected (`401 Unauthorized`) |
| AC-17 | Auditor/Read-Only user attempts any `POST`/`PATCH`/`DELETE` | Rejected (`403 Forbidden`) |
| AC-18 | Employee requests payroll calculation for finalized period after rate edit | Uses historical `rate_snapshot`, never current rate |
