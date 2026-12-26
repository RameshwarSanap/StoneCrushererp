import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { HardHat } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatQuantity } from "@/utils/format";

interface DispatchRow {
  id: string;
  dispatch_no: string;
  dispatch_date: string;
  customer_name: string;
  material_name: string;
  gross_weight_mt: string;
  tare_weight_mt: string;
  net_weight_mt: string;
  status: string;
}

export function DispatchPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();
  const canApprove = hasPermission("dispatch.approve");

  const query = useQuery({
    queryKey: ["dispatches", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=50` : "?page_size=50";
      return apiRequest<PaginatedResponse<DispatchRow>>(`/dispatches/${qs}`);
    },
    retry: false,
  });

  const approveMutation = useMutation({
    mutationFn: (id: string) => apiRequest(`/dispatches/${id}/approve/`, { method: "POST" }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["dispatches"] });
      await qc.invalidateQueries({ queryKey: ["stock-balances"] });
    },
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <HardHat className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Dispatch &amp; Weighbridge
        </h1>
        <p className="text-sm text-slate-600">
          Manual weighbridge slips (Net = Gross − Tare). Approval atomically deducts inventory.
        </p>
      </div>
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">Dispatches</CardTitle>
        </CardHeader>
        <CardContent>
          {query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Dispatch</th>
                    <th className="py-2 pr-4">Customer</th>
                    <th className="py-2 pr-4">Material</th>
                    <th className="py-2 pr-4">Gross / Tare</th>
                    <th className="py-2 pr-4">Net Weight</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((d) => (
                    <tr key={d.id}>
                      <td className="py-2.5 pr-4 font-mono text-xs">{d.dispatch_no}</td>
                      <td className="py-2.5 pr-4 font-medium">{d.customer_name}</td>
                      <td className="py-2.5 pr-4">{d.material_name}</td>
                      <td className="tabular-nums py-2.5 pr-4 text-xs text-slate-600">
                        {d.gross_weight_mt} / {d.tare_weight_mt} MT
                      </td>
                      <td className="tabular-nums py-2.5 pr-4 font-semibold">
                        {formatQuantity(d.net_weight_mt, "MT", 3)}
                      </td>
                      <td className="py-2.5 pr-4">
                        <Badge variant={d.status === "approved" ? "success" : "warning"}>
                          {d.status}
                        </Badge>
                      </td>
                      <td className="py-2.5">
                        {canApprove && d.status === "draft" && (
                          <Button
                            size="sm"
                            disabled={approveMutation.isPending}
                            onClick={() => approveMutation.mutate(d.id)}
                          >
                            Approve
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">No dispatches recorded yet.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
