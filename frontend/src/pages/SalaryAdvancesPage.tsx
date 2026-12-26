import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileDown, HandCoins, Plus, Search, X } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { SearchableSelect } from "@/components/SearchableSelect";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest, generateIdempotencyKey } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface EmployeeLite {
  id: string;
  employee_code: string;
  full_name: string;
  designation_name?: string;
}

interface AdvanceRow {
  id: string;
  advance_no: string;
  employee: string;
  employee_code: string;
  employee_name: string;
  advance_date: string;
  amount: string;
  recovered_amount: string;
  remaining_amount: string;
  payment_method: string;
  reference_no: string;
  reason: string;
  status: string;
  recovery_status: string;
}

interface AdvanceSummary {
  count: number;
  total_advance_paid: string;
  total_advance_recovered: string;
  outstanding_advance_balance: string;
}

const QUICK_AMOUNTS = ["100", "200", "500", "1000", "2000"];

export function SalaryAdvancesPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();

  const [search, setSearch] = useState("");
  const [filterStatus, setFilterStatus] = useState("");
  const [showForm, setShowForm] = useState(false);

  const [employeeId, setEmployeeId] = useState("");
  const [advanceDate, setAdvanceDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [amount, setAmount] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("cash");
  const [referenceNo, setReferenceNo] = useState("");
  const [reason, setReason] = useState("");
  const [idempKey, setIdempKey] = useState("");

  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canManage = hasPermission("payroll.manage");

  const summaryQuery = useQuery({
    queryKey: ["advances-summary", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<AdvanceSummary>(`/payroll/advances/summary/${qs}`);
    },
    retry: false,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "advance-options", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id
        ? `?plant=${activePlant.id}&is_active=true&page_size=200`
        : "?is_active=true&page_size=200";
      return apiRequest<PaginatedResponse<EmployeeLite>>(`/employees/${qs}`);
    },
    retry: false,
  });

  const listQuery = useQuery({
    queryKey: ["salary-advances", activePlant?.id, search, filterStatus],
    queryFn: () => {
      const params = new URLSearchParams({ page_size: "100" });
      if (activePlant?.id) params.set("plant", activePlant.id);
      if (search.trim()) params.set("search", search.trim());
      if (filterStatus) params.set("status", filterStatus);
      return apiRequest<PaginatedResponse<AdvanceRow>>(`/payroll/advances/?${params.toString()}`);
    },
    retry: false,
  });

  const empOptions = useMemo(
    () =>
      (employeesQuery.data?.results ?? []).map((e) => ({
        value: e.id,
        label: e.full_name,
        sublabel: e.employee_code,
        badge: e.designation_name,
      })),
    [employeesQuery.data],
  );

  const createMutation = useMutation({
    mutationFn: (key: string) =>
      apiRequest<AdvanceRow>("/payroll/advances/", {
        method: "POST",
        idempotencyKey: key,
        body: {
          employee: employeeId,
          advance_date: advanceDate,
          amount,
          payment_method: paymentMethod,
          reference_no: referenceNo.trim(),
          reason: reason.trim(),
        },
      }),
    onSuccess: async (res) => {
      setShowForm(false);
      setAmount("");
      setReferenceNo("");
      setReason("");
      setIdempKey("");
      setErrorMsg(null);
      setSuccessMsg(
        `Recorded advance ${res.advance_no} (${formatINR(res.amount)}) for ${res.employee_name}.`,
      );
      await qc.invalidateQueries({ queryKey: ["salary-advances"] });
      await qc.invalidateQueries({ queryKey: ["advances-summary"] });
      await qc.invalidateQueries({ queryKey: ["payroll-records"] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to record advance.");
    },
  });

  const openForm = (preselectEmpId = "") => {
    setIdempKey(generateIdempotencyKey());
    if (preselectEmpId) setEmployeeId(preselectEmpId);
    setErrorMsg(null);
    setSuccessMsg(null);
    setShowForm(true);
  };

  // Aggregate real advance totals per employee from advance history
  const advanceByEmp = useMemo(() => {
    const map = new Map<string, { paid: number; recovered: number; outstanding: number; count: number }>();
    for (const adv of listQuery.data?.results ?? []) {
      if (adv.status === "cancelled") continue;
      const cur = map.get(adv.employee) ?? { paid: 0, recovered: 0, outstanding: 0, count: 0 };
      cur.paid += Number(adv.amount || 0);
      cur.recovered += Number(adv.recovered_amount || 0);
      cur.outstanding += Number(adv.remaining_amount || 0);
      cur.count += 1;
      map.set(adv.employee, cur);
    }
    return map;
  }, [listQuery.data]);

  const filteredRoster = useMemo(() => {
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

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <HandCoins className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Salary Advances
          </h1>
          <p className="text-sm text-slate-600">
            Record mid-month advances (₹100, ₹200, ₹500, ₹1,000…) automatically recovered in
            monthly payroll.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href="/api/v1/payroll/advances/export/?export_format=xlsx"
            className="inline-flex h-9 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <FileDown className="h-3.5 w-3.5" />
            Excel
          </a>
          <a
            href="/api/v1/payroll/advances/export/?export_format=pdf"
            className="inline-flex h-9 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <FileDown className="h-3.5 w-3.5" />
            PDF
          </a>
          {canManage && (
            <Button onClick={() => openForm()} disabled={!activePlant}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Record advance
            </Button>
          )}
        </div>
      </div>

      {/* Summary KPI Cards */}
      <div className="grid gap-3 sm:grid-cols-3">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Total Advance Paid</p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-slate-900">
              {summary ? formatINR(summary.total_advance_paid) : "—"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Total Recovered</p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-emerald-700">
              {summary ? formatINR(summary.total_advance_recovered) : "—"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Outstanding Balance</p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-amber-700">
              {summary ? formatINR(summary.outstanding_advance_balance) : "—"}
            </p>
          </CardContent>
        </Card>
      </div>

      {successMsg && (
        <div
          role="status"
          className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
        >
          <span>{successMsg}</span>
          <button type="button" onClick={() => setSuccessMsg(null)} aria-label="Dismiss">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700"
        >
          <span>{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} aria-label="Dismiss">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {showForm && canManage && (
        <Card className="border-amber-200">
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="text-base">Record Salary Advance</CardTitle>
            <Button variant="ghost" size="sm" onClick={() => setShowForm(false)}>
              <X className="h-4 w-4" />
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <SearchableSelect
                id="adv-emp"
                label="Employee *"
                placeholder="Select employee…"
                searchPlaceholder="Search name or code…"
                options={empOptions}
                value={employeeId}
                onChange={setEmployeeId}
              />
              <div>
                <label htmlFor="adv-date" className="block text-xs font-medium text-slate-700">
                  Payment date *
                </label>
                <input
                  id="adv-date"
                  type="date"
                  value={advanceDate}
                  onChange={(e) => setAdvanceDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="adv-method" className="block text-xs font-medium text-slate-700">
                  Payment method
                </label>
                <select
                  id="adv-method"
                  value={paymentMethod}
                  onChange={(e) => setPaymentMethod(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="cash">Cash</option>
                  <option value="upi">UPI (recorded)</option>
                  <option value="bank_transfer">Bank Transfer (recorded)</option>
                  <option value="cheque">Cheque</option>
                </select>
              </div>
              <div>
                <label htmlFor="adv-amount" className="block text-xs font-medium text-slate-700">
                  Advance amount (₹) *
                </label>
                <input
                  id="adv-amount"
                  type="number"
                  min="1"
                  step="0.01"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  placeholder="500.00"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="adv-ref" className="block text-xs font-medium text-slate-700">
                  Reference number (optional)
                </label>
                <input
                  id="adv-ref"
                  value={referenceNo}
                  onChange={(e) => setReferenceNo(e.target.value)}
                  placeholder="UTR / Voucher"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="adv-reason" className="block text-xs font-medium text-slate-700">
                  Reason (optional)
                </label>
                <input
                  id="adv-reason"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Personal / Fuel / Medical"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-slate-500">Quick amount:</span>
              {QUICK_AMOUNTS.map((amt) => (
                <button
                  key={amt}
                  type="button"
                  onClick={() => setAmount(amt)}
                  className={`rounded-md border px-3 py-1 text-xs font-semibold ${
                    amount === amt
                      ? "border-amber-600 bg-amber-600 text-white"
                      : "border-slate-300 bg-white text-slate-700 hover:bg-amber-50"
                  }`}
                >
                  ₹{Number(amt).toLocaleString("en-IN")}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <Button
                disabled={!employeeId || !amount || Number(amount) <= 0 || createMutation.isPending}
                onClick={() => createMutation.mutate(idempKey || generateIdempotencyKey())}
              >
                {createMutation.isPending ? "Recording…" : "Save advance"}
              </Button>
              <Button variant="outline" onClick={() => setShowForm(false)}>
                Cancel
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* All Employees Advance Summary (same active roster as Employees & Attendance) */}
      <Card>
        <CardHeader className="flex flex-col gap-3 pb-3 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="text-sm text-slate-600">
            All Employees ({filteredRoster.length})
          </CardTitle>
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="search"
              aria-label="Search advances"
              placeholder="Search employee or ID…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="rounded-md border border-slate-300 py-1.5 pl-9 pr-3 text-sm"
            />
          </div>
        </CardHeader>
        <CardContent>
          {employeesQuery.isPending ? (
            <p className="py-6 text-center text-sm text-slate-500">Loading employees…</p>
          ) : filteredRoster.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">No matching active employees.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Employee</th>
                    <th className="py-2 pr-3">Designation</th>
                    <th className="py-2 pr-3">Total Advance</th>
                    <th className="py-2 pr-3">Recovered</th>
                    <th className="py-2 pr-3">Outstanding</th>
                    {canManage && <th className="py-2 text-right">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredRoster.map((emp) => {
                    const stats = advanceByEmp.get(emp.id) ?? {
                      paid: 0,
                      recovered: 0,
                      outstanding: 0,
                      count: 0,
                    };
                    return (
                      <tr key={emp.id} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3">
                          <div className="font-medium text-slate-900">{emp.full_name}</div>
                          <div className="font-mono text-xs text-slate-500">
                            {emp.employee_code}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-slate-600">
                          {emp.designation_name || "Staff"}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3">
                          {formatINR(stats.paid)}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3 text-emerald-700">
                          {formatINR(stats.recovered)}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3 font-semibold text-amber-800">
                          {formatINR(stats.outstanding)}
                        </td>
                        {canManage && (
                          <td className="py-2.5 text-right">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openForm(emp.id)}
                            >
                              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                              Give Advance
                            </Button>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-col gap-3 pb-3 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="text-sm text-slate-600">
            Advance History ({listQuery.data?.count ?? 0})
          </CardTitle>
          <select
            aria-label="Filter advance status"
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          >
            <option value="">All statuses</option>
            <option value="approved">Unrecovered</option>
            <option value="partially_recovered">Partially Recovered</option>
            <option value="recovered">Recovered</option>
          </select>
        </CardHeader>
        <CardContent>
          {listQuery.isPending ? (
            <p className="py-8 text-center text-sm text-slate-500">Loading advances…</p>
          ) : listQuery.data && listQuery.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Advance ID</th>
                    <th className="py-2 pr-3">Date</th>
                    <th className="py-2 pr-3">Employee</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Recovered</th>
                    <th className="py-2 pr-3">Outstanding</th>
                    <th className="py-2 pr-3">Method</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 text-right">Receipt</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {listQuery.data.results.map((adv) => (
                    <tr key={adv.id} className="hover:bg-slate-50">
                      <td className="py-2.5 pr-3 font-mono text-xs">{adv.advance_no}</td>
                      <td className="py-2.5 pr-3">{adv.advance_date}</td>
                      <td className="py-2.5 pr-3">
                        <div className="font-medium text-slate-900">{adv.employee_name}</div>
                        <div className="font-mono text-xs text-slate-500">
                          {adv.employee_code}
                        </div>
                      </td>
                      <td className="tabular-nums py-2.5 pr-3 font-medium">
                        {formatINR(adv.amount)}
                      </td>
                      <td className="tabular-nums py-2.5 pr-3 text-emerald-700">
                        {formatINR(adv.recovered_amount)}
                      </td>
                      <td className="tabular-nums py-2.5 pr-3 font-semibold text-amber-800">
                        {formatINR(adv.remaining_amount)}
                      </td>
                      <td className="py-2.5 pr-3 capitalize">
                        {adv.payment_method.replace("_", " ")}
                      </td>
                      <td className="py-2.5 pr-3">
                        <Badge
                          variant={
                            adv.recovery_status === "recovered"
                              ? "success"
                              : adv.recovery_status === "partially_recovered"
                                ? "info"
                                : "warning"
                          }
                        >
                          {adv.recovery_status.replace("_", " ")}
                        </Badge>
                      </td>
                      <td className="py-2.5 text-right">
                        <a
                          href={`/api/v1/payroll/advances/${adv.id}/receipt.pdf/`}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 px-2 text-xs text-slate-700 hover:bg-slate-50"
                        >
                          <FileDown className="h-3.5 w-3.5" />
                          PDF
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">
              No salary advances recorded yet.
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
