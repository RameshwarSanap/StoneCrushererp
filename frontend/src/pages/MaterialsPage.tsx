import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Layers } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatQuantity } from "@/utils/format";

interface MaterialRow {
  id: string;
  code: string;
  name: string;
  category: string;
  base_unit: string;
  low_stock_threshold: string;
  is_active: boolean;
}

export function MaterialsPage() {
  const { hasPermission } = useAuth();
  const qc = useQueryClient();
  const canManage = hasPermission("inventory.approve");

  const query = useQuery({
    queryKey: ["materials"],
    queryFn: () => apiRequest<PaginatedResponse<MaterialRow>>("/materials/?page_size=50"),
    retry: false,
  });

  const seedMutation = useMutation({
    mutationFn: () => apiRequest("/materials/seed-defaults/", { method: "POST" }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["materials"] });
    },
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <Layers className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Materials
          </h1>
          <p className="text-sm text-slate-600">
            Aggregate grades, raw stone, stone dust, M-sand, GSB, and low-stock thresholds.
          </p>
        </div>
        {canManage && (
          <Button
            variant="outline"
            disabled={seedMutation.isPending}
            onClick={() => seedMutation.mutate()}
          >
            Seed standard materials
          </Button>
        )}
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">
            {query.data ? `${query.data.count} material(s)` : "Catalog"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Code</th>
                    <th className="py-2 pr-4">Name</th>
                    <th className="py-2 pr-4">Category</th>
                    <th className="py-2 pr-4">Low-Stock Threshold</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((m) => (
                    <tr key={m.id}>
                      <td className="py-2.5 pr-4 font-mono text-xs font-semibold">{m.code}</td>
                      <td className="py-2.5 pr-4 font-medium text-slate-900">{m.name}</td>
                      <td className="py-2.5 pr-4 capitalize">{m.category}</td>
                      <td className="tabular-nums py-2.5 pr-4">
                        {formatQuantity(m.low_stock_threshold, "MT", 3)}
                      </td>
                      <td className="py-2.5">
                        <Badge variant={m.is_active ? "success" : "neutral"}>
                          {m.is_active ? "Active" : "Inactive"}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">
              No materials configured yet.
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
