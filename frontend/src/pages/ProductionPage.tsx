import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Factory } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatQuantity } from "@/utils/format";

interface ProductionRow {
  id: string;
  record_no: string;
  production_date: string;
  finished_material_name: string;
  finished_qty_produced: string;
  raw_qty_consumed: string;
  operating_hours: string;
  downtime_hours: string;
  unusual_loss_flagged: boolean;
  status: string;
}

export function ProductionPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();
  const canApprove = hasPermission("production.approve");

  const query = useQuery({
    queryKey: ["production-records", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=50` : "?page_size=50";
      return apiRequest<PaginatedResponse<ProductionRow>>(`/production/records/${qs}`);
    },
    retry: false,
  });

  const approveMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/production/records/${id}/approve/`, { method: "POST" }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["production-records"] });
      await qc.invalidateQueries({ queryKey: ["stock-balances"] });
    },
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <Factory className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Daily Production
        </h1>
        <p className="text-sm text-slate-600">
          Approving a production entry atomically posts incoming finished stock and outgoing raw
          stone movements.
        </p>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">Production Records</CardTitle>
        </CardHeader>
        <CardContent>
          {query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Date</th>
                    <th className="py-2 pr-4">Material</th>
                    <th className="py-2 pr-4">Produced</th>
                    <th className="py-2 pr-4">Hours / Down</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((r) => (
                    <tr key={r.id}>
                      <td className="py-2.5 pr-4">{r.production_date}</td>
                      <td className="py-2.5 pr-4 font-medium">{r.finished_material_name}</td>
                      <td className="tabular-nums py-2.5 pr-4">
                        {formatQuantity(r.finished_qty_produced, "MT", 3)}
                      </td>
                      <td className="tabular-nums py-2.5 pr-4 text-xs text-slate-600">
                        {r.operating_hours} / {r.downtime_hours} hrs
                      </td>
                      <td className="py-2.5 pr-4">
                        <Badge variant={r.status === "approved" ? "success" : "warning"}>
                          {r.status}
                        </Badge>
                        {r.unusual_loss_flagged && (
                          <Badge variant="danger" className="ml-1">
                            High Loss
                          </Badge>
                        )}
                      </td>
                      <td className="py-2.5">
                        {canApprove && r.status === "draft" && (
                          <Button
                            size="sm"
                            disabled={approveMutation.isPending}
                            onClick={() => approveMutation.mutate(r.id)}
                          >
                            Approve &amp; Post Stock
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">
              No production entries recorded yet.
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
