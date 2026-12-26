/**
 * Lightweight typed i18n dictionary foundation.
 * Default: English ('en'). Ready for Hindi ('hi') and Marathi ('mr') translations.
 */

export type SupportedLocale = "en" | "hi" | "mr";

export interface TranslationDictionary {
  appName: string;
  appSubtitle: string;
  offlineBanner: string;
  nav: {
    overview: string;
    workforce: string;
    fleetFuel: string;
    operations: string;
    commercial: string;
    system: string;
    dashboard: string;
    employees: string;
    attendance: string;
    payroll: string;
    salaryAdvances: string;
    salarySlips: string;
    paymentHistory: string;
    bulkPayments: string;
    vehicles: string;
    drivers: string;
    dieselFuel: string;
    materials: string;
    inventory: string;
    production: string;
    sales: string;
    dispatch: string;
    customers: string;
    suppliers: string;
    finance: string;
    maintenance: string;
    reports: string;
    notifications: string;
    auditLogs: string;
    settings: string;
  };
  status: {
    foundationTitle: string;
    foundationSubtitle: string;
    plannedLabel: string;
    liveHealth: string;
    readiness: string;
    checking: string;
    healthy: string;
    degraded: string;
    unreachable: string;
    retry: string;
  };
}

const en: TranslationDictionary = {
  appName: "StoneCrusher ERP",
  appSubtitle: "Smart Plant Management",
  offlineBanner: "You appear to be offline. Do not assume financial actions succeeded until confirmed.",
  nav: {
    overview: "Overview",
    workforce: "Workforce",
    fleetFuel: "Fleet & Fuel",
    operations: "Operations",
    commercial: "Commercial",
    system: "System",
    dashboard: "Dashboard",
    employees: "Employees",
    attendance: "Attendance",
    payroll: "Monthly Payroll",
    salaryAdvances: "Salary Advances",
    salarySlips: "Salary Slips",
    paymentHistory: "Payment History",
    bulkPayments: "Bulk Payments",
    vehicles: "Vehicles",
    drivers: "Drivers",
    dieselFuel: "Diesel & Fuel",
    materials: "Materials",
    inventory: "Inventory",
    production: "Production",
    sales: "Sales",
    dispatch: "Dispatch",
    customers: "Customers",
    suppliers: "Suppliers",
    finance: "Finance",
    maintenance: "Maintenance",
    reports: "Reports",
    notifications: "Notifications",
    auditLogs: "Audit Logs",
    settings: "Settings",
  },
  status: {
    foundationTitle: "System Foundation Ready (Phase 1)",
    foundationSubtitle:
      "Core application shell, security defaults, and live backend health probes are active. Business modules activate progressively in Phases 2–9 without placeholder or hardcoded KPIs.",
    plannedLabel: "Planned",
    liveHealth: "API Liveness",
    readiness: "Database & Cache Readiness",
    checking: "Checking…",
    healthy: "Operational",
    degraded: "Degraded",
    unreachable: "Backend unreachable",
    retry: "Re-check health",
  },
};

const dictionaries: Partial<Record<SupportedLocale, TranslationDictionary>> = {
  en,
  // hi and mr translations will be added here without touching component code.
};

export function getDictionary(locale: SupportedLocale = "en"): TranslationDictionary {
  return dictionaries[locale] ?? en;
}
