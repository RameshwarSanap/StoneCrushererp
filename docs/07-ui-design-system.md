# UI/UX Design System — StoneCrusher ERP

**Document ID:** SC-ERP-UI-001  
**Version:** 1.0 (Phase 0 Baseline)  
**Direction:** Modern industrial enterprise ERP — clean, high-contrast, minimal, fast for field & office staff.

---

## 1. Visual Tokens & Palette

| Token | Role | Value |
|---|---|---|
| Sidebar Canvas | Left navigation rail | Slate 900 (`#0F172A`) |
| Sidebar Active | Active nav item | Slate 800 (`#1E293B`) + Amber left bar |
| Content Canvas | Main page background | Cool Gray 50 (`#F8FAFC`) |
| Surface / Card | Elevated panels, tables, modals | Pure White (`#FFFFFF`) with `1px solid #E2E8F0` |
| Primary Accent | Action buttons, highlights, active bars | Industrial Amber 600 (`#D97706`), Hover Amber 700 (`#B45309`) |
| Text Primary | Headings, KPI values | Slate 900 (`#0F172A`) |
| Text Secondary | Labels, helper text | Slate 600 (`#475569`) |
| Success | Paid, approved, stock healthy | Emerald 700 (`#047857`) on `#ECFDF5` |
| Warning | Low stock, pending review, due soon | Amber 700 (`#B45309`) on `#FFFBEB` |
| Danger | Overdue, rejected, deficit, error | Red 700 (`#B91C1C`) on `#FEF2F2` |
| Info | Draft, neutral status | Sky 700 (`#0369A1`) on `#F0F9FF` |

*Dark mode is optional via CSS variables / Tailwind `class` strategy without duplicating component logic.*

---

## 2. Typography & Indian Formatting

- **Font stack:** `Inter`, system-ui, `-apple-system`, `sans-serif`. Tabular numerals (`font-variant-numeric: tabular-nums`) mandatory on all currency, stock, weight, and table numeric columns so decimals align cleanly.
- **Currency (`en-IN`):** `₹1,25,000.00` (lakhs/crores grouping via `Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })`).
- **Dates:** `26 Dec 2026` (display in plant timezone `Asia/Kolkata`).
- **Units:** `120.000 MT`, `50.00 L`, `4,250.5 km`, `18.5 hrs`, `₹95.00/L`.

---

## 3. Navigation Architecture (Sidebar)

Grouped logically to reduce visual clutter while preserving all 21 required items:

- **Overview:** Dashboard
- **Workforce:** Employees, Attendance, Payroll, Bulk Payments
- **Fleet & Fuel:** Vehicles, Drivers, Diesel and Fuel
- **Operations:** Materials, Inventory, Production, Maintenance
- **Commercial:** Sales, Dispatch, Customers, Suppliers, Finance
- **System:** Reports, Notifications, Audit Logs, Settings

Role-based filtering hides unauthorized links; backend remains the sole security authority.

---

## 4. Standard Data Page Template

Every list/management page implements:
1. Header: Title, subtitle, active plant pill, primary `+ Add ...` button (permission-gated), `Export` action.
2. Toolbar: Debounced search input, status/date/plant filter pills, column sort control.
3. Table / Responsive Cards: Sticky header, tabular numerals, clear status badges, accessible row actions (`View`, `Edit`, `Approve`, `Reverse`).
4. Pagination Bar: Server-side count, page-size selector (`25` / `50` / `100`), prev/next.
5. States: Skeleton **Loading**, actionable **Empty State**, retryable **Error State**, **Confirmation Dialog** for approvals/reversals/deactivations, toast **Success/Error Feedback**.

---

## 5. Mobile-First Workflows

- Collapsible hamburger drawer sidebar below `1024px`.
- **Attendance Marking:** Large touch targets (`>= 44px`), single-tap P/A/HD toggle per employee, sticky bottom "Save Attendance" summary bar.
- **Fuel Entry:** Numeric keypad inputs (`inputMode="decimal"`), instant calculated total (`L × ₹/L`), clear tank/vehicle dropdowns.
- Persistent subtle offline/connectivity banner whenever `navigator.onLine === false` or API health fails; never optimistically mark financial payments as succeeded.

---

## 6. Accessibility (WCAG 2.2 AA-Oriented)

- Semantic HTML landmarks (`<header>`, `<nav>`, `<main>`, `<table>`).
- Visible keyboard focus rings (`focus-visible:ring-2 ring-amber-500`).
- Contrast ratio `>= 4.5:1` for normal text (Amber 600 text on white or dark text on Amber 400 buttons carefully verified).
- ARIA labels on icon-only buttons, `role="dialog"` with focus trap on modals, form error announcements linked via `aria-describedby`.

---

## 7. Internationalization (i18n) Architecture

- Default language: English (`en`).
- Translation key namespaces (`common`, `dashboard`, `employees`, `payroll`, `fleet`, `fuel`, `inventory`, `production`, `sales`, `finance`, `errors`) loaded via typed dictionaries (`react-i18next` in Phase 1).
- Placeholder files planned for Hindi (`hi`) and Marathi (`mr`) so UI text is never hardcoded inside business components.
