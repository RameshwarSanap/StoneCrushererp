import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShoppingCart } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface InvoiceRow {
  id: string;
  invoice_no: string;
  invoice_date: string;
  customer_name: string;
  total_amount: string;
  paid_amount: string;
  outstanding_amount: string;
  status: string;
}

export function SalesPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();
  const canIssue = hasPermission("finance.manage");

  const query = useQuery({
    queryKey: ["invoices", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=50` : "?page_size=50";
      return apiRequest<PaginatedResponse<InvoiceRow>>(`/invoices/${qs}`);
    },
    retry: false,
  });

  const issueMutation = useMutation({
    mutationFn: (id: string) => apiRequest(`/invoices/${id}/issue/`, { method: "POST" }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["invoices"] });
    },
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <ShoppingCart className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Sales &amp; Invoices
        </h1>
        <p className="text-sm text-slate-600">
          Unpaid invoices post to Accounts Receivable — never counted as received cash until
          payment is recorded.
        </p>
      </div>
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">Invoices</CardTitle>
        </CardHeader>
        <CardContent>
          {query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Invoice</th>
                    <th className="py-2 pr-4">Customer</th>
                    <th className="py-2 pr-4">Total</th>
                    <th className="py-2 pr-4">Outstanding</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((inv) => (
                    <tr key={inv.id}>
                      <td className="py-2.5 pr-4 font-mono text-xs">{inv.invoice_no}</td>
                      <td className="py-2.5 pr-4 font-medium">{inv.customer_name}</td>
                      <td className="tabular-nums py-2.5 pr-4">{formatINR(inv.total_amount)}</td>
                      <td className="tabular-nums py-2.5 pr-4 font-semibold text-amber-800">
                        {formatINR(inv.outstanding_amount)}
                      </td>
                      <td className="py-2.5 pr-4">
                        <Badge
                          variant={
                            inv.status === "paid"
                              ? "success"
                              : inv.status === "draft"
                                ? "warning"
                                : "info"
                          }
                        >
                          {inv.status.replace("_", " ")}
                        </Badge>
                      </td>
                      <td className="py-2.5">
                        {canIssue && inv.status === "draft" && (
                          <Button
                            size="sm"
                            disabled={issueMutation.isPending}
                            onClick={() => issueMutation.mutate(inv.id)}
                          >
                            Issue
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">No invoices created yet.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
