import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, History, RotateCcw, Search, X } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface PaymentRow {
  id: string;
  employee: string;
  employee_code: string;
  employee_name: string;
  payment_date: string;
  amount: string;
  payment_method: string;
  reference_no: string;
  status: string;
  reason: string;
}

interface EmployeeLite {
  id: string;
  employee_code: string;
  full_name: string;
  designation_name?: string;
}

interface PayableSummary {
  total_approved_payable: string;
  total_paid_to_date: string;
  total_pending_to_date: string;
  pending_by_employee: Record<string, string>;
}

const METHOD_LABEL: Record<string, string> = {
  cash: "Cash",
  upi: "UPI",
  bank_transfer: "Bank Transfer",
  cheque: "Cheque",
};

export function PaymentHistoryPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();

  const [search, setSearch] = useState("");
  const [filterMethod, setFilterMethod] = useState("");
  const [reversing, setReversing] = useState<PaymentRow | null>(null);
  const [reverseReason, setReverseReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const canApprove = hasPermission("payments.approve");

  const query = useQuery({
    queryKey: ["payment-history", activePlant?.id, search, filterMethod],
    queryFn: () => {
      const params = new URLSearchParams({ page_size: "200" });
      if (activePlant?.id) params.set("plant", activePlant.id);
      if (search.trim()) params.set("search", search.trim());
      if (filterMethod) params.set("payment_method", filterMethod);
      return apiRequest<PaginatedResponse<PaymentRow>>(`/payroll/payments/?${params.toString()}`);
    },
    retry: false,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "payment-history-roster", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id
        ? `?plant=${activePlant.id}&is_active=true&page_size=200`
        : "?is_active=true&page_size=200";
      return apiRequest<PaginatedResponse<EmployeeLite>>(`/employees/${qs}`);
    },
    retry: false,
  });

  const summaryQuery = useQuery({
    queryKey: ["payroll-payable-summary", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<PayableSummary>(`/payroll/records/payable-summary/${qs}`);
    },
    retry: false,
  });

  const reverseMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/payroll/payments/${reversing!.id}/reverse/`, {
        method: "POST",
        body: { reason: reverseReason.trim() },
      }),
    onSuccess: async () => {
      setReversing(null);
      setReverseReason("");
      setMsg("Payment reversed via compensating entry. Pending salary balance restored.");
      setErr(null);
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["payment-history"] }),
        qc.invalidateQueries({ queryKey: ["payroll-records"] }),
        qc.invalidateQueries({ queryKey: ["payroll-payable-summary"] }),
        qc.invalidateQueries({ queryKey: ["salary-slips"] }),
      ]);
    },
    onError: (e) => setErr(e instanceof ApiError ? e.message : "Failed to reverse payment."),
  });

  // Aggregate confirmed payments per employee so Payment Done & Payment Type show clearly
  const paidStatsByEmp = useMemo(() => {
    const map = new Map<
      string,
      { paid: number; lastDate: string; methods: Set<string>; count: number }
    >();
    for (const p of query.data?.results ?? []) {
      if (p.status !== "confirmed") continue;
      const cur = map.get(p.employee) ?? {
        paid: 0,
        lastDate: "",
        methods: new Set<string>(),
        count: 0,
      };
      cur.paid += Number(p.amount || 0);
      cur.methods.add(p.payment_method);
      cur.count += 1;
      if (!cur.lastDate || p.payment_date > cur.lastDate) cur.lastDate = p.payment_date;
      map.set(p.employee, cur);
    }
    return map;
  }, [query.data]);

  const filteredEmployees = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (employeesQuery.data?.results ?? []).filter((e) => {
      if (!q) return true;
      return (
        e.full_name.toLowerCase().includes(q) ||
        e.employee_code.toLowerCase().includes(q) ||
        (e.designation_name?.toLowerCase().includes(q) ?? false)
      );
    });
  }, [employeesQuery.data, search]);

  const summary = summaryQuery.data;
  const paidEmployeesCount = paidStatsByEmp.size;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <History className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Payment History
        </h1>
        <p className="text-sm text-slate-600">
          Shows every employee&apos;s payment status (<strong>Payment Done</strong> / Pending),
          payment type (Cash, UPI, Bank Transfer, Cheque), and auditable reversals.
        </p>
      </div>

      {/* Summary KPI Cards */}
      <div className="grid gap-3 sm:grid-cols-3">
        <Card className="border-emerald-200 bg-emerald-50">
          <CardContent className="p-4">
            <p className="text-[11px] font-semibold uppercase text-emerald-900">
              Total Paid To Date
            </p>
            <p className="mt-1 tabular-nums text-2xl font-bold text-emerald-950">
              {formatINR(summary?.total_paid_to_date ?? "0.00")}
            </p>
            <p className="text-xs text-emerald-800">
              {paidEmployeesCount} employee(s) payment done
            </p>
          </CardContent>
        </Card>
        <Card className="border-amber-200 bg-amber-50">
          <CardContent className="p-4">
            <p className="text-[11px] font-semibold uppercase text-amber-900">
              Total Pending To Date
            </p>
            <p className="mt-1 tabular-nums text-2xl font-bold text-amber-950">
              {formatINR(summary?.total_pending_to_date ?? "0.00")}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-[11px] font-semibold uppercase text-slate-500">
              Total Finalized Salary
            </p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-slate-900">
              {formatINR(summary?.total_approved_payable ?? "0.00")}
            </p>
          </CardContent>
        </Card>
      </div>

      {msg && (
        <div
          role="status"
          className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
        >
          <span>{msg}</span>
          <button type="button" onClick={() => setMsg(null)} aria-label="Dismiss">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
      {err && (
        <div
          role="alert"
          className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700"
        >
          {err}
        </div>
      )}

      {/* Employee-wise Payment Status Overview (all active employees visible!) */}
      <Card>
        <CardHeader className="flex flex-col gap-3 pb-3 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="text-sm text-slate-600">
            Employee Payment Status ({filteredEmployees.length})
          </CardTitle>
          <div className="flex flex-wrap gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input
                type="search"
                placeholder="Search employee or ref…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="rounded-md border border-slate-300 py-1.5 pl-9 pr-3 text-sm"
              />
            </div>
            <select
              aria-label="Filter payment method"
              value={filterMethod}
              onChange={(e) => setFilterMethod(e.target.value)}
              className="rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            >
              <option value="">All methods</option>
              <option value="cash">Cash</option>
              <option value="upi">UPI</option>
              <option value="bank_transfer">Bank Transfer</option>
              <option value="cheque">Cheque</option>
            </select>
          </div>
        </CardHeader>
        <CardContent>
          {employeesQuery.isPending ? (
            <p className="py-6 text-center text-sm text-slate-500">Loading employees…</p>
          ) : filteredEmployees.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Employee</th>
                    <th className="py-2 pr-3">Payment Status</th>
                    <th className="py-2 pr-3">Payment Type</th>
                    <th className="py-2 pr-3">Total Paid</th>
                    <th className="py-2 pr-3">Pending Balance</th>
                    <th className="py-2">Last Payment Date</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredEmployees.map((emp) => {
                    const st = paidStatsByEmp.get(emp.id);
                    const pendingVal = Number(summary?.pending_by_employee[emp.id] ?? "0");
                    const isDone = Boolean(st && st.paid > 0 && pendingVal <= 0);
                    const isPartial = Boolean(st && st.paid > 0 && pendingVal > 0);
                    const methods = st ? Array.from(st.methods) : [];

                    return (
                      <tr key={emp.id} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3">
                          <div className="font-medium text-slate-900">{emp.full_name}</div>
                          <div className="font-mono text-xs text-slate-500">
                            {emp.employee_code}
                            {emp.designation_name ? ` · ${emp.designation_name}` : ""}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3">
                          {isDone ? (
                            <Badge variant="success" className="inline-flex items-center gap-1">
                              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                              Payment Done
                            </Badge>
                          ) : isPartial ? (
                            <Badge variant="info">Partially Paid</Badge>
                          ) : pendingVal > 0 ? (
                            <Badge variant="warning">Pending</Badge>
                          ) : (
                            <Badge variant="neutral">Unpaid / Draft</Badge>
                          )}
                        </td>
                        <td className="py-2.5 pr-3">
                          {methods.length > 0 ? (
                            <div className="flex flex-wrap gap-1">
                              {methods.map((m) => (
                                <Badge key={m} variant="info">
                                  {METHOD_LABEL[m] ?? m.replace("_", " ")}
                                </Badge>
                              ))}
                            </div>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3 font-semibold text-emerald-700">
                          {formatINR(st?.paid ?? 0)}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3 font-semibold text-amber-800">
                          {formatINR(pendingVal)}
                        </td>
                        <td className="py-2.5 text-slate-600">{st?.lastDate || "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-6 text-center text-sm text-slate-500">No active employees found.</p>
          )}
        </CardContent>
      </Card>

      {/* Detailed Payment Transactions Ledger */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">
            Recorded Payment Transactions ({query.data?.count ?? 0})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {query.isPending ? (
            <p className="py-8 text-center text-sm text-slate-500">Loading payments…</p>
          ) : query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Date</th>
                    <th className="py-2 pr-3">Employee</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Payment Type</th>
                    <th className="py-2 pr-3">Reference</th>
                    <th className="py-2 pr-3">Status</th>
                    {canApprove && <th className="py-2 text-right">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((p) => (
                    <tr key={p.id}>
                      <td className="py-2.5 pr-3">{p.payment_date}</td>
                      <td className="py-2.5 pr-3">
                        <div className="font-medium text-slate-900">{p.employee_name}</div>
                        <div className="font-mono text-xs text-slate-500">{p.employee_code}</div>
                      </td>
                      <td className="tabular-nums py-2.5 pr-3 font-semibold">
                        {formatINR(p.amount)}
                      </td>
                      <td className="py-2.5 pr-3">
                        <Badge variant="info">
                          {METHOD_LABEL[p.payment_method] ?? p.payment_method.replace("_", " ")}
                        </Badge>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-xs">{p.reference_no || "—"}</td>
                      <td className="py-2.5 pr-3">
                        {p.status === "confirmed" ? (
                          <Badge variant="success" className="inline-flex items-center gap-1">
                            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                            Payment Done
                          </Badge>
                        ) : (
                          <Badge variant="neutral">{p.status}</Badge>
                        )}
                      </td>
                      {canApprove && (
                        <td className="py-2.5 text-right">
                          {p.status === "confirmed" && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => setReversing(p)}
                            >
                              <RotateCcw className="h-3.5 w-3.5" />
                              Reverse
                            </Button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">
              No salary payments recorded yet. Pay an employee from Monthly Payroll, Salary Slips,
              or Bulk Payments to see <strong>Payment Done</strong> and the payment type here.
            </p>
          )}
        </CardContent>
      </Card>

      {reversing && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader>
              <CardTitle className="text-base">
                Reverse Payment ({formatINR(reversing.amount)})
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-slate-600">
                Creates an auditable compensating reversal journal entry and restores pending
                salary balance for <strong>{reversing.employee_name}</strong>.
              </p>
              <input
                value={reverseReason}
                onChange={(e) => setReverseReason(e.target.value)}
                placeholder="Reason for reversal (required)"
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setReversing(null)}>
                  Cancel
                </Button>
                <Button
                  className="bg-red-600 hover:bg-red-700"
                  disabled={!reverseReason.trim() || reverseMutation.isPending}
                  onClick={() => reverseMutation.mutate()}
                >
                  Confirm reverse
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
