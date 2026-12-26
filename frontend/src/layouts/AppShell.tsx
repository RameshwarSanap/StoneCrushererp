import { type ReactNode, useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bell,
  CalendarCheck,
  Factory,
  FileText,
  Fuel,
  HandCoins,
  HardHat,
  History,
  IndianRupee,
  LayoutDashboard,
  LogOut,
  Menu,
  ScrollText,
  Settings,
  ShoppingCart,
  Store,
  Truck,
  UserCheck,
  Users,
  Wallet,
  X,
} from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { ConnectivityBanner } from "@/components/ConnectivityBanner";
import { cn } from "@/utils/cn";
import { getDictionary } from "@/utils/i18n";

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  perm?: string;
}

interface NavGroup {
  heading: string;
  items: NavItem[];
}

export function AppShell({ children }: { children: ReactNode }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const { user, activePlant, setActivePlant, hasPermission, logout } = useAuth();
  const t = getDictionary("en");

  const navGroups: NavGroup[] = [
    {
      heading: t.nav.overview,
      items: [{ to: "/", label: t.nav.dashboard, icon: LayoutDashboard }],
    },
    {
      heading: t.nav.workforce,
      items: [
        { to: "/employees", label: t.nav.employees, icon: Users, perm: "employees.view" },
        { to: "/attendance", label: t.nav.attendance, icon: CalendarCheck, perm: "attendance.view" },
        { to: "/salary-advances", label: t.nav.salaryAdvances, icon: HandCoins, perm: "payroll.view" },
        { to: "/payroll", label: t.nav.payroll, icon: Wallet, perm: "payroll.view" },
        { to: "/salary-slips", label: t.nav.salarySlips, icon: FileText, perm: "payroll.view" },
        { to: "/payment-history", label: t.nav.paymentHistory, icon: History, perm: "payroll.view" },
      ],
    },
    {
      heading: t.nav.fleetFuel,
      items: [
        { to: "/vehicles", label: t.nav.vehicles, icon: Truck, perm: "fleet.view" },
        { to: "/drivers", label: t.nav.drivers, icon: UserCheck, perm: "fleet.view" },
        { to: "/fuel", label: t.nav.dieselFuel, icon: Fuel, perm: "fuel.view" },
      ],
    },
    {
      heading: t.nav.commercial,
      items: [
        { to: "/sales", label: t.nav.sales, icon: ShoppingCart, perm: "sales.view" },
        { to: "/dispatch", label: t.nav.dispatch, icon: HardHat, perm: "sales.view" },
        { to: "/customers", label: t.nav.customers, icon: Store, perm: "sales.view" },
        { to: "/suppliers", label: t.nav.suppliers, icon: Activity, perm: "sales.view" },
        { to: "/finance", label: t.nav.finance, icon: IndianRupee, perm: "finance.view" },
      ],
    },
    {
      heading: t.nav.system,
      items: [
        { to: "/reports", label: t.nav.reports, icon: BarChart3, perm: "reports.ops" },
        { to: "/notifications", label: t.nav.notifications, icon: Bell, perm: "notifications.ops" },
        { to: "/audit-logs", label: t.nav.auditLogs, icon: ScrollText, perm: "audit.view" },
        { to: "/settings", label: t.nav.settings, icon: Settings },
      ],
    },
  ];

  const visibleGroups = navGroups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => !item.perm || hasPermission(item.perm)),
    }))
    .filter((group) => group.items.length > 0);

  return (
    <div className="flex min-h-screen bg-slate-50">
      {sidebarOpen && (
        <button
          type="button"
          aria-label="Close navigation menu"
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-30 bg-slate-900/50 lg:hidden"
        />
      )}

      <aside
        aria-label="Primary navigation"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-sidebar text-slate-200 transition-transform duration-200 lg:static lg:translate-x-0",
          sidebarOpen ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-sidebar-border px-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-amber-600 text-white">
              <Factory className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <div className="text-sm font-semibold leading-tight text-white">{t.appName}</div>
              <div className="text-[11px] leading-tight text-slate-400">
                {user?.organization?.name ?? t.appSubtitle}
              </div>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close sidebar"
            onClick={() => setSidebarOpen(false)}
            className="rounded p-1 text-slate-400 hover:text-white lg:hidden"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4">
          {visibleGroups.map((group) => (
            <div key={group.heading} className="mb-5">
              <div className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                {group.heading}
              </div>
              <ul className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.to}>
                      <NavLink
                        to={item.to}
                        end={item.to === "/"}
                        onClick={() => setSidebarOpen(false)}
                        className={({ isActive }) =>
                          cn(
                            "flex items-center gap-2.5 rounded-md border-l-2 px-2.5 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500",
                            isActive
                              ? "border-amber-500 bg-sidebar-hover text-white"
                              : "border-transparent text-slate-300 hover:bg-sidebar-hover hover:text-white",
                          )
                        }
                      >
                        <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                        <span>{item.label}</span>
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="border-t border-sidebar-border px-4 py-3 text-xs text-slate-400">
          <div className="truncate font-medium text-slate-200">{user?.full_name}</div>
          <div className="truncate">{user?.email}</div>
          <div className="mt-1 text-[11px]">INR (₹) • Asia/Kolkata</div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <ConnectivityBanner />
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white px-4 lg:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setSidebarOpen(true)}
              className="rounded-md p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            {user && user.plants.length > 0 && (
              <label className="flex items-center gap-2 text-xs text-slate-600">
                <span className="hidden sm:inline">Plant:</span>
                <select
                  aria-label="Select active plant"
                  value={activePlant?.id ?? ""}
                  onChange={(e) => {
                    const match = user.plants.find((p) => p.id === e.target.value);
                    if (match) setActivePlant(match);
                  }}
                  className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 focus:border-amber-500 focus:outline-none"
                >
                  {user.plants.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.code} — {p.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void logout()}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              Sign out
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6">{children}</main>
      </div>
    </div>
  );
}
