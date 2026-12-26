# User Manual — StoneCrusher ERP

**Version:** 1.0 (Initial Complete Build)  
**Defaults:** Currency `INR (₹)`, Time Zone `Asia/Kolkata`, Units `MT / L / km / hrs`

---

## 1. Signing In & Security

1. Navigate to your plant's HTTPS URL. You will land on the **Sign In** screen.
2. Enter your authorized email and password (minimum 12 characters).
3. If Two-Factor Authentication (MFA) is enabled, enter your 6-digit authenticator code or a single-use recovery code.
4. Use **Settings → Two-Factor Authentication** to enable TOTP MFA for Owner/Admin accounts. Save your 8 recovery codes offline — they are shown only once.
5. **Tip:** After 5 consecutive failed logins, an account locks automatically for 15 minutes.

## 2. Role Quick-Start Guide

| Role | Typical Daily Workflow |
|---|---|
| **Owner** | Monitor Executive Dashboard, approve payroll & financial transactions, manage users/plants, inspect Audit Logs, export financial reports |
| **Plant Manager** | Manage employees & fleet, approve attendance corrections, production entries, weighbridge dispatches, and maintenance |
| **Accountant** | Generate monthly payroll drafts, record partial/bulk payments, manage invoices/AR/AP, record income & expenses, generate financial reports |
| **Supervisor** | Mark mobile bulk attendance, log daily production, dispense diesel from tank, submit weighbridge dispatches, report breakdowns |
| **Data Entry Operator** | Create permitted draft operational records (no approvals, no financial totals) |
| **Auditor (Read-Only)** | View authorized records, Audit Logs, and export permitted reports |

## 3. Core Workflows

- **Attendance (Mobile-Friendly):** Open **Attendance**, choose the date, tap `P` / `A` / `HD` / `PL` / `WO` + optional overtime hours, and press **Save Attendance** on the bottom bar. Once payroll is finalized for a month, entries lock automatically; use **Correction Requests** for audited adjustments.
- **Payroll & Bulk Payments:** In **Payroll**, create a period, click **Generate / Refresh Drafts** (uses exact historical wage rates), review, and approve. In **Bulk Payments**, check pending balances, verify the total, review the **Confirmation Dialog**, and confirm. **Note:** Recording a payment does *not* transfer money through any bank or UPI app.
- **Diesel & Fuel:** Record bulk refills as **Tank Purchase** (adds inventory asset) and vehicle fills as **Internal Dispense** (deducts tank & records expense once). Lower odometer readings are flagged neutrally as **Review** for manual check.
- **Production & Dispatch:** Approve production entries to add finished MT into yard stock. Record weighbridge **Gross** and **Tare** weights on dispatches (`Net = Gross − Tare`). Approval prevents negative stock.
- **Reports:** Open **Reports**, preview any authorized report, and export **Excel (`.xlsx`)** (formula-injection protected) or **PDF (`.pdf`)**.
