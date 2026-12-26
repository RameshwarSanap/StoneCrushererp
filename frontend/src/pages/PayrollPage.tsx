import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Calculator,
  CloudUpload,
  FileDown,
  FolderArchive,
  IndianRupee,
  Plus,
  RotateCcw,
  Wallet,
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
  plant_code: string;
  year: number;
  month: number;
  status: string;
  record_count: number;
}

interface PeriodSummary {
  period_id: string;
  record_count: number;
  total_monthly_salary: string;
  total_attendance_deductions: string;
  total_earned_salary: string;
  total_advance_recovery: string;
  total_final_payable: string;
  total_salary_paid: string;
  total_pending_salary: string;
  missing_attendance_total: number;
}

interface PayrollRecordRow {
  id: string;
  employee_code: string;
  employee_name: string;
  designation_name: string;
  salary_type_snapshot: string;
  rate_snapshot: string;
  policy_days_snapshot: number;
  per_day_rate_snapshot: string;
  payable_units_snapshot: string;
  present_days_snapshot: string;
  absent_days_snapshot: string;
  half_days_snapshot: string;
  paid_leave_days_snapshot: string;
  unpaid_leave_days_snapshot: string;
  weekly_off_days_snapshot: string;
  holiday_days_snapshot: string;
  attendance_deduction: string;
  earned_salary: string;
  advance_recovery_total: string;
  unrecovered_advance_balance: string;
  missing_attendance_days: number;
  net_payable: string;
  paid_amount: string;
  pending_amount: string;
  status: string;
}

interface MissingReport {
  employees_with_missing: number;
  total_missing_days: number;
  checked_until: string;
  items: Array<{
    employee_id: string;
    employee_code: string;
    full_name: string;
    missing_count: number;
    missing_dates: string[];
  }>;
}

export function PayrollPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [selectedPeriodId, setSelectedPeriodId] = useState<string | null>(null);
  const [showMissing, setShowMissing] = useState(false);

  // Individual payment modal
  const [payingRec, setPayingRec] = useState<PayrollRecordRow | null>(null);
  const [payAmount, setPayAmount] = useState("");
  const [payDate, setPayDate] = useState(() => now.toISOString().slice(0, 10));
  const [payMethod, setPayMethod] = useState("cash");
  const [payRef, setPayRef] = useState("");
  const [payNotes, setPayNotes] = useState("");
  const [payIdempKey, setPayIdempKey] = useState("");

  // Reverse modal
  const [reversingRec, setReversingRec] = useState<PayrollRecordRow | null>(null);
  const [reverseReason, setReverseReason] = useState("");

  // Missing attendance confirm on finalize
  const [finalizingRec, setFinalizingRec] = useState<PayrollRecordRow | null>(null);
  const [calcRec, setCalcRec] = useState<PayrollRecordRow | null>(null);

  const [message, setMessage] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canManage = hasPermission("payroll.manage");
  const canApprove = hasPermission("payroll.approve");
  const canRecordPayment = hasPermission("payments.record");
  const canReverse = hasPermission("payments.approve");

  const periodsQuery = useQuery({
    queryKey: ["payroll-periods", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=24` : "?page_size=24";
      return apiRequest<PaginatedResponse<PayrollPeriod>>(`/payroll/periods/${qs}`);
    },
    retry: false,
  });

  const activePeriodId = selectedPeriodId ?? periodsQuery.data?.results[0]?.id ?? null;

  const summaryQuery = useQuery({
    queryKey: ["payroll-summary", activePeriodId],
    queryFn: () => apiRequest<PeriodSummary>(`/payroll/periods/${activePeriodId}/summary/`),
    enabled: Boolean(activePeriodId),
    retry: false,
  });

  const payableSummaryQuery = useQuery({
    queryKey: ["payroll-payable-summary", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<{
        total_pending_to_date: string;
        pending_by_employee: Record<string, string>;
      }>(`/payroll/records/payable-summary/${qs}`);
    },
    retry: false,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "payroll-roster", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id
        ? `?plant=${activePlant.id}&is_active=true&page_size=200`
        : "?is_active=true&page_size=200";
      return apiRequest<
        PaginatedResponse<{
          id: string;
          employee_code: string;
          full_name: string;
          designation_name?: string;
          current_rate?: { rate_amount: string } | null;
        }>
      >(`/employees/${qs}`);
    },
    retry: false,
  });

  const recordsQuery = useQuery({
    queryKey: ["payroll-records", activePeriodId],
    queryFn: () =>
      apiRequest<PaginatedResponse<PayrollRecordRow>>(
        `/payroll/records/?payroll_period=${activePeriodId}&page_size=200`,
      ),
    enabled: Boolean(activePeriodId),
    retry: false,
  });

  const missingQuery = useQuery({
    queryKey: ["payroll-missing", activePeriodId],
    queryFn: () =>
      apiRequest<MissingReport>(`/payroll/periods/${activePeriodId}/missing-attendance/`),
    enabled: Boolean(activePeriodId) && showMissing,
    retry: false,
  });

  const refreshPayroll = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["payroll-records"] }),
      qc.invalidateQueries({ queryKey: ["payroll-summary"] }),
      qc.invalidateQueries({ queryKey: ["payroll-payable-summary"] }),
      qc.invalidateQueries({ queryKey: ["payroll-periods"] }),
      qc.invalidateQueries({ queryKey: ["salary-slips"] }),
      qc.invalidateQueries({ queryKey: ["salary-advances"] }),
      qc.invalidateQueries({ queryKey: ["advances-summary"] }),
    ]);
  };

  const createPeriodMutation = useMutation({
    mutationFn: () =>
      apiRequest<PayrollPeriod>("/payroll/periods/", {
        method: "POST",
        body: { plant: activePlant?.id, year, month },
      }),
    onSuccess: async (created) => {
      setSelectedPeriodId(created.id);
      setMessage(
        `Created payroll period ${created.year}-${String(created.month).padStart(2, "0")}.`,
      );
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["payroll-periods"] });
    },
    onError: (err) =>
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to create period."),
  });

  const generateMutation = useMutation({
    mutationFn: (periodId: string) =>
      apiRequest<{ count: number }>(`/payroll/periods/${periodId}/generate/`, { method: "POST" }),
    onSuccess: async (res) => {
      setMessage(`Generated/refreshed ${res.count} monthly payroll draft(s).`);
      setErrorMsg(null);
      await refreshPayroll();
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Generation failed."),
  });

  const finalizeMutation = useMutation({
    mutationFn: ({ id, ack }: { id: string; ack: boolean }) =>
      apiRequest(`/payroll/records/${id}/finalize/`, {
        method: "POST",
        body: { acknowledge_missing_attendance: ack },
      }),
    onSuccess: async () => {
      setFinalizingRec(null);
      setMessage("Payroll finalized, advances recovered, attendance locked & journal posted.");
      setErrorMsg(null);
      await refreshPayroll();
    },
    onError: (err) =>
      setErrorMsg(err instanceof ApiError ? err.message : "Finalization failed."),
  });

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
          notes: payNotes.trim(),
        },
      }),
    onSuccess: async () => {
      setPayingRec(null);
      setPayAmount("");
      setPayRef("");
      setPayNotes("");
      setPayIdempKey("");
      setMessage("Salary payment recorded. (No real bank/UPI transfer executed.)");
      setErrorMsg(null);
      await refreshPayroll();
      await qc.invalidateQueries({ queryKey: ["payment-history"] });
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Payment failed."),
  });

  const reverseMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/payroll/records/${reversingRec!.id}/reverse/`, {
        method: "POST",
        body: { reason: reverseReason.trim() },
      }),
    onSuccess: async () => {
      setReversingRec(null);
      setReverseReason("");
      setMessage("Payroll reversed and linked advance balances restored.");
      setErrorMsg(null);
      await refreshPayroll();
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Reversal failed."),
  });

  const queueDriveMutation = useMutation({
    mutationFn: (periodId: string) =>
      apiRequest<{ queued_count: number; note: string }>(
        `/payroll/periods/${periodId}/queue-drive-bundle/`,
        { method: "POST" },
      ),
    onSuccess: (res) => {
      setMessage(`${res.queued_count} report file(s) queued. ${res.note}`);
      setErrorMsg(null);
    },
    onError: (err) =>
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to queue bundle."),
  });

  const summary = summaryQuery.data;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <Wallet className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Monthly Payroll
          </h1>
          <p className="text-sm text-slate-600">
            Fixed monthly salary calculations with attendance deductions and automatic advance
            recovery.
          </p>
        </div>
        {canManage && activePlant && (
          <div className="flex items-center gap-2">
            <input
              type="number"
              aria-label="Payroll year"
              value={year}
              onChange={(e) => setYear(Number(e.target.value))}
              className="w-24 rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
            />
            <select
              aria-label="Payroll month"
              value={month}
              onChange={(e) => setMonth(Number(e.target.value))}
              className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
            >
              {Array.from({ length: 12 }, (_, idx) => (
                <option key={idx + 1} value={idx + 1}>
                  {new Date(2026, idx, 1).toLocaleString("en-IN", { month: "short" })}
                </option>
              ))}
            </select>
            <Button
              size="sm"
              disabled={createPeriodMutation.isPending}
              onClick={() => createPeriodMutation.mutate()}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              New period
            </Button>
          </div>
        )}
      </div>

      {message && (
        <div
          role="status"
          className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
        >
          <span>{message}</span>
          <button type="button" onClick={() => setMessage(null)} aria-label="Dismiss">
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

      {/* Period Selector & Actions */}
      <div className="flex flex-wrap items-center gap-2">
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
            {p.year}-{String(p.month).padStart(2, "0")} ({p.record_count})
          </button>
        ))}
        {activePeriodId && (
          <>
            {canManage && (
              <Button
                size="sm"
                variant="outline"
                disabled={generateMutation.isPending}
                onClick={() => generateMutation.mutate(activePeriodId)}
              >
                Generate / Refresh Drafts
              </Button>
            )}
            <Button size="sm" variant="outline" onClick={() => setShowMissing(true)}>
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
              Review Missing Attendance
            </Button>
            <a
              href={`/api/v1/payroll/periods/${activePeriodId}/export/?export_format=xlsx`}
              className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-700 hover:bg-slate-50"
            >
              <FileDown className="h-3.5 w-3.5" />
              Excel
            </a>
            <a
              href={`/api/v1/payroll/periods/${activePeriodId}/export/?export_format=pdf`}
              className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-700 hover:bg-slate-50"
            >
              <FileDown className="h-3.5 w-3.5" />
              PDF
            </a>
            <a
              href={`/api/v1/payroll/periods/${activePeriodId}/slips.zip/`}
              className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-700 hover:bg-slate-50"
            >
              <FolderArchive className="h-3.5 w-3.5" />
              Slips ZIP
            </a>
            {canManage && (
              <Button
                size="sm"
                variant="outline"
                disabled={queueDriveMutation.isPending}
                onClick={() => queueDriveMutation.mutate(activePeriodId)}
              >
                <CloudUpload className="h-3.5 w-3.5" />
                Queue Drive Backup
              </Button>
            )}
          </>
        )}
      </div>

      {/* Summary KPI Cards */}
      {summary && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
          <Card>
            <CardContent className="p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-500">Monthly Salary</p>
              <p className="mt-1 tabular-nums text-sm font-semibold text-slate-900">
                {formatINR(summary.total_monthly_salary)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-500">Att. Deduction</p>
              <p className="mt-1 tabular-nums text-sm font-semibold text-red-700">
                {formatINR(summary.total_attendance_deductions)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-500">Earned Salary</p>
              <p className="mt-1 tabular-nums text-sm font-semibold text-slate-900">
                {formatINR(summary.total_earned_salary)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-500">Advance Recovery</p>
              <p className="mt-1 tabular-nums text-sm font-semibold text-amber-700">
                {formatINR(summary.total_advance_recovery)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-500">Final Payable</p>
              <p className="mt-1 tabular-nums text-sm font-semibold text-slate-900">
                {formatINR(summary.total_final_payable)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-500">Salary Paid</p>
              <p className="mt-1 tabular-nums text-sm font-semibold text-emerald-700">
                {formatINR(summary.total_salary_paid)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-500">Pending Salary</p>
              <p className="mt-1 tabular-nums text-sm font-semibold text-amber-800">
                {formatINR(summary.total_pending_salary)}
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Payroll Breakdown Table */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">Payroll Records</CardTitle>
        </CardHeader>
        <CardContent>
          {!activePeriodId ? (
            <p className="py-8 text-center text-sm text-slate-500">
              Create or select a payroll period to begin.
            </p>
          ) : recordsQuery.isPending ? (
            <p className="py-8 text-center text-sm text-slate-500">Loading payroll…</p>
          ) : recordsQuery.data && recordsQuery.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Employee</th>
                    <th className="py-2 pr-2">Monthly Salary</th>
                    <th className="py-2 pr-2">Cal. Days</th>
                    <th className="py-2 pr-2">Per-Day Rate</th>
                    <th className="py-2 pr-2">P / A / HD / Unm.</th>
                    <th className="py-2 pr-2">Payable Days</th>
                    <th className="py-2 pr-2">Earned</th>
                    <th className="py-2 pr-2">Adv. Ded.</th>
                    <th className="py-2 pr-2">Final Payable</th>
                    <th className="py-2 pr-2">Status</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {recordsQuery.data.results.map((rec) => {
                    const isDraft = rec.status === "draft" || rec.status === "under_review";
                    const isPayable =
                      (rec.status === "approved" ||
                        rec.status === "finalized" ||
                        rec.status === "partially_paid") &&
                      Number(rec.pending_amount) > 0;
                    const canRevRec =
                      (rec.status === "approved" || rec.status === "finalized") &&
                      Number(rec.paid_amount) === 0;
                    return (
                      <tr key={rec.id} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3">
                          <div className="font-medium text-slate-900">{rec.employee_name}</div>
                          <div className="font-mono text-[11px] text-slate-500">
                            {rec.employee_code} · {rec.designation_name}
                          </div>
                          {rec.missing_attendance_days > 0 && isDraft && (
                            <span className="text-[10px] font-medium text-amber-700">
                              ⚠ {rec.missing_attendance_days} unmarked day(s)
                            </span>
                          )}
                        </td>
                        <td className="tabular-nums py-2.5 pr-2">
                          {formatINR(rec.rate_snapshot)}
                        </td>
                        <td className="tabular-nums py-2.5 pr-2 text-slate-700">
                          {rec.policy_days_snapshot}
                        </td>
                        <td className="tabular-nums py-2.5 pr-2 text-slate-700">
                          {formatINR(rec.per_day_rate_snapshot)}
                        </td>
                        <td className="tabular-nums py-2.5 pr-2 whitespace-nowrap">
                          {Number(rec.present_days_snapshot)} / {Number(rec.absent_days_snapshot)} /{" "}
                          {Number(rec.half_days_snapshot)} /{" "}
                          <span className={rec.missing_attendance_days > 0 ? "font-semibold text-amber-700" : "text-slate-400"}>
                            {rec.missing_attendance_days}
                          </span>
                        </td>
                        <td className="tabular-nums py-2.5 pr-2 font-medium text-slate-900">
                          {Number(rec.payable_units_snapshot)}
                        </td>
                        <td className="tabular-nums py-2.5 pr-2">
                          {formatINR(rec.earned_salary)}
                        </td>
                        <td className="tabular-nums py-2.5 pr-2 text-amber-800">
                          {formatINR(rec.advance_recovery_total)}
                          {Number(rec.unrecovered_advance_balance) > 0 && (
                            <div className="text-[10px] text-slate-500">
                              Bal: {formatINR(rec.unrecovered_advance_balance)}
                            </div>
                          )}
                        </td>
                        <td className="tabular-nums py-2.5 pr-2 font-semibold text-slate-900">
                          {formatINR(rec.net_payable)}
                          <div className="text-[10px] font-normal text-slate-500">
                            Pend: {formatINR(rec.pending_amount)}
                          </div>
                        </td>
                        <td className="py-2.5 pr-2">
                          <Badge
                            variant={
                              rec.status === "paid"
                                ? "success"
                                : rec.status === "reversed"
                                  ? "neutral"
                                  : isPayable
                                    ? "info"
                                    : "warning"
                            }
                          >
                            {rec.status.replace("_", " ")}
                          </Badge>
                        </td>
                        <td className="py-2.5 text-right">
                          <div className="inline-flex items-center gap-1">
                            <Button
                              size="sm"
                              variant="ghost"
                              title="View Calculation"
                              aria-label={`View calculation for ${rec.employee_name}`}
                              onClick={() => setCalcRec(rec)}
                            >
                              <Calculator className="h-3.5 w-3.5 text-slate-700" />
                            </Button>
                            {canApprove && isDraft && (
                              <Button
                                size="sm"
                                disabled={finalizeMutation.isPending}
                                onClick={() => {
                                  if (rec.missing_attendance_days > 0) {
                                    setFinalizingRec(rec);
                                  } else {
                                    finalizeMutation.mutate({ id: rec.id, ack: false });
                                  }
                                }}
                              >
                                Finalize
                              </Button>
                            )}
                            {canRecordPayment && isPayable && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => {
                                  setPayingRec(rec);
                                  setPayAmount(rec.pending_amount);
                                  setPayIdempKey(generateIdempotencyKey());
                                }}
                              >
                                <IndianRupee className="h-3 w-3" />
                                Pay
                              </Button>
                            )}
                            {canReverse && canRevRec && (
                              <Button
                                size="sm"
                                variant="ghost"
                                title="Reverse payroll"
                                onClick={() => setReversingRec(rec)}
                              >
                                <RotateCcw className="h-3.5 w-3.5 text-red-600" />
                              </Button>
                            )}
                            <a
                              href={`/api/v1/payroll/records/${rec.id}/slip.pdf/`}
                              target="_blank"
                              rel="noreferrer"
                              aria-label={`Download salary slip for ${rec.employee_name}`}
                              className="inline-flex h-7 items-center gap-1 rounded-md border border-slate-300 px-2 text-xs text-slate-700 hover:bg-slate-50"
                            >
                              <FileDown className="h-3 w-3" aria-hidden="true" />
                              PDF
                            </a>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                  {(employeesQuery.data?.results ?? [])
                    .filter(
                      (emp) =>
                        !recordsQuery.data.results.some((r) => r.employee_code === emp.employee_code),
                    )
                    .map((emp) => (
                      <tr key={`missing-${emp.id}`} className="bg-slate-50/60">
                        <td className="py-2.5 pr-3">
                          <div className="font-medium text-slate-900">{emp.full_name}</div>
                          <div className="font-mono text-[11px] text-slate-500">
                            {emp.employee_code} · {emp.designation_name || "Staff"}
                          </div>
                        </td>
                        <td className="tabular-nums py-2.5 pr-2">
                          {emp.current_rate?.rate_amount
                            ? formatINR(emp.current_rate.rate_amount)
                            : "Not set"}
                        </td>
                        <td className="py-2.5 pr-2 text-slate-400">—</td>
                        <td className="py-2.5 pr-2 text-slate-400">—</td>
                        <td className="py-2.5 pr-2 text-slate-400">—</td>
                        <td className="py-2.5 pr-2 text-slate-400">—</td>
                        <td className="py-2.5 pr-2 text-slate-400">—</td>
                        <td className="py-2.5 pr-2 text-slate-400">—</td>
                        <td className="py-2.5 pr-2 text-slate-400">—</td>
                        <td className="py-2.5 pr-2">
                          <Badge variant={emp.current_rate ? "warning" : "neutral"}>
                            {emp.current_rate ? "Click Generate" : "Salary not set"}
                          </Badge>
                        </td>
                        <td className="py-2.5 text-right text-[11px] text-slate-500">—</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">
              No payroll records generated for this period yet.
            </p>
          )}
        </CardContent>
      </Card>

      {/* Missing Attendance Review Modal */}
      {showMissing && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-xl">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">Missing Attendance Review</CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setShowMissing(false)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="max-h-96 space-y-3 overflow-y-auto text-sm">
              {missingQuery.isPending ? (
                <p className="text-slate-500">Checking unmarked dates…</p>
              ) : missingQuery.data && missingQuery.data.items.length > 0 ? (
                <>
                  <p className="text-xs text-amber-800">
                    Checked through {missingQuery.data.checked_until}. Missing dates are{" "}
                    <strong>never</strong> automatically treated as absent.
                  </p>
                  {missingQuery.data.items.map((item) => (
                    <div key={item.employee_id} className="rounded border border-amber-200 bg-amber-50 p-2.5 text-xs">
                      <div className="font-semibold text-amber-950">
                        {item.employee_code} — {item.full_name} ({item.missing_count} missing)
                      </div>
                      <div className="mt-1 font-mono text-[11px] text-amber-900">
                        {item.missing_dates.join(", ")}
                      </div>
                    </div>
                  ))}
                </>
              ) : (
                <p className="py-4 text-center text-emerald-700">
                  No missing attendance dates found!
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Confirm Finalize with Missing Attendance */}
      {finalizingRec && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader>
              <CardTitle className="text-base">Missing Attendance Warning</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <p className="text-slate-700">
                <strong>{finalizingRec.employee_name}</strong> has{" "}
                <strong>{finalizingRec.missing_attendance_days}</strong> unmarked attendance date(s).
                Finalize anyway and record your acknowledgment in the audit log?
              </p>
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setFinalizingRec(null)}>
                  Cancel &amp; Review
                </Button>
                <Button
                  disabled={finalizeMutation.isPending}
                  onClick={() => finalizeMutation.mutate({ id: finalizingRec.id, ack: true })}
                >
                  Acknowledge &amp; Finalize
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Record Individual Salary Payment Modal */}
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
              <div className="space-y-1 rounded border border-amber-200 bg-amber-50 p-2.5 text-xs">
                <div className="flex justify-between">
                  <span>Final Payable (This Month):</span>
                  <span className="tabular-nums font-medium">
                    {formatINR(payingRec.net_payable)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span>Previously Paid:</span>
                  <span className="tabular-nums text-emerald-700">
                    {formatINR(payingRec.paid_amount)}
                  </span>
                </div>
                <div className="flex justify-between border-t border-amber-200 pt-1 font-semibold text-amber-950">
                  <span>Outstanding (This Month):</span>
                  <span className="tabular-nums">{formatINR(payingRec.pending_amount)}</span>
                </div>
                <div className="flex justify-between text-slate-700">
                  <span>Total Plant Pending To Date:</span>
                  <span className="tabular-nums font-semibold">
                    {formatINR(
                      payableSummaryQuery.data?.total_pending_to_date ?? payingRec.pending_amount,
                    )}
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
                  <label className="block text-xs font-medium text-slate-700">Date</label>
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
              <input
                value={payNotes}
                onChange={(e) => setPayNotes(e.target.value)}
                placeholder="Notes (optional)"
                className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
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

      {/* View Calculation Modal */}
      {calcRec && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-lg">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">
                Salary Calculation: {calcRec.employee_name} ({calcRec.employee_code})
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setCalcRec(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="rounded-md border border-slate-200 bg-slate-50 p-3 space-y-1.5">
                <div className="flex justify-between">
                  <span className="text-slate-600">Fixed Monthly Salary</span>
                  <span className="tabular-nums font-semibold">{formatINR(calcRec.rate_snapshot)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Actual Calendar Days in Month</span>
                  <span className="tabular-nums font-semibold">{calcRec.policy_days_snapshot} days</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Daily Rate (exact unrounded in calculation)</span>
                  <span className="tabular-nums font-semibold">{formatINR(calcRec.per_day_rate_snapshot)} / day</span>
                </div>
              </div>

              <div className="rounded-md border border-slate-200 p-3 space-y-1.5">
                <p className="font-semibold uppercase text-slate-500 text-[10px]">
                  Attendance Breakdown
                </p>
                <div className="grid grid-cols-2 gap-1.5">
                  <div>Present (×1): <strong>{Number(calcRec.present_days_snapshot)}</strong></div>
                  <div>Half-day (×0.5): <strong>{Number(calcRec.half_days_snapshot)}</strong></div>
                  <div>Absent (×0): <strong>{Number(calcRec.absent_days_snapshot)}</strong></div>
                  <div>Unpaid Leave (×0): <strong>{Number(calcRec.unpaid_leave_days_snapshot)}</strong></div>
                  <div>Paid Leave: <strong>{Number(calcRec.paid_leave_days_snapshot)}</strong></div>
                  <div>Holiday / Weekly Off: <strong>{Number(calcRec.holiday_days_snapshot)} / {Number(calcRec.weekly_off_days_snapshot)}</strong></div>
                  <div className="text-amber-800">Unmarked (flagged): <strong>{calcRec.missing_attendance_days}</strong></div>
                  <div className="text-slate-900">Payable Days: <strong>{Number(calcRec.payable_units_snapshot)}</strong></div>
                </div>
              </div>

              <div className="rounded-md border border-amber-200 bg-amber-50 p-3 space-y-1.5">
                <div className="text-[11px] font-mono text-amber-900">
                  {formatINR(calcRec.rate_snapshot)} ÷ {calcRec.policy_days_snapshot} × {Number(calcRec.payable_units_snapshot)} = {formatINR(calcRec.earned_salary)}
                </div>
                <div className="flex justify-between">
                  <span>Earned Salary (ROUND_HALF_UP)</span>
                  <span className="tabular-nums font-semibold">{formatINR(calcRec.earned_salary)}</span>
                </div>
                <div className="flex justify-between text-amber-800">
                  <span>Less: Recoverable Salary Advances</span>
                  <span className="tabular-nums">- {formatINR(calcRec.advance_recovery_total)}</span>
                </div>
                <div className="flex justify-between border-t border-amber-300 pt-1 text-sm font-bold text-amber-950">
                  <span>Final Salary Payable</span>
                  <span className="tabular-nums">{formatINR(calcRec.net_payable)}</span>
                </div>
                {Number(calcRec.unrecovered_advance_balance) > 0 && (
                  <div className="flex justify-between text-slate-600">
                    <span>Carry-Forward Unrecovered Advance</span>
                    <span className="tabular-nums">{formatINR(calcRec.unrecovered_advance_balance)}</span>
                  </div>
                )}
              </div>
              <p className="text-[11px] text-slate-500">
                Absent days are <strong>never</strong> deducted a second time. Future dates and
                unmarked dates contribute 0 earned units.
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Reverse Unpaid Finalized Payroll Modal */}
      {reversingRec && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader>
              <CardTitle className="text-base">
                Reverse Payroll: {reversingRec.employee_code}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <p className="text-slate-600">
                Reverses the accrual journal entry and safely restores any recovered salary
                advances back to outstanding status.
              </p>
              <input
                value={reverseReason}
                onChange={(e) => setReverseReason(e.target.value)}
                placeholder="Reason (required)"
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setReversingRec(null)}>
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
