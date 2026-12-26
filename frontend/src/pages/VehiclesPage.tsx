import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Route as RouteIcon, Truck, UserPlus, X } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { SearchableSelect } from "@/components/SearchableSelect";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatQuantity } from "@/utils/format";

interface VehicleRow {
  id: string;
  registration_no: string;
  vehicle_type: string;
  manufacturer: string;
  model_name: string;
  odometer_km: string;
  engine_hours: string;
  status: string;
  insurance_expiry: string | null;
  current_driver: {
    id: string;
    employee_id: string | null;
    driver_code: string;
    full_name: string;
  } | null;
}

interface EligibleDriverRow {
  id: string;
  employee_code: string;
  full_name: string;
  verification_status: string;
}

export function VehiclesPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();

  const [showAdd, setShowAdd] = useState(false);
  const [showTrip, setShowTrip] = useState(false);
  const [assigningVehicle, setAssigningVehicle] = useState<VehicleRow | null>(null);

  const [regNo, setRegNo] = useState("");
  const [vType, setVType] = useState("dumper");
  const [assignDriverId, setAssignDriverId] = useState("");
  const [assignDate, setAssignDate] = useState(() => new Date().toISOString().slice(0, 10));

  // Trip entry state
  const [tripVehicleId, setTripVehicleId] = useState("");
  const [tripDriverId, setTripDriverId] = useState("");
  const [tripOrigin, setTripOrigin] = useState("");
  const [tripDest, setTripDest] = useState("");
  const [tripStartOdo, setTripStartOdo] = useState("0");
  const [tripEndOdo, setTripEndOdo] = useState("0");

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const canManage = hasPermission("fleet.manage");

  const query = useQuery({
    queryKey: ["vehicles", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=100` : "?page_size=100";
      return apiRequest<PaginatedResponse<VehicleRow>>(`/vehicles/${qs}`);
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
    enabled: canManage && (Boolean(assigningVehicle) || showTrip),
    retry: false,
  });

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

  const vehicleOptions = useMemo(
    () =>
      (query.data?.results ?? []).map((v) => ({
        value: v.id,
        label: v.registration_no,
        sublabel: v.current_driver ? v.current_driver.full_name : "Unassigned",
        badge: v.vehicle_type,
      })),
    [query.data],
  );

  const createMutation = useMutation({
    mutationFn: () =>
      apiRequest("/vehicles/", {
        method: "POST",
        body: {
          plant: activePlant?.id,
          registration_no: regNo.trim().toUpperCase(),
          vehicle_type: vType,
        },
      }),
    onSuccess: async () => {
      setShowAdd(false);
      setRegNo("");
      setSuccessMsg("Vehicle registered.");
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["vehicles"] });
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Failed to add vehicle."),
  });

  const assignMutation = useMutation({
    mutationFn: () =>
      apiRequest("/driver-assignments/", {
        method: "POST",
        body: {
          vehicle: assigningVehicle!.id,
          driver: assignDriverId,
          start_date: assignDate,
          is_exclusive: true,
        },
      }),
    onSuccess: async () => {
      setAssigningVehicle(null);
      setAssignDriverId("");
      setSuccessMsg("Driver assigned to vehicle.");
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["vehicles"] });
      await qc.invalidateQueries({ queryKey: ["drivers"] });
    },
    onError: (err) =>
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to assign driver."),
  });

  const tripMutation = useMutation({
    mutationFn: () =>
      apiRequest("/trips/", {
        method: "POST",
        body: {
          plant: activePlant?.id,
          vehicle: tripVehicleId,
          driver: tripDriverId || null,
          trip_date: new Date().toISOString().slice(0, 10),
          origin: tripOrigin.trim(),
          destination: tripDest.trim(),
          start_odometer: tripStartOdo || "0",
          end_odometer: tripEndOdo || "0",
        },
      }),
    onSuccess: async () => {
      setShowTrip(false);
      setTripVehicleId("");
      setTripDriverId("");
      setTripOrigin("");
      setTripDest("");
      setSuccessMsg("Vehicle trip recorded.");
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["driver-trips"] });
    },
    onError: (err) =>
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to record trip."),
  });

  const handleTripVehicleChange = (vehId: string) => {
    setTripVehicleId(vehId);
    const veh = query.data?.results.find((v) => v.id === vehId);
    if (veh?.current_driver) {
      setTripDriverId(veh.current_driver.id);
    } else {
      setTripDriverId("");
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <Truck className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Vehicles &amp; Machinery
          </h1>
          <p className="text-sm text-slate-600">
            Plant fleet tracking, eligible driver assignments, trip entry, and expiry visibility.
          </p>
        </div>
        {canManage && activePlant && (
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setShowTrip((v) => !v)}>
              <RouteIcon className="h-4 w-4" aria-hidden="true" />
              Record trip
            </Button>
            <Button onClick={() => setShowAdd((v) => !v)}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add vehicle
            </Button>
          </div>
        )}
      </div>

      {successMsg && (
        <div
          role="status"
          className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
        >
          <span>{successMsg}</span>
          <button type="button" onClick={() => setSuccessMsg(null)} aria-label="Dismiss">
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

      {showAdd && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Register Vehicle ({activePlant?.code})</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap items-end gap-3">
            <div>
              <label htmlFor="veh-reg" className="block text-xs font-medium text-slate-700">
                Registration No.
              </label>
              <input
                id="veh-reg"
                value={regNo}
                onChange={(e) => setRegNo(e.target.value)}
                placeholder="MH-12-AB-1234"
                className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="veh-type" className="block text-xs font-medium text-slate-700">
                Type
              </label>
              <select
                id="veh-type"
                value={vType}
                onChange={(e) => setVType(e.target.value)}
                className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="dumper">Dumper</option>
                <option value="truck">Truck</option>
                <option value="jcb">JCB</option>
                <option value="excavator">Excavator</option>
                <option value="loader">Loader</option>
                <option value="tractor">Tractor</option>
              </select>
            </div>
            <Button
              disabled={!regNo.trim() || createMutation.isPending}
              onClick={() => createMutation.mutate()}
            >
              Save
            </Button>
          </CardContent>
        </Card>
      )}

      {showTrip && (
        <Card className="border-amber-200">
          <CardHeader>
            <CardTitle className="text-base">Record Vehicle Trip</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-3">
            <SearchableSelect
              label="Vehicle *"
              placeholder="Select vehicle…"
              options={vehicleOptions}
              value={tripVehicleId}
              onChange={handleTripVehicleChange}
            />
            <SearchableSelect
              label="Driver (auto-suggested)"
              placeholder="Select eligible driver…"
              options={driverOptions}
              value={tripDriverId}
              onChange={setTripDriverId}
              allowClear
            />
            <div>
              <label className="block text-xs font-medium text-slate-700">Origin</label>
              <input
                value={tripOrigin}
                onChange={(e) => setTripOrigin(e.target.value)}
                placeholder="Quarry / Plant"
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Destination</label>
              <input
                value={tripDest}
                onChange={(e) => setTripDest(e.target.value)}
                placeholder="Site / Customer"
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Start Odometer (km)</label>
              <input
                type="number"
                value={tripStartOdo}
                onChange={(e) => setTripStartOdo(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">End Odometer (km)</label>
              <input
                type="number"
                value={tripEndOdo}
                onChange={(e) => setTripEndOdo(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="flex gap-2 sm:col-span-3">
              <Button
                disabled={!tripVehicleId || tripMutation.isPending}
                onClick={() => tripMutation.mutate()}
              >
                Save trip
              </Button>
              <Button variant="outline" onClick={() => setShowTrip(false)}>
                Cancel
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">
            {query.data ? `${query.data.count} vehicle(s)` : "Fleet"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {query.isPending ? (
            <p className="py-8 text-center text-sm text-slate-500">Loading vehicles…</p>
          ) : query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Registration</th>
                    <th className="py-2 pr-4">Type</th>
                    <th className="py-2 pr-4">Current Driver</th>
                    <th className="py-2 pr-4">Odometer</th>
                    <th className="py-2 pr-4">Engine Hrs</th>
                    <th className="py-2 pr-4">Insurance Expiry</th>
                    <th className="py-2 pr-4">Status</th>
                    {canManage && <th className="py-2 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((v) => (
                    <tr key={v.id}>
                      <td className="py-2.5 pr-4 font-mono text-xs font-semibold text-slate-900">
                        {v.registration_no}
                      </td>
                      <td className="py-2.5 pr-4 capitalize text-slate-700">{v.vehicle_type}</td>
                      <td className="py-2.5 pr-4 text-slate-700">
                        {v.current_driver ? (
                          <span>
                            {v.current_driver.full_name}{" "}
                            <span className="font-mono text-xs text-slate-500">
                              ({v.current_driver.driver_code})
                            </span>
                          </span>
                        ) : (
                          <span className="text-slate-400">Unassigned</span>
                        )}
                      </td>
                      <td className="tabular-nums py-2.5 pr-4">
                        {formatQuantity(v.odometer_km, "km", 1)}
                      </td>
                      <td className="tabular-nums py-2.5 pr-4">
                        {formatQuantity(v.engine_hours, "hrs", 1)}
                      </td>
                      <td className="py-2.5 pr-4 text-slate-600">{v.insurance_expiry ?? "—"}</td>
                      <td className="py-2.5 pr-4">
                        <Badge variant={v.status === "active" ? "success" : "warning"}>
                          {v.status.replace("_", " ")}
                        </Badge>
                      </td>
                      {canManage && (
                        <td className="py-2.5 text-right">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              setErrorMsg(null);
                              setAssigningVehicle(v);
                            }}
                          >
                            <UserPlus className="h-3.5 w-3.5" />
                            Assign
                          </Button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">No vehicles registered yet.</p>
          )}
        </CardContent>
      </Card>

      {assigningVehicle && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">
                Assign Driver to {assigningVehicle.registration_no}
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setAssigningVehicle(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              <SearchableSelect
                label="Eligible Active Driver"
                placeholder="Search driver name or ID…"
                options={driverOptions}
                value={assignDriverId}
                onChange={setAssignDriverId}
              />
              <div>
                <label className="block text-xs font-medium text-slate-700">Start date</label>
                <input
                  type="date"
                  value={assignDate}
                  onChange={(e) => setAssignDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setAssigningVehicle(null)}>
                  Cancel
                </Button>
                <Button
                  disabled={!assignDriverId || assignMutation.isPending}
                  onClick={() => assignMutation.mutate()}
                >
                  Assign driver
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
