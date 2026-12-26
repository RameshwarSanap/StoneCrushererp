import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Boxes } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatQuantity } from "@/utils/format";

interface StockBalanceRow {
  id: string;
  location_name: string;
  material_code: string;
  material_name: string;
  base_unit: string;
  quantity_on_hand: string;
  is_low_stock: boolean;
}

interface StockMovementRow {
  id: string;
  location_code: string;
  material_code: string;
  movement_type: string;
  quantity_delta: string;
  balance_after: string;
  reason: string;
  created_at: string;
}

export function InventoryPage() {
  const { activePlant } = useAuth();
  const [tab, setTab] = useState<"balances" | "ledger">("balances");

  const balancesQuery = useQuery({
    queryKey: ["stock-balances", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=100` : "?page_size=100";
      return apiRequest<PaginatedResponse<StockBalanceRow>>(`/inventory/balances/${qs}`);
    },
    retry: false,
  });

  const ledgerQuery = useQuery({
    queryKey: ["stock-movements", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=50` : "?page_size=50";
      return apiRequest<PaginatedResponse<StockMovementRow>>(`/inventory/movements/${qs}`);
    },
    enabled: tab === "ledger",
    retry: false,
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <Boxes className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Inventory
          </h1>
          <p className="text-sm text-slate-600">
            Authoritative stock movement ledger. Direct balance edits are blocked.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setTab("balances")}
            className={`rounded-md px-3 py-1.5 text-sm font-medium ${
              tab === "balances"
                ? "bg-amber-600 text-white"
                : "border border-slate-300 bg-white text-slate-700"
            }`}
          >
            Stock Balances
          </button>
          <button
            type="button"
            onClick={() => setTab("ledger")}
            className={`rounded-md px-3 py-1.5 text-sm font-medium ${
              tab === "ledger"
                ? "bg-amber-600 text-white"
                : "border border-slate-300 bg-white text-slate-700"
            }`}
          >
            Movement Ledger
          </button>
        </div>
      </div>

      {tab === "balances" ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm text-slate-600">
              Current Stock ({activePlant?.code ?? "All"})
            </CardTitle>
          </CardHeader>
          <CardContent>
            {balancesQuery.isPending ? (
              <p className="py-8 text-center text-sm text-slate-500">Loading stock…</p>
            ) : balancesQuery.data && balancesQuery.data.results.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="py-2 pr-4">Material</th>
                      <th className="py-2 pr-4">Location</th>
                      <th className="py-2 pr-4">On Hand</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {balancesQuery.data.results.map((b) => (
                      <tr key={b.id}>
                        <td className="py-2.5 pr-4 font-medium text-slate-900">
                          {b.material_name}{" "}
                          <span className="font-mono text-xs text-slate-500">
                            ({b.material_code})
                          </span>
                        </td>
                        <td className="py-2.5 pr-4 text-slate-600">{b.location_name}</td>
                        <td className="tabular-nums py-2.5 pr-4 font-semibold">
                          {formatQuantity(b.quantity_on_hand, "MT", 3)}
                        </td>
                        <td className="py-2.5">
                          <Badge variant={b.is_low_stock ? "warning" : "success"}>
                            {b.is_low_stock ? "Low Stock" : "Healthy"}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="py-8 text-center text-sm text-slate-500">No stock balances recorded.</p>
            )}
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm text-slate-600">Immutable Movement Ledger</CardTitle>
          </CardHeader>
          <CardContent>
            {ledgerQuery.data && ledgerQuery.data.results.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="py-2 pr-4">Material</th>
                      <th className="py-2 pr-4">Type</th>
                      <th className="py-2 pr-4">Delta</th>
                      <th className="py-2 pr-4">Balance After</th>
                      <th className="py-2">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {ledgerQuery.data.results.map((m) => (
                      <tr key={m.id}>
                        <td className="py-2.5 pr-4 font-mono text-xs">{m.material_code}</td>
                        <td className="py-2.5 pr-4 capitalize">
                          {m.movement_type.replace("_", " ")}
                        </td>
                        <td className="tabular-nums py-2.5 pr-4 font-medium">
                          {Number(m.quantity_delta) > 0 ? "+" : ""}
                          {m.quantity_delta} MT
                        </td>
                        <td className="tabular-nums py-2.5 pr-4">{m.balance_after} MT</td>
                        <td className="py-2.5 text-slate-600">{m.reason || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="py-8 text-center text-sm text-slate-500">No stock movements yet.</p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
