import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  FileDown,
  FileText,
  FolderArchive,
  IndianRupee,
  Printer,
  X,
} from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest, generateIdempotencyKey } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface PayrollPeriod {
  id: string;
  year: number;
  month: number;
  record_count: number;
}

interface EmployeeRosterRow {
  id: string;
  employee_code: string;
  full_name: string;
  designation: string;
  designation_name?: string;
  current_rate?: { rate_amount: string; rate_type: string } | null;
}

interface SlipRecord {
  id: string;
  employee: string;
  slip_no: string;
  year: number;
  month: number;
  employee_code: string;
  employee_name: string;
  designation_name: string;
  rate_snapshot: string;
  earned_salary: string;
  advance_recovery_total: string;
  net_payable: string;
  paid_amount: string;
  pending_amount: string;
  status: string;
}

interface PayableSummary {
  total_approved_payable: string;
  total_paid_to_date: string;
  total_pending_to_date: string;
  total_draft_estimated: string;
  total_outstanding_advances: string;
  payable_record_count: number;
  pending_by_employee: Record<string, string>;
}

export function SalarySlipsPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();
  const [selectedPeriodId, setSelectedPeriodId] = useState<string>("");

  // Quick Pay modal state
  const [payingRec, setPayingRec] = useState<SlipRecord | null>(null);
  const [payAmount, setPayAmount] = useState("");
  const [payDate, setPayDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [payMethod, setPayMethod] = useState("cash");
  const [payRef, setPayRef] = useState("");
  const [payIdempKey, setPayIdempKey] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canRecordPayment = hasPermission("payments.record");

  const periodsQuery = useQuery({
    queryKey: ["payroll-periods", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=24` : "?page_size=24";
      return apiRequest<PaginatedResponse<PayrollPeriod>>(`/payroll/periods/${qs}`);
    },
    retry: false,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "slips-roster", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id
        ? `?plant=${activePlant.id}&is_active=true&page_size=200`
        : "?is_active=true&page_size=200";
      return apiRequest<PaginatedResponse<EmployeeRosterRow>>(`/employees/${qs}`);
    },
    retry: false,
  });

  const payableSummaryQuery = useQuery({
    queryKey: ["payroll-payable-summary", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<PayableSummary>(`/payroll/records/payable-summary/${qs}`);
    },
    retry: false,
  });

  const activePeriodId = selectedPeriodId || periodsQuery.data?.results[0]?.id || "";

  const recordsQuery = useQuery({
    queryKey: ["salary-slips", activePeriodId],
    queryFn: () =>
      apiRequest<PaginatedResponse<SlipRecord>>(
        `/payroll/records/?payroll_period=${activePeriodId}&page_size=200`,
      ),
    enabled: Boolean(activePeriodId),
    retry: false,
  });

  const recordByEmp = useMemo(() => {
    const map = new Map<string, SlipRecord>();
    for (const r of recordsQuery.data?.results ?? []) {
      map.set(r.employee, r);
    }
    return map;
  }, [recordsQuery.data]);

  // Combine all active employees + any record whose employee might have exited
  const mergedRows = useMemo(() => {
    const seen = new Set<string>();
    const rows: Array<{
      key: string;
      employeeId: string;
      employeeCode: string;
      employeeName: string;
      designation: string;
      hasRate: boolean;
      currentRateAmount: string | null;
      record: SlipRecord | null;
    }> = [];

    for (const emp of employeesQuery.data?.results ?? []) {
      seen.add(emp.id);
      rows.push({
        key: emp.id,
        employeeId: emp.id,
        employeeCode: emp.employee_code,
        employeeName: emp.full_name,
        designation: emp.designation_name || emp.designation || "Staff",
        hasRate: Boolean(emp.current_rate?.rate_amount),
        currentRateAmount: emp.current_rate?.rate_amount ?? null,
        record: recordByEmp.get(emp.id) ?? null,
      });
    }
    for (const r of recordsQuery.data?.results ?? []) {
      if (!seen.has(r.employee)) {
        rows.push({
          key: r.id,
          employeeId: r.employee,
          employeeCode: r.employee_code,
          employeeName: r.employee_name,
          designation: r.designation_name || "Staff",
          hasRate: true,
          currentRateAmount: r.rate_snapshot,
          record: r,
        });
      }
    }
    return rows;
  }, [employeesQuery.data, recordsQuery.data, recordByEmp]);

  const payMutation = useMutation({
    mutationFn: () =>
      apiRequest("/payroll/payments/", {
        method: "POST",
        idempotencyKey: payIdempKey || generateIdempotencyKey(),
        body: {
          payroll_record_id: payingRec!.id,
          amount: payAmount,
          payment_date: payDate,
          payment_method: payMethod,
          reference_no: payRef.trim(),
        },
      }),
    onSuccess: async () => {
      setPayingRec(null);
      setPayAmount("");
      setPayRef("");
      setPayIdempKey("");
      setErrorMsg(null);
      setFeedback("Salary payment recorded. (No real bank/UPI transfer executed.)");
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["salary-slips"] }),
        qc.invalidateQueries({ queryKey: ["payroll-payable-summary"] }),
        qc.invalidateQueries({ queryKey: ["payroll-records"] }),
        qc.invalidateQueries({ queryKey: ["payroll-records-payable"] }),
        qc.invalidateQueries({ queryKey: ["payment-history"] }),
      ]);
    },
    onError: (e) => setErrorMsg(e instanceof ApiError ? e.message : "Payment failed."),
  });

  const ps = payableSummaryQuery.data;
  const openPayModal = (rec: SlipRecord) => {
    setPayingRec(rec);
    setPayAmount(rec.pending_amount);
    setPayIdempKey(generateIdempotencyKey());
    setErrorMsg(null);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <FileText className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Salary Slips
          </h1>
          <p className="text-sm text-slate-600">
            All active employees shown here. View, print, download A4 PDF slips, or record payment.
          </p>
        </div>
        {activePeriodId && (
          <a
            href={`/api/v1/payroll/periods/${activePeriodId}/slips.zip/`}
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-amber-600 px-3 text-xs font-medium text-white hover:bg-amber-700"
          >
            <FolderArchive className="h-4 w-4" aria-hidden="true" />
            Download All Slips (ZIP)
          </a>
        )}
      </div>

      {/* Total Payable Summary Banner (to date) */}
      {ps && (
        <div className="grid gap-3 sm:grid-cols-4">
          <Card className="border-amber-300 bg-amber-50">
            <CardContent className="p-4">
              <p className="text-[11px] font-semibold uppercase text-amber-900">
                Total Pending Payable (To Date)
              </p>
              <p className="mt-1 tabular-nums text-2xl font-bold text-amber-950">
                {formatINR(ps.total_pending_to_date)}
              </p>
              <p className="text-xs text-amber-800">
                {ps.payable_record_count} finalized record(s) unpaid
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-[11px] font-semibold uppercase text-slate-500">Total Paid To Date</p>
              <p className="mt-1 tabular-nums text-xl font-semibold text-emerald-700">
                {formatINR(ps.total_paid_to_date)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-[11px] font-semibold uppercase text-slate-500">
                Total Finalized Salary
              </p>
              <p className="mt-1 tabular-nums text-xl font-semibold text-slate-900">
                {formatINR(ps.total_approved_payable)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-[11px] font-semibold uppercase text-slate-500">
                Outstanding Advances
              </p>
              <p className="mt-1 tabular-nums text-xl font-semibold text-slate-900">
                {formatINR(ps.total_outstanding_advances)}
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {feedback && (
        <div
          role="status"
          className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
        >
          <span>{feedback}</span>
          <button type="button" onClick={() => setFeedback(null)} aria-label="Dismiss">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
      {errorMsg && (
        <div
          role="alert"
          className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700"
        >
          {errorMsg}
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {periodsQuery.data?.results.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => setSelectedPeriodId(p.id)}
            className={`rounded-md border px-3 py-1.5 text-xs font-medium ${
              p.id === activePeriodId
                ? "border-amber-600 bg-amber-600 text-white"
                : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {p.year}-{String(p.month).padStart(2, "0")} ({p.record_count} generated)
          </button>
        ))}
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">
            All Employee Salary Slips ({mergedRows.length} employee(s))
          </CardTitle>
        </CardHeader>
        <CardContent>
          {employeesQuery.isPending ? (
            <p className="py-8 text-center text-sm text-slate-500">Loading employees…</p>
          ) : mergedRows.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Slip No.</th>
                    <th className="py-2 pr-3">Employee</th>
                    <th className="py-2 pr-3">Monthly Salary</th>
                    <th className="py-2 pr-3">Earned</th>
                    <th className="py-2 pr-3">Advance Ded.</th>
                    <th className="py-2 pr-3">Final Payable</th>
                    <th className="py-2 pr-3">Pending</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {mergedRows.map((row) => {
                    const r = row.record;
                    const isPayable =
                      r &&
                      (r.status === "approved" ||
                        r.status === "finalized" ||
                        r.status === "partially_paid") &&
                      Number(r.pending_amount) > 0;
                    const totalEmpPending = ps?.pending_by_employee[row.employeeId];

                    return (
                      <tr key={row.key} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3 font-mono text-xs text-slate-600">
                          {r ? r.slip_no : "—"}
                        </td>
                        <td className="py-2.5 pr-3">
                          <div className="font-medium text-slate-900">{row.employeeName}</div>
                          <div className="text-xs text-slate-500">
                            {row.employeeCode} · {row.designation}
                          </div>
                        </td>
                        <td className="tabular-nums py-2.5 pr-3">
                          {r
                            ? formatINR(r.rate_snapshot)
                            : row.currentRateAmount
                              ? formatINR(row.currentRateAmount)
                              : "Not set"}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3">
                          {r ? formatINR(r.earned_salary) : "—"}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3 text-amber-800">
                          {r ? formatINR(r.advance_recovery_total) : "—"}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3 font-semibold">
                          {r ? formatINR(r.net_payable) : "—"}
                        </td>
                        <td className="tabular-nums py-2.5 pr-3 font-semibold text-amber-800">
                          {r
                            ? formatINR(r.pending_amount)
                            : totalEmpPending
                              ? formatINR(totalEmpPending)
                              : "₹0.00"}
                        </td>
                        <td className="py-2.5 pr-3">
                          {r ? (
                            <Badge variant={r.status === "paid" ? "success" : "info"}>
                              {r.status.replace("_", " ")}
                            </Badge>
                          ) : row.hasRate ? (
                            <Badge variant="warning">Not generated</Badge>
                          ) : (
                            <Badge variant="neutral">Salary not set</Badge>
                          )}
                        </td>
                        <td className="py-2.5 text-right">
                          {r ? (
                            <div className="inline-flex items-center gap-1.5">
                              {canRecordPayment && isPayable && (
                                <Button
                                  size="sm"
                                  onClick={() => openPayModal(r)}
                                >
                                  <IndianRupee className="h-3.5 w-3.5" />
                                  Pay
                                </Button>
                              )}
                              <a
                                href={`/api/v1/payroll/records/${r.id}/slip.pdf/?inline=1`}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 px-2 text-xs text-slate-700 hover:bg-slate-50"
                              >
                                <Printer className="h-3.5 w-3.5" />
                                View / Print
                              </a>
                              <a
                                href={`/api/v1/payroll/records/${r.id}/slip.pdf/`}
                                className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 px-2 text-xs text-slate-700 hover:bg-slate-50"
                              >
                                <FileDown className="h-3.5 w-3.5" />
                                Download
                              </a>
                            </div>
                          ) : row.hasRate ? (
                            <Link
                              to="/payroll"
                              className="inline-flex h-8 items-center rounded-md border border-amber-300 bg-amber-50 px-2.5 text-xs font-medium text-amber-900 hover:bg-amber-100"
                            >
                              Generate Payroll
                            </Link>
                          ) : (
                            <Link
                              to="/employees"
                              className="inline-flex h-8 items-center rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                            >
                              Set Salary
                            </Link>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">No active employees found.</p>
          )}
        </CardContent>
      </Card>

      {/* Quick Pay Modal with Total Pending To Date */}
      {payingRec && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">Pay {payingRec.employee_name}</CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setPayingRec(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="space-y-1 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs">
                <div className="flex justify-between">
                  <span className="text-slate-600">This Month Final Payable:</span>
                  <span className="tabular-nums font-medium">{formatINR(payingRec.net_payable)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Already Paid:</span>
                  <span className="tabular-nums text-emerald-700">
                    {formatINR(payingRec.paid_amount)}
                  </span>
                </div>
                <div className="flex justify-between border-t border-amber-200 pt-1 text-sm font-bold text-amber-950">
                  <span>Pending Now (This Month):</span>
                  <span className="tabular-nums">{formatINR(payingRec.pending_amount)}</span>
                </div>
                <div className="flex justify-between text-amber-900">
                  <span>Total Pending To Date (This Employee):</span>
                  <span className="tabular-nums font-semibold">
                    {formatINR(
                      ps?.pending_by_employee[payingRec.employee] ?? payingRec.pending_amount,
                    )}
                  </span>
                </div>
                <div className="flex justify-between text-slate-700">
                  <span>Total Plant Payable To Date (All Staff):</span>
                  <span className="tabular-nums font-semibold">
                    {formatINR(ps?.total_pending_to_date ?? payingRec.pending_amount)}
                  </span>
                </div>
              </div>

              <div className="grid gap-2 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Amount (₹)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={payAmount}
                    onChange={(e) => setPayAmount(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Payment Date</label>
                  <input
                    type="date"
                    value={payDate}
                    onChange={(e) => setPayDate(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Method</label>
                  <select
                    value={payMethod}
                    onChange={(e) => setPayMethod(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  >
                    <option value="cash">Cash</option>
                    <option value="upi">UPI (recorded)</option>
                    <option value="bank_transfer">Bank Transfer (recorded)</option>
                    <option value="cheque">Cheque</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Reference</label>
                  <input
                    value={payRef}
                    onChange={(e) => setPayRef(e.target.value)}
                    placeholder="UTR / Cheque"
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setPayingRec(null)}>
                  Cancel
                </Button>
                <Button
                  disabled={!payAmount || Number(payAmount) <= 0 || payMutation.isPending}
                  onClick={() => payMutation.mutate()}
                >
                  Record Payment
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
