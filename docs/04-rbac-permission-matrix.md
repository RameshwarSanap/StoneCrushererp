# Role & Permission Matrix (RBAC) — StoneCrusher ERP

**Document ID:** SC-ERP-RBAC-001  
**Version:** 1.0 (Phase 0 Baseline)  
**Policy:** **Deny-by-default.** Authorization is enforced at the backend endpoint, object (org/plant), and field level. Hiding UI controls is strictly UX convenience, never security.

---

## 1. Legend

- `F` = Full CRUD (within authorized org/plant; subject to immutability/reversal rules for ledgers)
- `CR` = Create & Read (no approve/edit of finalized records)
- `CU` = Create, Read & Update draft/unapproved records (no approve/delete)
- `R` = Read-only (within authorized org/plant)
- `A` = Approve / Reject / Finalize / Reverse
- `S` = Explicitly Scoped (e.g., own profile or specifically granted auditor modules)
- `—` = Denied (`403 Forbidden`)

*Note: **Technical Superuser** (`is_superuser=True`) is strictly for infrastructure/Django Admin maintenance and is NOT assigned as a routine business role.*

---

## 2. Module & Action Matrix

| Module / Action | Owner | Plant Mgr | Accountant | Supervisor | Data Entry | Auditor |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| **Scope** | All assigned org plants | Assigned plant(s) | Assigned plant(s) | Assigned plant | Assigned plant | Explicitly authorized scope |
| **Dashboard (Full Financial KPIs)** | R | R (plant ops) | R | — (ops only) | — | S |
| **Dashboard (Operational KPIs)** | R | R | R | R | R | S |
| **Org / Plant Settings** | F | R | — | — | — | S |
| **Users & Role Assignment** | F* | — | — | — | — | — |
| **Employees (view non-sensitive)** | F | F | R | R (names/IDs) | R (names/IDs) | S |
| **Employees (salary rate history)** | F | R | F | — | — | S |
| **Attendance (daily/bulk entry)** | F | F | R | CU | CR | S |
| **Attendance (approve corrections)** | A | A | R | — | — | — |
| **Payroll (generate / draft / review)** | F | R | F | — | — | S |
| **Payroll (approve / finalize)** | A | — | — | — | — | — |
| **Bulk / Salary Payments (record)** | F | — | CR | — | — | S |
| **Bulk / Salary Payments (approve / reverse)** | A | — | — | — | — | — |
| **Employee Advances (create / approve)** | F, A | CR | CR | — | — | S |
| **Vehicles & Drivers** | F | F | R | R | CU | S |
| **Driver Assignments & Trips** | F | F | R | CU | CR | S |
| **Fuel Purchases (external / tank)** | F | F | CR | — | CR | S |
| **Fuel Dispensing (tank → vehicle)** | F | F | R | CU | CR | S |
| **Fuel Approvals / Adjustments** | A | A | R | — | — | — |
| **Materials & Storage Locations** | F | F | R | R | R | S |
| **Stock Movements (read ledger)** | R | R | R | R | R | S |
| **Stock Adjustments (create / approve)** | F, A | CU | R | — | — | — |
| **Production Entry** | F | F | R | CU | CR | S |
| **Production Approve (posts stock)** | A | A | — | — | — | — |
| **Customers & Suppliers** | F | R | F | — | CR | S |
| **Sales Orders** | F | F | F | — | CR | S |
| **Dispatch (weighbridge entry)** | F | F | R | CU | CR | S |
| **Dispatch Approve (deducts stock)** | A | A | — | — | — | — |
| **Invoices & Credit Notes** | F, A | R | F | — | — | S |
| **Income & Expenses (entry)** | F | CR (ops) | F | — | CR | S |
| **Income & Expenses (approve / reverse)** | A | — | A* (below limit) | — | — | — |
| **Journal Entries & Chart of Accounts** | F, A | — | F (draft), R | — | — | S |
| **Maintenance Records** | F | F | R | CU (report) | CR | S |
| **Maintenance Approve (posts expense)** | A | A | R | — | — | — |
| **Reports (Operational)** | R/Export | R/Export | R/Export | R (assigned) | — | S |
| **Reports (Financial / Payroll)** | R/Export | — | R/Export | — | — | S |
| **Notifications** | R (scoped) | R (scoped) | R (scoped) | R (ops only) | R (ops only) | — |
| **Audit Logs** | R | — | R (finance only) | — | — | R (scoped) |

\* **Additional Guards:**
- **Self-approval prevention (Maker-Checker):** A user cannot approve their own high-value expense, payroll batch, or stock adjustment (unless explicitly single-owner org override policy is enabled and audited).
- **Re-authentication required:** Changing user roles, approving bulk salary batches above threshold, reversing finalized payments/journals, modifying payroll policies, disabling MFA.
- **Mass-assignment protection:** `role`, `is_superuser`, `organization`, `plant`, `approved_by`, `approved_at`, `status` are never blindly writable via generic CRUD `PATCH`.
- **Field-level masking:** Supervisors and Data Entry Operators never receive salary rates, bank references, or financial KPI totals even when fetching employee or vehicle lists.
- **Escalation check:** Only an `Owner` can grant roles, and an `Owner` can only grant roles within their own organization (never `is_superuser`).
