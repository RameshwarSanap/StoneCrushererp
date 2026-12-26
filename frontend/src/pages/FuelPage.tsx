import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Fuel } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { SearchableSelect } from "@/components/SearchableSelect";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest, generateIdempotencyKey } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR, formatQuantity } from "@/utils/format";

interface TankRow {
  id: string;
  code: string;
  name: string;
  capacity_l: string;
  current_level_l: string;
  low_stock_threshold_l: string;
  is_low_stock: boolean;
}

interface VehicleOptionRow {
  id: string;
  registration_no: string;
  vehicle_type: string;
  current_driver: { id: string; driver_code: string; full_name: string } | null;
}

interface EligibleDriverRow {
  id: string;
  employee_code: string;
  full_name: string;
  verification_status: string;
}

interface FuelTxnRow {
  id: string;
  txn_no: string;
  txn_date: string;
  txn_type: string;
  vehicle_reg: string | null;
  tank_code: string | null;
  quantity_litres: string;
  price_per_litre: string;
  total_cost: string;
  anomaly_flagged: boolean;
  anomaly_reason: string;
}

export function FuelPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();

  const [txnType, setTxnType] = useState("direct_external");
  const [qty, setQty] = useState("");
  const [price, setPrice] = useState("");
  const [tankId, setTankId] = useState("");
  const [vehicleId, setVehicleId] = useState("");
  const [driverId, setDriverId] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canRecord = hasPermission("fuel.record");

  const tanksQuery = useQuery({
    queryKey: ["fuel-tanks", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=20` : "?page_size=20";
      return apiRequest<PaginatedResponse<TankRow>>(`/fuel/tanks/${qs}`);
    },
    retry: false,
  });

  const vehiclesQuery = useQuery({
    queryKey: ["vehicles", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=100` : "?page_size=100";
      return apiRequest<PaginatedResponse<VehicleOptionRow>>(`/vehicles/${qs}`);
    },
    retry: false,
  });

  const driversQuery = useQuery({
    queryKey: ["drivers-eligible", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id
        ? `?plant=${activePlant.id}&eligible_only=1&page_size=100`
        : "?eligible_only=1&page_size=100";
      return apiRequest<PaginatedResponse<EligibleDriverRow>>(`/drivers/${qs}`);
    },
    retry: false,
  });

  const txnsQuery = useQuery({
    queryKey: ["fuel-txns", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=25` : "?page_size=25";
      return apiRequest<PaginatedResponse<FuelTxnRow>>(`/fuel/transactions/${qs}`);
    },
    retry: false,
  });

  const tankOptions = useMemo(
    () =>
      (tanksQuery.data?.results ?? []).map((t) => ({
        value: t.id,
        label: `${t.code} — ${t.name}`,
        sublabel: `${formatQuantity(t.current_level_l, "L", 0)}`,
      })),
    [tanksQuery.data],
  );

  const vehicleOptions = useMemo(
    () =>
      (vehiclesQuery.data?.results ?? []).map((v) => ({
        value: v.id,
        label: v.registration_no,
        sublabel: v.current_driver ? v.current_driver.full_name : "Unassigned",
        badge: v.vehicle_type,
      })),
    [vehiclesQuery.data],
  );

  const driverOptions = useMemo(
    () =>
      (driversQuery.data?.results ?? []).map((d) => ({
        value: d.id,
        label: d.full_name,
        sublabel: d.employee_code,
        badge: d.verification_status === "verified" ? "Verified" : "Pending",
      })),
    [driversQuery.data],
  );

  const handleVehicleChange = (newVehicleId: string) => {
    setVehicleId(newVehicleId);
    const veh = vehiclesQuery.data?.results.find((v) => v.id === newVehicleId);
    if (veh?.current_driver) {
      setDriverId(veh.current_driver.id);
    }
  };

  const previewTotal =
    Number.isFinite(Number(qty)) && Number.isFinite(Number(price))
      ? Number(qty) * Number(price)
      : 0;

  const recordMutation = useMutation({
    mutationFn: () =>
      apiRequest<FuelTxnRow>("/fuel/transactions/", {
        method: "POST",
        idempotencyKey: generateIdempotencyKey(),
        body: {
          txn_date: new Date().toISOString().slice(0, 10),
          txn_type: txnType,
          tank: tankId || null,
          vehicle: vehicleId || null,
          driver: driverId || null,
          quantity_litres: qty,
          price_per_litre: price || "0",
        },
      }),
    onSuccess: async (res) => {
      setMessage(`Recorded ${res.txn_no} (${formatQuantity(res.quantity_litres, "L", 2)}).`);
      setErrorMsg(null);
      setQty("");
      await qc.invalidateQueries({ queryKey: ["fuel-tanks"] });
      await qc.invalidateQueries({ queryKey: ["fuel-txns"] });
      await qc.invalidateQueries({ queryKey: ["driver-fuel"] });
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Failed to save fuel."),
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <Fuel className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Diesel &amp; Fuel
        </h1>
        <p className="text-sm text-slate-600">
          Track internal diesel tanks and vehicle dispensing with zero double-counted expenses.
        </p>
      </div>

      {tanksQuery.data && tanksQuery.data.results.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {tanksQuery.data.results.map((tank) => (
            <Card key={tank.id}>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center justify-between text-sm">
                  <span>
                    {tank.code} — {tank.name}
                  </span>
                  {tank.is_low_stock && <Badge variant="warning">Low Stock</Badge>}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="tabular-nums text-xl font-semibold text-slate-900">
                  {formatQuantity(tank.current_level_l, "L", 1)}
                </div>
                <p className="text-xs text-slate-500">
                  Capacity: {formatQuantity(tank.capacity_l, "L", 0)}
                </p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {message && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {message}
        </div>
      )}
      {errorMsg && (
        <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {errorMsg}
        </div>
      )}

      {canRecord && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Quick Fuel Entry</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="fl-type" className="block text-xs font-medium text-slate-700">
                Type
              </label>
              <select
                id="fl-type"
                value={txnType}
                onChange={(e) => setTxnType(e.target.value)}
                className="mt-1 min-h-[38px] w-full rounded-md border border-slate-300 px-3 text-sm"
              >
                <option value="direct_external">Direct External</option>
                <option value="tank_purchase">Tank Purchase</option>
                <option value="internal_dispense">Internal Dispense</option>
              </select>
            </div>
            <div>
              <label htmlFor="fl-qty" className="block text-xs font-medium text-slate-700">
                Litres (L)
              </label>
              <input
                id="fl-qty"
                type="number"
                inputMode="decimal"
                step="0.01"
                value={qty}
                onChange={(e) => setQty(e.target.value)}
                placeholder="50"
                className="mt-1 min-h-[38px] w-full rounded-md border border-slate-300 px-3 text-sm"
              />
            </div>
            <div>
              <label htmlFor="fl-price" className="block text-xs font-medium text-slate-700">
                Price / L (₹)
              </label>
              <input
                id="fl-price"
                type="number"
                inputMode="decimal"
                step="0.01"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                placeholder="95"
                className="mt-1 min-h-[38px] w-full rounded-md border border-slate-300 px-3 text-sm"
              />
            </div>
            <SearchableSelect
              id="fl-tank"
              label="Diesel Tank (optional)"
              placeholder="Select tank…"
              searchPlaceholder="Search tank…"
              options={tankOptions}
              value={tankId}
              onChange={setTankId}
              allowClear
            />
            <SearchableSelect
              id="fl-veh"
              label="Vehicle (optional)"
              placeholder="Select vehicle…"
              searchPlaceholder="Search registration…"
              options={vehicleOptions}
              value={vehicleId}
              onChange={handleVehicleChange}
              allowClear
            />
            <SearchableSelect
              id="fl-driver"
              label="Driver (auto-suggested)"
              placeholder="Select eligible driver…"
              searchPlaceholder="Search name or employee ID…"
              options={driverOptions}
              value={driverId}
              onChange={setDriverId}
              allowClear
            />
            <div className="flex items-center justify-between sm:col-span-2 lg:col-span-3">
              <div className="text-sm text-slate-700">
                Estimated Total:{" "}
                <strong className="tabular-nums text-slate-900" data-testid="fuel-preview-total">
                  {formatINR(previewTotal)}
                </strong>
              </div>
              <Button
                disabled={!qty || Number(qty) <= 0 || recordMutation.isPending}
                onClick={() => recordMutation.mutate()}
              >
                {recordMutation.isPending ? "Recording…" : "Record Fuel"}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">Recent Fuel Transactions</CardTitle>
        </CardHeader>
        <CardContent>
          {txnsQuery.data && txnsQuery.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Date</th>
                    <th className="py-2 pr-4">Type</th>
                    <th className="py-2 pr-4">Vehicle / Tank</th>
                    <th className="py-2 pr-4">Qty</th>
                    <th className="py-2 pr-4">Total Cost</th>
                    <th className="py-2">Review</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {txnsQuery.data.results.map((t) => (
                    <tr key={t.id}>
                      <td className="py-2.5 pr-4">{t.txn_date}</td>
                      <td className="py-2.5 pr-4 capitalize">{t.txn_type.replace("_", " ")}</td>
                      <td className="py-2.5 pr-4 font-mono text-xs">
                        {t.vehicle_reg ?? t.tank_code ?? "—"}
                      </td>
                      <td className="tabular-nums py-2.5 pr-4">
                        {formatQuantity(t.quantity_litres, "L", 2)}
                      </td>
                      <td className="tabular-nums py-2.5 pr-4 font-medium">
                        {formatINR(t.total_cost)}
                      </td>
                      <td className="py-2.5">
                        {t.anomaly_flagged ? (
                          <Badge variant="warning" title={t.anomaly_reason}>
                            <AlertTriangle className="mr-1 h-3 w-3" aria-hidden="true" />
                            Review
                          </Badge>
                        ) : (
                          <Badge variant="success">OK</Badge>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">No fuel transactions recorded.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
