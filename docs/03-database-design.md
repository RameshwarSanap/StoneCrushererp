# Database Design & ER Diagram — StoneCrusher ERP

**Document ID:** SC-ERP-DB-001  
**Version:** 1.0 (Phase 0 Baseline)  
**Target Engine:** PostgreSQL 16+  
**Conventions:** UUID primary keys for externally exposed entities (never a substitute for authorization), `TIMESTAMPTZ` (UTC), `NUMERIC(14,2)` money, `NUMERIC(14,4)` unit rates, `NUMERIC(14,3)` quantities.

---

## 1. Entity-Relationship Diagrams (by Domain)

### 1.1 Identity, Tenancy & Audit

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ PLANTS : owns
    ORGANIZATIONS ||--|| ORGANIZATION_SETTINGS : configures
    ORGANIZATIONS ||--o{ USERS : scopes
    ROLES ||--o{ ROLE_PERMISSIONS : grants
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : assigned_to
    USERS ||--o{ USER_PLANT_ROLES : holds
    PLANTS ||--o{ USER_PLANT_ROLES : scopes
    ROLES ||--o{ USER_PLANT_ROLES : defines
    ORGANIZATIONS ||--o{ AUDIT_LOGS : records
    ORGANIZATIONS ||--o{ IDEMPOTENCY_KEYS : tracks
    ORGANIZATIONS ||--o{ ATTACHMENTS : stores
    ORGANIZATIONS ||--o{ NOTIFICATIONS : delivers

    ORGANIZATIONS {
        uuid id PK
        string name
        string slug UK
        string currency_code
        string timezone
        boolean is_active
    }
    PLANTS {
        uuid id PK
        uuid organization_id FK
        string code
        string name
        string city
        string state
        string timezone
        boolean is_active
    }
    USERS {
        uuid id PK
        uuid organization_id FK
        string email UK
        string full_name
        string password_hash
        boolean mfa_enabled
        boolean is_active
        boolean is_superuser
    }
    ROLES {
        uuid id PK
        string code UK
        string name
        boolean is_system
    }
    USER_PLANT_ROLES {
        uuid id PK
        uuid user_id FK
        uuid plant_id FK
        uuid role_id FK
        boolean is_active
    }
    AUDIT_LOGS {
        uuid id PK
        uuid organization_id FK
        uuid plant_id FK
        uuid actor_id FK
        string action
        string entity_type
        string entity_id
        uuid request_id
        jsonb previous_values
        jsonb new_values
        text reason
        timestamptz created_at
    }
```

### 1.2 Workforce, Attendance & Payroll

```mermaid
erDiagram
    PLANTS ||--o{ EMPLOYEES : employs
    EMPLOYEES ||--o{ EMPLOYEE_SALARY_RATES : has_history
    EMPLOYEES ||--o{ ATTENDANCE : logs
    PLANTS ||--o{ PAYROLL_PERIODS : defines
    PAYROLL_PERIODS ||--o{ PAYROLL_RECORDS : contains
    EMPLOYEES ||--o{ PAYROLL_RECORDS : paid_in
    EMPLOYEES ||--o{ EMPLOYEE_ADVANCES : receives
    PAYROLL_RECORDS ||--o{ ADVANCE_RECOVERIES : deducts
    EMPLOYEE_ADVANCES ||--o{ ADVANCE_RECOVERIES : recovered_by
    PAYROLL_PERIODS ||--o{ PAYMENT_BATCHES : groups
    PAYMENT_BATCHES ||--o{ SALARY_PAYMENTS : contains
    SALARY_PAYMENTS ||--o{ PAYMENT_ALLOCATIONS : allocates
    PAYROLL_RECORDS ||--o{ PAYMENT_ALLOCATIONS : settled_by

    EMPLOYEES {
        uuid id PK
        uuid plant_id FK
        string employee_code
        string full_name
        string employment_type
        string salary_type
        date joining_date
        string status
    }
    EMPLOYEE_SALARY_RATES {
        uuid id PK
        uuid employee_id FK
        numeric rate_amount
        string rate_type
        date effective_from
        date effective_to
    }
    ATTENDANCE {
        uuid id PK
        uuid employee_id FK
        uuid plant_id FK
        date attendance_date
        string status
        numeric payable_units
        numeric overtime_hours
        boolean is_locked
    }
    PAYROLL_RECORDS {
        uuid id PK
        uuid payroll_period_id FK
        uuid employee_id FK
        numeric rate_snapshot
        numeric payable_units_snapshot
        numeric gross_earnings
        numeric deductions_total
        numeric advance_recovery_total
        numeric net_payable
        numeric paid_amount
        string status
    }
    SALARY_PAYMENTS {
        uuid id PK
        uuid batch_id FK
        uuid employee_id FK
        numeric amount
        string payment_method
        string reference_no
        string status
        string idempotency_key
    }
```

### 1.3 Fleet, Diesel & Maintenance

```mermaid
erDiagram
    PLANTS ||--o{ VEHICLES : operates
    PLANTS ||--o{ DRIVERS : rosters
    VEHICLES ||--o{ DRIVER_ASSIGNMENTS : assigned
    DRIVERS ||--o{ DRIVER_ASSIGNMENTS : works_on
    VEHICLES ||--o{ VEHICLE_TRIPS : makes
    PLANTS ||--o{ FUEL_TANKS : houses
    FUEL_TANKS ||--o{ FUEL_INVENTORY_MOVEMENTS : ledger
    VEHICLES ||--o{ FUEL_TRANSACTIONS : consumes
    FUEL_TRANSACTIONS ||--o{ FUEL_INVENTORY_MOVEMENTS : updates
    VEHICLES ||--o{ MAINTENANCE_RECORDS : serviced_by

    VEHICLES {
        uuid id PK
        uuid plant_id FK
        string registration_no
        string vehicle_type
        numeric tank_capacity_l
        numeric odometer_km
        numeric engine_hours
        string status
        date insurance_expiry
    }
    FUEL_TRANSACTIONS {
        uuid id PK
        uuid plant_id FK
        uuid vehicle_id FK
        uuid tank_id FK
        string txn_type
        numeric quantity_litres
        numeric price_per_litre
        numeric total_cost
        numeric odometer_reading
        numeric engine_hours
        string status
        boolean anomaly_flagged
    }
    MAINTENANCE_RECORDS {
        uuid id PK
        uuid plant_id FK
        uuid vehicle_id FK
        string maintenance_type
        numeric labour_cost
        numeric spare_part_cost
        numeric total_cost
        string status
    }
```

### 1.4 Inventory, Production, Sales & Finance

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ MATERIALS : defines
    PLANTS ||--o{ STORAGE_LOCATIONS : has
    STORAGE_LOCATIONS ||--o{ STOCK_BALANCES : tracks
    MATERIALS ||--o{ STOCK_BALANCES : stocked_as
    STORAGE_LOCATIONS ||--o{ STOCK_MOVEMENTS : records
    MATERIALS ||--o{ STOCK_MOVEMENTS : moves
    PLANTS ||--o{ PRODUCTION_SHIFTS : runs
    PRODUCTION_SHIFTS ||--o{ PRODUCTION_RECORDS : groups
    PRODUCTION_RECORDS ||--o{ STOCK_MOVEMENTS : generates
    ORGANIZATIONS ||--o{ CUSTOMERS : sells_to
    ORGANIZATIONS ||--o{ SUPPLIERS : buys_from
    CUSTOMERS ||--o{ SALES_ORDERS : places
    SALES_ORDERS ||--o{ SALES_ORDER_ITEMS : contains
    SALES_ORDERS ||--o{ DISPATCHES : ships
    DISPATCHES ||--o{ STOCK_MOVEMENTS : deducts
    SALES_ORDERS ||--o{ INVOICES : bills
    INVOICES ||--o{ INVOICE_ITEMS : details
    CUSTOMERS ||--o{ CUSTOMER_PAYMENTS : pays
    SUPPLIERS ||--o{ SUPPLIER_PAYMENTS : paid
    ORGANIZATIONS ||--o{ ACCOUNTS : chart_of
    JOURNAL_ENTRIES ||--o{ JOURNAL_LINES : balances
    ACCOUNTS ||--o{ JOURNAL_LINES : posts_to

    STOCK_BALANCES {
        uuid id PK
        uuid plant_id FK
        uuid storage_location_id FK
        uuid material_id FK
        numeric quantity_on_hand
    }
    STOCK_MOVEMENTS {
        uuid id PK
        uuid plant_id FK
        uuid storage_location_id FK
        uuid material_id FK
        string movement_type
        numeric quantity_delta
        string source_type
        uuid source_id
        string reason
    }
    DISPATCHES {
        uuid id PK
        uuid sales_order_id FK
        uuid vehicle_id FK
        numeric gross_weight_mt
        numeric tare_weight_mt
        numeric net_weight_mt
        string status
    }
    JOURNAL_ENTRIES {
        uuid id PK
        uuid organization_id FK
        uuid plant_id FK
        date entry_date
        string source_type
        uuid source_id
        string posting_event
        string status
        uuid reversal_of_id FK
    }
    JOURNAL_LINES {
        uuid id PK
        uuid journal_entry_id FK
        uuid account_id FK
        numeric debit
        numeric credit
    }
```

---

## 2. Complete Table Catalog & Critical Constraints

| Table | Key Unique Constraints | Key Check Constraints | Key Indexes | Deletion Policy |
|---|---|---|---|---|
| `organizations` | `slug` | `name <> ''` | `slug` | Deactivate only |
| `plants` | `(organization_id, code)` | `code <> ''` | `(organization_id, is_active)` | Deactivate only |
| `organization_settings` | `organization_id` | `default_payable_days BETWEEN 1 AND 31` | `organization_id` | No delete |
| `users` | `email` (case-insensitive) | `email <> ''` | `(organization_id, is_active)` | Deactivate only |
| `roles` / `permissions` / `role_permissions` | `code` / `(role_id, permission_id)` | — | `code` | System protected |
| `user_plant_roles` | `(user_id, plant_id, role_id)` | — | `(user_id, is_active)` | Deactivate only |
| `employees` | `(organization_id, employee_code)` | — | `(plant_id, status)`, `full_name` | Soft deactivate |
| `employee_salary_rates` | `(employee_id, effective_from)` | `rate_amount > 0`, `effective_to IS NULL OR effective_to >= effective_from` | `(employee_id, effective_from DESC)` | Append-only |
| `attendance` | `(employee_id, attendance_date)` | `payable_units >= 0 AND payable_units <= 1.5`, `overtime_hours >= 0` | `(plant_id, attendance_date)` | Audited adjustment |
| `attendance_correction_requests` | — | — | `(plant_id, status)` | Append-only |
| `payroll_periods` | `(plant_id, year, month)` | `month BETWEEN 1 AND 12` | `(plant_id, status)` | No delete after approved |
| `payroll_records` | `(payroll_period_id, employee_id)` | `gross_earnings >= 0`, `net_payable >= 0`, `paid_amount >= 0`, `paid_amount <= net_payable` | `(payroll_period_id, status)` | Immutable snapshot + reversal |
| `employee_advances` | `(organization_id, advance_no)` | `amount > 0`, `recovered_amount >= 0`, `recovered_amount <= amount` | `(employee_id, status)` | Reversal only |
| `advance_recoveries` | `(payroll_record_id, advance_id)` | `amount > 0` | `advance_id` | Reversal only |
| `payment_batches` | `(organization_id, batch_no)`, `(organization_id, idempotency_key)` | `total_amount > 0` | `(plant_id, status)` | Reversal only |
| `salary_payments` | `(organization_id, idempotency_key)` | `amount > 0` | `(employee_id, payment_date)` | Reversal only |
| `payment_allocations` | `(salary_payment_id, payroll_record_id)` | `amount > 0` | `payroll_record_id` | Reversal only |
| `vehicles` | `(organization_id, registration_no)` | `tank_capacity_l >= 0`, `odometer_km >= 0`, `engine_hours >= 0` | `(plant_id, status)` | Soft deactivate |
| `drivers` | `(organization_id, driver_code)` | — | `(plant_id, status)`, `licence_expiry` | Soft deactivate |
| `driver_assignments` | Partial unique active exclusive assignment | `end_date IS NULL OR end_date >= start_date` | `(vehicle_id, is_active)` | History retained |
| `vehicle_trips` | `(organization_id, trip_no)` | `distance_km >= 0` | `(vehicle_id, trip_date)` | Soft/status |
| `fuel_tanks` | `(plant_id, code)` | `capacity_l > 0`, `current_level_l >= 0`, `current_level_l <= capacity_l` | `plant_id` | Deactivate only |
| `fuel_transactions` | `(organization_id, txn_no)`, `(organization_id, idempotency_key)` | `quantity_litres > 0`, `price_per_litre >= 0`, `total_cost >= 0` | `(plant_id, txn_date)`, `(vehicle_id, txn_date)` | Reversal only |
| `fuel_inventory_movements` | `(source_type, source_id, movement_kind)` | `quantity_delta <> 0` | `(tank_id, created_at)` | Append-only |
| `materials` | `(organization_id, code)` | `low_stock_threshold >= 0` | `(organization_id, is_active)` | Deactivate only |
| `storage_locations` | `(plant_id, code)` | — | `plant_id` | Deactivate only |
| `stock_balances` | `(storage_location_id, material_id)` | **`quantity_on_hand >= 0`** | `(plant_id, material_id)` | Projection (lock target) |
| `stock_movements` | `(source_type, source_id, material_id, movement_type)` | `quantity_delta <> 0` | `(plant_id, material_id, created_at DESC)` | Append-only |
| `production_shifts` | `(plant_id, code)` | — | `plant_id` | Deactivate only |
| `production_records` | `(organization_id, record_no)` | `finished_qty >= 0`, `raw_qty >= 0`, `operating_hours >= 0`, `downtime_hours >= 0` | `(plant_id, production_date)` | Reversal only |
| `customers` / `suppliers` | `(organization_id, code)` | `opening_balance >= 0` | `(organization_id, name)` | Soft deactivate |
| `sales_orders` / `sales_order_items` | `(organization_id, order_no)` | `quantity > 0`, `unit_price >= 0`, `discount >= 0` | `(plant_id, order_date)` | Cancel only |
| `dispatches` | `(organization_id, dispatch_no)` | `gross_weight_mt > tare_weight_mt`, `net_weight_mt > 0` | `(plant_id, dispatch_date)` | Reversal only |
| `invoices` / `invoice_items` | `(organization_id, invoice_no)` | `total_amount >= 0`, `paid_amount >= 0`, `paid_amount <= total_amount` | `(customer_id, status)`, `due_date` | Credit note / reversal |
| `customer_payments` / `supplier_payments` | `(organization_id, idempotency_key)` | `amount > 0` | `(party_id, payment_date)` | Reversal only |
| `accounts` | `(organization_id, code)` | `account_type IN ('asset','liability','equity','income','expense')` | `(organization_id, account_type)` | Deactivate only |
| `journal_entries` | `(source_type, source_id, posting_event)` | — | `(plant_id, entry_date DESC)` | Append-only + reversal |
| `journal_lines` | — | `(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)` | `(account_id, journal_entry_id)` | Append-only |
| `maintenance_records` | `(organization_id, record_no)` | `labour_cost >= 0`, `spare_part_cost >= 0`, `total_cost = labour_cost + spare_part_cost` | `(vehicle_id, status)`, `next_service_date` | Status/reversal |
| `notifications` | `(dedupe_key)` where active | — | `(recipient_id, is_read, created_at DESC)` | Soft dismiss |
| `attachments` | `storage_key` | `file_size_bytes > 0` | `(entity_type, entity_id)` | Authorized purge |
| `audit_logs` | — | — | `(organization_id, created_at DESC)`, `(entity_type, entity_id)` | **Append-only** (DB `REVOKE UPDATE, DELETE` in prod) |
| `idempotency_keys` | `(organization_id, scope, key)` | `key <> ''` | `expires_at` | TTL cleanup |

---

## 3. Double-Entry Balancing Enforcement

PostgreSQL cannot enforce cross-row `SUM(debit) = SUM(credit)` with a simple `CHECK` constraint alone. We enforce it at **two** layers:
1. **Service layer**: `post_journal_entry()` validates `len(lines) >= 2`, all amounts positive `Decimal`, `sum(debit) == sum(credit)`, balanced inside `transaction.atomic()`.
2. **PostgreSQL deferred constraint trigger**: `CONSTRAINT TRIGGER trg_journal_balanced AFTER INSERT OR UPDATE ON journal_lines DEFERRABLE INITIALLY DEFERRED` rejects any commit where a finalized `journal_entry` is unbalanced.

---

## 4. Database Security Posture

- Application connects using a **least-privilege DB role** (`app_rw`) — no `SUPERUSER`, no `CREATEDB`.
- In production, `REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM app_rw;` (plus separate migration role `app_migrator`).
- All sensitive timestamps use UTC; database server listens on private Docker network only (`expose`, never `ports: 0.0.0.0:5432`).
