import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "@/app/AuthContext";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest } from "@/services/api";
import { formatINR, formatQuantity } from "@/utils/format";

interface DashboardSummary {
  as_of_date: string;
  operational: {
    active_employees: number;
    present_today: number;
    absent_today: number;
    today_production_mt: string;
    monthly_production_mt: string;
    diesel_consumed_today_l: string;
    active_vehicles: number;
    vehicles_under_maintenance: number;
    low_stock_alerts: number;
    upcoming_maintenance_alerts: number;
  };
  charts: {
    production_trend: Array<{ date: string; quantity_mt: string }>;
    diesel_trend: Array<{ date: string; litres: string }>;
    material_stock: Array<{ material: string; quantity_mt: string }>;
  };
  financial: {
    pending_salaries: string;
    total_salary_paid: string;
    monthly_diesel_expense: string;
    today_cash_in: string;
    today_cash_out: string;
    operating_cash_surplus_deficit: string;
    revenue_accrued: string;
    expenses_accrued: string;
    customer_receivables: string;
    supplier_payables: string;
  } | null;
  recent_transactions: Array<{
    id: string;
    entry_no: string;
    entry_date: string;
    description: string;
    status: string;
  }>;
}

export function DashboardPage() {
  const { activePlant } = useAuth();

  const query = useQuery({
    queryKey: ["dashboard-summary", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<DashboardSummary>(`/dashboard/summary/${qs}`);
    },
    retry: false,
  });

  if (query.isPending) {
    return <p className="py-10 text-center text-sm text-slate-500">Loading live dashboard…</p>;
  }
  if (query.isError) {
    return (
      <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-700">
        {query.error instanceof ApiError ? query.error.message : "Could not load dashboard."}
      </div>
    );
  }

  const { operational: op, financial: fin, charts, recent_transactions } = query.data;
  const prodChartData = charts.production_trend.map((d) => ({
    date: d.date.slice(5),
    mt: Number(d.quantity_mt),
  }));
  const stockChartData = charts.material_stock.map((d) => ({
    material: d.material,
    mt: Number(d.quantity_mt),
  }));

  const opsCards = [
    { label: "Active Employees", value: String(op.active_employees), to: "/employees" },
    { label: "Present Today", value: String(op.present_today), to: "/attendance" },
    { label: "Absent Today", value: String(op.absent_today), to: "/attendance" },
    { label: "Today's Production", value: formatQuantity(op.today_production_mt, "MT", 1), to: "/production" },
    { label: "Monthly Production", value: formatQuantity(op.monthly_production_mt, "MT", 1), to: "/production" },
    { label: "Diesel Today", value: formatQuantity(op.diesel_consumed_today_l, "L", 1), to: "/fuel" },
    { label: "Active Vehicles", value: String(op.active_vehicles), to: "/vehicles" },
    { label: "Low-Stock Alerts", value: String(op.low_stock_alerts), to: "/inventory" },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Executive Dashboard</h1>
        <p className="text-sm text-slate-600">
          Live authorized database totals for {activePlant?.name ?? "assigned plants"} as of{" "}
          {query.data.as_of_date}.
        </p>
      </div>

      {/* Operational KPIs */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {opsCards.map((c) => (
          <Link key={c.label} to={c.to} className="block focus-visible:outline-none">
            <Card className="transition-colors hover:border-amber-400">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs font-medium text-slate-500">{c.label}</CardTitle>
              </CardHeader>
              <CardContent className="tabular-nums text-2xl font-semibold text-slate-900">
                {c.value}
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      {/* Financial KPIs (role-restricted: null for Supervisors/Data Entry) */}
      {fin && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Link to="/payroll">
            <Card className="border-amber-200 hover:border-amber-400">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs text-slate-500">Pending Salaries</CardTitle>
              </CardHeader>
              <CardContent className="tabular-nums text-xl font-semibold text-amber-800">
                {formatINR(fin.pending_salaries)}
              </CardContent>
            </Card>
          </Link>
          <Link to="/sales">
            <Card className="hover:border-amber-400">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs text-slate-500">Customer Receivables</CardTitle>
              </CardHeader>
              <CardContent className="tabular-nums text-xl font-semibold text-slate-900">
                {formatINR(fin.customer_receivables)}
              </CardContent>
            </Card>
          </Link>
          <Link to="/suppliers">
            <Card className="hover:border-amber-400">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs text-slate-500">Supplier Payables</CardTitle>
              </CardHeader>
              <CardContent className="tabular-nums text-xl font-semibold text-red-700">
                {formatINR(fin.supplier_payables)}
              </CardContent>
            </Card>
          </Link>
          <Link to="/finance">
            <Card className="hover:border-amber-400">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs text-slate-500">
                  Operating Cash Surplus / Deficit
                </CardTitle>
              </CardHeader>
              <CardContent className="tabular-nums text-xl font-semibold text-emerald-700">
                {formatINR(fin.operating_cash_surplus_deficit)}
              </CardContent>
            </Card>
          </Link>
        </div>
      )}

      {/* Charts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm text-slate-700">Production Trend (MT)</CardTitle>
          </CardHeader>
          <CardContent className="h-64">
            {prodChartData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={prodChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" fontSize={12} />
                  <YAxis fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="mt" fill="#d97706" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <p className="flex h-full items-center justify-center text-sm text-slate-500">
                No approved production data in selected range.
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-sm text-slate-700">Material Stock On Hand (MT)</CardTitle>
          </CardHeader>
          <CardContent className="h-64">
            {stockChartData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stockChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="material" fontSize={11} />
                  <YAxis fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="mt" fill="#0f172a" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <p className="flex h-full items-center justify-center text-sm text-slate-500">
                No stock balances recorded yet.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      {fin && recent_transactions.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm text-slate-700">Recent Ledger Entries</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="divide-y divide-slate-100 text-sm">
              {recent_transactions.map((t) => (
                <li key={t.id} className="flex items-center justify-between py-2">
                  <div>
                    <span className="font-mono text-xs text-slate-500">{t.entry_no}</span>{" "}
                    <span className="text-slate-800">{t.description}</span>
                  </div>
                  <span className="text-xs text-slate-500">{t.entry_date}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
