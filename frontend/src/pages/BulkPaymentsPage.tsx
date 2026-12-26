import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Banknote, CheckCircle2, ShieldCheck } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest, generateIdempotencyKey } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface PayableRecord {
  id: string;
  employee: string;
  payroll_period: string;
  employee_code: string;
  employee_name: string;
  net_payable: string;
  paid_amount: string;
  pending_amount: string;
  status: string;
}

interface EmployeeLite {
  id: string;
  employee_code: string;
  full_name: string;
  designation: string;
  designation_name?: string;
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

export function BulkPaymentsPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();

  const [selected, setSelected] = useState<Record<string, boolean>>({});
  const [paymentMethod, setPaymentMethod] = useState("bank_transfer");
  const [referenceNo, setReferenceNo] = useState("");
  const [paymentDate, setPaymentDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [confirmOpen, setConfirmOpen] = useState(false);
  // Generated once per logical confirmation so retries/double-clicks reuse the exact same key.
  const [idempKey, setIdempKey] = useState<string>("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canRecord = hasPermission("payments.record");

  const summaryQuery = useQuery({
    queryKey: ["payroll-payable-summary", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<PayableSummary>(`/payroll/records/payable-summary/${qs}`);
    },
    retry: false,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "payments-roster", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id
        ? `?plant=${activePlant.id}&is_active=true&page_size=200`
        : "?is_active=true&page_size=200";
      return apiRequest<PaginatedResponse<EmployeeLite>>(`/employees/${qs}`);
    },
    retry: false,
  });

  const recordsQuery = useQuery({
    queryKey: ["payroll-records-payable", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=100` : "?page_size=100";
      return apiRequest<PaginatedResponse<PayableRecord>>(`/payroll/records/${qs}`);
    },
    retry: false,
  });

  const payableRows = (recordsQuery.data?.results ?? []).filter(
    (r) =>
      (r.status === "approved" || r.status === "finalized" || r.status === "partially_paid") &&
      Number(r.pending_amount) > 0,
  );

  // Active employees who currently have no pending payable record
  const payableEmpIds = new Set(payableRows.map((r) => r.employee));
  const otherEmployees = (employeesQuery.data?.results ?? []).filter(
    (e) => !payableEmpIds.has(e.id),
  );

  const selectedRows = payableRows.filter((r) => selected[r.id]);
  const totalAmount = selectedRows.reduce((acc, r) => acc + Number(r.pending_amount), 0);
  const allPayablePending = payableRows.reduce((acc, r) => acc + Number(r.pending_amount), 0);
  const activePeriodId = selectedRows[0]?.payroll_period ?? "";

  const submitMutation = useMutation({
    mutationFn: (keyToUse: string) =>
      apiRequest<{ batch_no: string; total_amount: string }>("/payroll/payment-batches/", {
        method: "POST",
        idempotencyKey: keyToUse,
        body: {
          payroll_period_id: activePeriodId,
          payment_date: paymentDate,
          payment_method: paymentMethod,
          reference_no: referenceNo,
          notes: "Recorded bulk salary payment batch",
          items: selectedRows.map((r) => ({
            payroll_record_id: r.id,
            amount: r.pending_amount,
          })),
        },
      }),
    onSuccess: async (batch) => {
      setFeedback(
        `Payment batch ${batch.batch_no} recorded for ${formatINR(batch.total_amount)}. (No real bank transfer was executed.)`,
      );
      setErrorMsg(null);
      setSelected({});
      setConfirmOpen(false);
      setIdempKey("");
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["payroll-records-payable"] }),
        qc.invalidateQueries({ queryKey: ["payroll-payable-summary"] }),
        qc.invalidateQueries({ queryKey: ["payroll-records"] }),
        qc.invalidateQueries({ queryKey: ["salary-slips"] }),
        qc.invalidateQueries({ queryKey: ["payment-history"] }),
      ]);
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Payment batch failed.");
    },
  });

  const openConfirmation = () => {
    setIdempKey(generateIdempotencyKey());
    setConfirmOpen(true);
    setErrorMsg(null);
  };

  const toggleSelectAll = () => {
    if (selectedRows.length === payableRows.length) {
      setSelected({});
    } else {
      const next: Record<string, boolean> = {};
      for (const r of payableRows) next[r.id] = true;
      setSelected(next);
    }
  };

  const summary = summaryQuery.data;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <Banknote className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Bulk Employee Payments
        </h1>
        <p className="text-sm text-slate-600">
          Record approved salary payments safely with atomic transactions and idempotency keys.
          Recording does <strong>not</strong> initiate real bank or UPI transfers.
        </p>
      </div>

      {/* Prominent Total Payment Due To Date Summary */}
      <div className="grid gap-3 sm:grid-cols-4">
        <Card className="border-amber-300 bg-amber-50">
          <CardContent className="p-4">
            <p className="text-[11px] font-semibold uppercase text-amber-900">
              Total Payable To Date
            </p>
            <p
              data-testid="total-pending-to-date"
              className="mt-1 tabular-nums text-2xl font-bold text-amber-950"
            >
              {formatINR(summary ? summary.total_pending_to_date : allPayablePending)}
            </p>
            <p className="text-xs text-amber-800">
              Ab tak ka kul baki payment ({payableRows.length} pending)
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-[11px] font-semibold uppercase text-slate-500">Total Paid To Date</p>
            <p className="mt-1 tabular-nums text-xl font-semibold text-emerald-700">
              {formatINR(summary?.total_paid_to_date ?? "0.00")}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-[11px] font-semibold uppercase text-slate-500">
              Total Finalized Salary
            </p>
            <p className="mt-1 tabular-nums text-xl font-semibold text-slate-900">
              {formatINR(summary?.total_approved_payable ?? allPayablePending)}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-[11px] font-semibold uppercase text-slate-500">
              Outstanding Advances
            </p>
            <p className="mt-1 tabular-nums text-xl font-semibold text-slate-900">
              {formatINR(summary?.total_outstanding_advances ?? "0.00")}
            </p>
          </CardContent>
        </Card>
      </div>

      {feedback && (
        <div className="flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{feedback}</span>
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

      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-3">
          <CardTitle className="text-sm text-slate-600">
            Approved Pending Balances ({payableRows.length})
          </CardTitle>
          {payableRows.length > 0 && (
            <Button variant="outline" size="sm" onClick={toggleSelectAll}>
              {selectedRows.length === payableRows.length ? "Clear Selection" : "Select All Payable"}
            </Button>
          )}
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="bp-date" className="block text-xs font-medium text-slate-700">
                Payment date
              </label>
              <input
                id="bp-date"
                type="date"
                value={paymentDate}
                onChange={(e) => setPaymentDate(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="bp-method" className="block text-xs font-medium text-slate-700">
                Payment method
              </label>
              <select
                id="bp-method"
                value={paymentMethod}
                onChange={(e) => setPaymentMethod(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="bank_transfer">Bank Transfer (recorded)</option>
                <option value="upi">UPI (recorded)</option>
                <option value="cash">Cash</option>
                <option value="cheque">Cheque</option>
              </select>
            </div>
            <div>
              <label htmlFor="bp-ref" className="block text-xs font-medium text-slate-700">
                Reference number
              </label>
              <input
                id="bp-ref"
                value={referenceNo}
                onChange={(e) => setReferenceNo(e.target.value)}
                placeholder="UTR / Cheque / Voucher"
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          {payableRows.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No approved pending salary balances found.
            </p>
          ) : (
            <div className="divide-y divide-slate-100">
              {payableRows.map((row) => (
                <label
                  key={row.id}
                  className="flex cursor-pointer items-center justify-between py-2.5 text-sm"
                >
                  <div className="flex items-center gap-3">
                    <input
                      type="checkbox"
                      checked={Boolean(selected[row.id])}
                      onChange={(e) =>
                        setSelected((prev) => ({ ...prev, [row.id]: e.target.checked }))
                      }
                      className="h-4 w-4 rounded border-slate-300 text-amber-600 focus:ring-amber-500"
                    />
                    <div>
                      <div className="font-medium text-slate-900">{row.employee_name}</div>
                      <div className="font-mono text-xs text-slate-500">{row.employee_code}</div>
                    </div>
                  </div>
                  <div className="text-right">
                    <span className="tabular-nums font-semibold text-amber-900">
                      {formatINR(row.pending_amount)}
                    </span>
                    <div className="text-[11px] text-slate-500">
                      Paid: {formatINR(row.paid_amount)} / {formatINR(row.net_payable)}
                    </div>
                  </div>
                </label>
              ))}
            </div>
          )}

          {/* Other active employees shown transparently so everyone's name is visible */}
          {otherEmployees.length > 0 && (
            <div className="border-t border-slate-200 pt-4">
              <p className="mb-2 text-xs font-semibold uppercase text-slate-500">
                Other Active Employees — No Pending Finalized Balance ({otherEmployees.length})
              </p>
              <div className="divide-y divide-slate-100">
                {otherEmployees.map((emp) => (
                  <div
                    key={emp.id}
                    className="flex items-center justify-between py-2 text-sm text-slate-600"
                  >
                    <div>
                      <span className="font-medium text-slate-800">{emp.full_name}</span>{" "}
                      <span className="font-mono text-xs text-slate-400">
                        ({emp.employee_code})
                      </span>
                    </div>
                    <Badge variant="neutral">Pending: ₹0.00</Badge>
                  </div>
                ))}
              </div>
            </div>
          )}

          {canRecord && selectedRows.length > 0 && !confirmOpen && (
            <div className="flex items-center justify-between border-t border-slate-200 pt-4">
              <div className="text-sm text-slate-700">
                Selected <strong>{selectedRows.length}</strong> employee(s) • Total to Pay:{" "}
                <strong className="tabular-nums text-amber-900">{formatINR(totalAmount)}</strong>
              </div>
              <Button onClick={openConfirmation}>Preview &amp; Confirm Batch</Button>
            </div>
          )}

          {confirmOpen && (
            <div
              role="dialog"
              aria-label="Confirm bulk payment batch"
              className="space-y-3 rounded-lg border border-amber-300 bg-amber-50 p-4"
            >
              <div className="flex items-center gap-2 text-sm font-semibold text-amber-950">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                Confirm recording {selectedRows.length} payment(s) totaling{" "}
                {formatINR(totalAmount)}
              </div>
              <p className="text-xs text-amber-900">
                Method: {paymentMethod.replace("_", " ")} • Idempotency-Key:{" "}
                <code>{idempKey.slice(0, 8)}…</code>
              </p>
              <div className="flex gap-2">
                <Button
                  disabled={submitMutation.isPending}
                  onClick={() => submitMutation.mutate(idempKey)}
                >
                  {submitMutation.isPending ? "Recording…" : "Confirm & Record Payments"}
                </Button>
                <Button
                  variant="outline"
                  disabled={submitMutation.isPending}
                  onClick={() => setConfirmOpen(false)}
                >
                  Cancel
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
