import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Wrench } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface MaintenanceRow {
  id: string;
  record_no: string;
  vehicle_reg: string | null;
  asset_name: string;
  maintenance_type: string;
  reported_date: string;
  labour_cost: string;
  spare_part_cost: string;
  total_cost: string;
  status: string;
}

export function MaintenancePage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();
  const canApprove = hasPermission("maintenance.approve");

  const query = useQuery({
    queryKey: ["maintenance", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=50` : "?page_size=50";
      return apiRequest<PaginatedResponse<MaintenanceRow>>(`/maintenance/${qs}`);
    },
    retry: false,
  });

  const approveMutation = useMutation({
    mutationFn: (id: string) => apiRequest(`/maintenance/${id}/approve/`, { method: "POST" }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["maintenance"] });
    },
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <Wrench className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Maintenance
        </h1>
        <p className="text-sm text-slate-600">
          Preventive, corrective, and breakdown logs posting once to finance upon approval.
        </p>
      </div>
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">Maintenance Records</CardTitle>
        </CardHeader>
        <CardContent>
          {query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Record</th>
                    <th className="py-2 pr-4">Asset</th>
                    <th className="py-2 pr-4">Type</th>
                    <th className="py-2 pr-4">Total Cost</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((m) => (
                    <tr key={m.id}>
                      <td className="py-2.5 pr-4 font-mono text-xs">{m.record_no}</td>
                      <td className="py-2.5 pr-4">{m.vehicle_reg ?? (m.asset_name || "—")}</td>
                      <td className="py-2.5 pr-4 capitalize">
                        {m.maintenance_type.replace("_", " ")}
                      </td>
                      <td className="tabular-nums py-2.5 pr-4 font-medium">
                        {formatINR(m.total_cost)}
                      </td>
                      <td className="py-2.5 pr-4">
                        <Badge variant={m.status === "approved" ? "success" : "warning"}>
                          {m.status}
                        </Badge>
                      </td>
                      <td className="py-2.5">
                        {canApprove && m.status === "reported" && (
                          <Button
                            size="sm"
                            disabled={approveMutation.isPending}
                            onClick={() => approveMutation.mutate(m.id)}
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
            <p className="py-8 text-center text-sm text-slate-500">
              No maintenance records logged yet.
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
