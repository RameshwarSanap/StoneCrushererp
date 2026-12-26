import { useQuery } from "@tanstack/react-query";
import { IndianRupee } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface CashFlowSummary {
  cash_inflows: string;
  cash_outflows: string;
  operating_cash_surplus_deficit: string;
  revenue_accrued: string;
  expenses_accrued: string;
  customer_receivables: string;
  supplier_payables: string;
}

interface JournalRow {
  id: string;
  entry_no: string;
  entry_date: string;
  description: string;
  source_type: string;
  status: string;
}

export function FinancePage() {
  const { activePlant } = useAuth();

  const cfQuery = useQuery({
    queryKey: ["cash-flow", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<CashFlowSummary>(`/finance/cash-flow/${qs}`);
    },
    retry: false,
  });

  const jeQuery = useQuery({
    queryKey: ["journal-entries", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=25` : "?page_size=25";
      return apiRequest<PaginatedResponse<JournalRow>>(`/finance/journal-entries/${qs}`);
    },
    retry: false,
  });

  const cf = cfQuery.data;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <IndianRupee className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Finance &amp; Ledger
        </h1>
        <p className="text-sm text-slate-600">
          Live balanced double-entry journal totals. Cash flow, accrued revenue, and expenses are
          reported separately — operating cash surplus is <strong>not</strong> accounting net profit.
        </p>
      </div>

      {cf && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardHeader className="pb-1">
              <CardTitle className="text-xs text-slate-500">Operating Cash Surplus / Deficit</CardTitle>
            </CardHeader>
            <CardContent className="tabular-nums text-xl font-semibold text-slate-900">
              {formatINR(cf.operating_cash_surplus_deficit)}
              <div className="mt-1 text-xs font-normal text-slate-500">
                In: {formatINR(cf.cash_inflows)} • Out: {formatINR(cf.cash_outflows)}
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-1">
              <CardTitle className="text-xs text-slate-500">Revenue Accrued</CardTitle>
            </CardHeader>
            <CardContent className="tabular-nums text-xl font-semibold text-emerald-700">
              {formatINR(cf.revenue_accrued)}
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-1">
              <CardTitle className="text-xs text-slate-500">Customer Receivables (AR)</CardTitle>
            </CardHeader>
            <CardContent className="tabular-nums text-xl font-semibold text-amber-800">
              {formatINR(cf.customer_receivables)}
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-1">
              <CardTitle className="text-xs text-slate-500">Supplier Payables (AP)</CardTitle>
            </CardHeader>
            <CardContent className="tabular-nums text-xl font-semibold text-red-700">
              {formatINR(cf.supplier_payables)}
            </CardContent>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">Recent Journal Entries</CardTitle>
        </CardHeader>
        <CardContent>
          {jeQuery.data && jeQuery.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Entry No.</th>
                    <th className="py-2 pr-4">Date</th>
                    <th className="py-2 pr-4">Description</th>
                    <th className="py-2 pr-4">Source</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {jeQuery.data.results.map((j) => (
                    <tr key={j.id}>
                      <td className="py-2.5 pr-4 font-mono text-xs">{j.entry_no}</td>
                      <td className="py-2.5 pr-4">{j.entry_date}</td>
                      <td className="py-2.5 pr-4">{j.description}</td>
                      <td className="py-2.5 pr-4 text-xs text-slate-500">{j.source_type || "manual"}</td>
                      <td className="py-2.5">
                        <Badge variant={j.status === "posted" ? "success" : "warning"}>
                          {j.status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">No journal entries posted yet.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
