import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  Edit2,
  Eye,
  Fuel,
  Plus,
  Route as RouteIcon,
  Truck,
  UserCheck,
  X,
} from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { SearchableSelect } from "@/components/SearchableSelect";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR, formatQuantity } from "@/utils/format";

interface DriverRow {
  id: string;
  plant: string;
  plant_code: string;
  employee_id: string | null;
  employee_code: string;
  driver_code: string;
  full_name: string;
  mobile_number: string;
  driver_profile_id: string | null;
  licence_number: string;
  licence_category: string;
  licence_expiry: string | null;
  driving_experience: string | null;
  verification_status: string;
  assigned_vehicle: { id: string; registration_no: string; vehicle_type: string } | null;
  current_rate: { rate_type: string; rate_amount: string } | null;
  employee_status: string;
  status: string;
  is_active: boolean;
}

interface VehicleOptionRow {
  id: string;
  registration_no: string;
  vehicle_type: string;
  status: string;
  current_driver: { id: string; driver_code: string; full_name: string } | null;
}

interface TripRow {
  id: string;
  trip_no: string;
  trip_date: string;
  vehicle_reg: string;
  origin: string;
  destination: string;
  distance_km: string;
}

interface FuelHistoryRow {
  id: string;
  txn_no: string;
  txn_date: string;
  txn_type: string;
  vehicle_reg: string | null;
  quantity_litres: string;
  total_cost: string;
}

export function DriversPage() {
  const { activePlant, hasPermission } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const [viewingDriver, setViewingDriver] = useState<DriverRow | null>(null);
  const [editingDriver, setEditingDriver] = useState<DriverRow | null>(null);
  const [assigningDriver, setAssigningDriver] = useState<DriverRow | null>(null);
  const [historyDriver, setHistoryDriver] = useState<{
    driver: DriverRow;
    tab: "trips" | "fuel";
  } | null>(null);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Driver-specific edit fields (never duplicates name/mobile/salary)
  const [licenceNumber, setLicenceNumber] = useState("");
  const [licenceCategory, setLicenceCategory] = useState("");
  const [licenceExpiryDate, setLicenceExpiryDate] = useState("");
  const [drivingExperience, setDrivingExperience] = useState("");
  const [verificationStatus, setVerificationStatus] = useState("pending_verification");
  const [notes, setNotes] = useState("");

  // Assign vehicle state
  const [selectedVehicleId, setSelectedVehicleId] = useState("");
  const [assignDate, setAssignDate] = useState(() => new Date().toISOString().slice(0, 10));

  const canAddEmployee = hasPermission("employees.manage");
  const canManageFleet = hasPermission("fleet.manage");
  const canViewSalary = hasPermission("employees.salary_view");

  const query = useQuery({
    queryKey: ["drivers", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=100` : "?page_size=100";
      return apiRequest<PaginatedResponse<DriverRow>>(`/drivers/${qs}`);
    },
    retry: false,
  });

  const vehiclesQuery = useQuery({
    queryKey: ["vehicles", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=100` : "?page_size=100";
      return apiRequest<PaginatedResponse<VehicleOptionRow>>(`/vehicles/${qs}`);
    },
    enabled: Boolean(assigningDriver),
    retry: false,
  });

  const vehicleOptions = useMemo(
    () =>
      (vehiclesQuery.data?.results ?? [])
        .filter((v) => v.status === "active")
        .map((v) => ({
          value: v.id,
          label: v.registration_no,
          sublabel: v.current_driver
            ? `Current: ${v.current_driver.full_name}`
            : "Unassigned",
          badge: v.vehicle_type,
        })),
    [vehiclesQuery.data],
  );

  const tripsQuery = useQuery({
    queryKey: ["driver-trips", historyDriver?.driver.id],
    queryFn: () =>
      apiRequest<{ results: TripRow[] }>(`/drivers/${historyDriver!.driver.id}/trips/`),
    enabled: historyDriver?.tab === "trips",
    retry: false,
  });

  const fuelQuery = useQuery({
    queryKey: ["driver-fuel", historyDriver?.driver.id],
    queryFn: () =>
      apiRequest<{ results: FuelHistoryRow[] }>(
        `/drivers/${historyDriver!.driver.id}/fuel-history/`,
      ),
    enabled: historyDriver?.tab === "fuel",
    retry: false,
  });

  const updateProfileMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/driver-profiles/${editingDriver!.driver_profile_id}/`, {
        method: "PATCH",
        body: {
          licence_number: licenceNumber.trim(),
          licence_category: licenceCategory.trim(),
          licence_expiry_date: licenceExpiryDate || null,
          driving_experience: drivingExperience.trim() ? drivingExperience.trim() : null,
          verification_status: verificationStatus,
          notes: notes.trim(),
        },
      }),
    onSuccess: async () => {
      setEditingDriver(null);
      setSuccessMsg("Driver profile updated.");
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["drivers"] });
      await qc.invalidateQueries({ queryKey: ["employees"] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to update driver details.");
    },
  });

  const assignVehicleMutation = useMutation({
    mutationFn: () =>
      apiRequest("/driver-assignments/", {
        method: "POST",
        body: {
          vehicle: selectedVehicleId,
          driver: assigningDriver!.id,
          start_date: assignDate,
          is_exclusive: true,
        },
      }),
    onSuccess: async () => {
      setAssigningDriver(null);
      setSelectedVehicleId("");
      setSuccessMsg("Vehicle assigned successfully.");
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["drivers"] });
      await qc.invalidateQueries({ queryKey: ["vehicles"] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to assign vehicle.");
    },
  });

  const openEditProfile = (d: DriverRow) => {
    setErrorMsg(null);
    setEditingDriver(d);
    setLicenceNumber(d.licence_number ?? "");
    setLicenceCategory(d.licence_category ?? "");
    setLicenceExpiryDate(d.licence_expiry ?? "");
    setDrivingExperience(d.driving_experience ?? "");
    setVerificationStatus(d.verification_status || "pending_verification");
    setNotes("");
  };

  const verificationVariant = (v: string) => {
    if (v === "verified") return "success";
    if (v === "suspended") return "warning";
    return "neutral";
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <UserCheck className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Drivers
          </h1>
          <p className="text-sm text-slate-600">
            Automatically synced from Employees holding a Driver designation (single source of
            truth).
          </p>
        </div>
        {canAddEmployee && (
          <Button onClick={() => navigate("/employees?new=1&preset=driver")}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add Employee as Driver
          </Button>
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

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">
            {query.data ? `${query.data.count} driver(s)` : "Drivers"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {query.isPending ? (
            <p className="py-8 text-center text-sm text-slate-500">Loading drivers…</p>
          ) : query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Employee ID</th>
                    <th className="py-2 pr-4">Driver Name</th>
                    <th className="py-2 pr-4">Mobile</th>
                    <th className="py-2 pr-4">Licence No.</th>
                    <th className="py-2 pr-4">Expiry</th>
                    <th className="py-2 pr-4">Assigned Vehicle</th>
                    {canViewSalary && <th className="py-2 pr-4">Salary</th>}
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((d) => (
                    <tr key={d.id} className="hover:bg-slate-50">
                      <td className="py-2.5 pr-4 font-mono text-xs font-medium text-slate-700">
                        {d.employee_code}
                        {!d.employee_id && (
                          <Badge variant="warning" className="ml-1.5" title="Legacy unlinked record preserved from migration">
                            Legacy
                          </Badge>
                        )}
                      </td>
                      <td className="py-2.5 pr-4 font-medium text-slate-900">{d.full_name}</td>
                      <td className="py-2.5 pr-4 text-slate-600">{d.mobile_number || "—"}</td>
                      <td className="py-2.5 pr-4 font-mono text-xs">{d.licence_number || "—"}</td>
                      <td className="py-2.5 pr-4 text-slate-600">{d.licence_expiry ?? "—"}</td>
                      <td className="py-2.5 pr-4 font-mono text-xs text-slate-700">
                        {d.assigned_vehicle ? d.assigned_vehicle.registration_no : "Unassigned"}
                      </td>
                      {canViewSalary && (
                        <td className="tabular-nums py-2.5 pr-4 text-slate-800">
                          {d.current_rate
                            ? `${formatINR(d.current_rate.rate_amount)} / ${
                                d.current_rate.rate_type === "daily_wage" ? "day" : "mo"
                              }`
                            : "—"}
                        </td>
                      )}
                      <td className="py-2.5 pr-4">
                        <div className="flex flex-wrap gap-1">
                          <Badge variant={d.is_active && d.status === "active" ? "success" : "neutral"}>
                            {d.is_active ? d.status : "inactive"}
                          </Badge>
                          <Badge variant={verificationVariant(d.verification_status)}>
                            {d.verification_status.replace("_", " ")}
                          </Badge>
                        </div>
                      </td>
                      <td className="py-2.5 text-right">
                        <div className="inline-flex items-center gap-1">
                          <Button
                            variant="ghost"
                            size="sm"
                            title="View profile"
                            aria-label={`View ${d.full_name}`}
                            onClick={() => setViewingDriver(d)}
                          >
                            <Eye className="h-4 w-4" />
                          </Button>
                          {canManageFleet && d.driver_profile_id && (
                            <Button
                              variant="ghost"
                              size="sm"
                              title="Edit driver details"
                              aria-label={`Edit ${d.full_name}`}
                              onClick={() => openEditProfile(d)}
                            >
                              <Edit2 className="h-4 w-4" />
                            </Button>
                          )}
                          {canManageFleet && d.is_active && (
                            <Button
                              variant="ghost"
                              size="sm"
                              title="Assign vehicle"
                              aria-label={`Assign vehicle to ${d.full_name}`}
                              onClick={() => {
                                setErrorMsg(null);
                                setAssigningDriver(d);
                              }}
                            >
                              <Truck className="h-4 w-4" />
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Trip history"
                            aria-label={`Trip history for ${d.full_name}`}
                            onClick={() => setHistoryDriver({ driver: d, tab: "trips" })}
                          >
                            <RouteIcon className="h-4 w-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Fuel history"
                            aria-label={`Fuel history for ${d.full_name}`}
                            onClick={() => setHistoryDriver({ driver: d, tab: "fuel" })}
                          >
                            <Fuel className="h-4 w-4" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">
              No drivers registered yet. Add an employee with the Driver designation to sync
              automatically.
            </p>
          )}
        </CardContent>
      </Card>

      {/* View Driver Profile */}
      {viewingDriver && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">
                {viewingDriver.employee_code} — {viewingDriver.full_name}
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setViewingDriver(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <span className="text-xs text-slate-500">Mobile</span>
                <p>{viewingDriver.mobile_number || "—"}</p>
              </div>
              <div>
                <span className="text-xs text-slate-500">Plant</span>
                <p>{viewingDriver.plant_code}</p>
              </div>
              <div>
                <span className="text-xs text-slate-500">Licence No.</span>
                <p className="font-mono text-xs">{viewingDriver.licence_number || "—"}</p>
              </div>
              <div>
                <span className="text-xs text-slate-500">Category</span>
                <p>{viewingDriver.licence_category || "—"}</p>
              </div>
              <div>
                <span className="text-xs text-slate-500">Expiry</span>
                <p>{viewingDriver.licence_expiry ?? "—"}</p>
              </div>
              <div>
                <span className="text-xs text-slate-500">Experience</span>
                <p>
                  {viewingDriver.driving_experience
                    ? `${viewingDriver.driving_experience} yrs`
                    : "—"}
                </p>
              </div>
              <div className="col-span-2">
                <span className="text-xs text-slate-500">Assigned Vehicle</span>
                <p className="font-mono text-xs">
                  {viewingDriver.assigned_vehicle?.registration_no ?? "Unassigned"}
                </p>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Edit Driver-Specific Details */}
      {editingDriver && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-lg">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">
                Edit Driver Profile: {editingDriver.employee_code} ({editingDriver.full_name})
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setEditingDriver(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-xs text-slate-500">
                To change name, mobile number, designation, salary, or employment status, edit the
                linked Employee record.
              </p>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Licence number</label>
                  <input
                    value={licenceNumber}
                    onChange={(e) => setLicenceNumber(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">
                    Licence category
                  </label>
                  <input
                    value={licenceCategory}
                    onChange={(e) => setLicenceCategory(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Expiry date</label>
                  <input
                    type="date"
                    value={licenceExpiryDate}
                    onChange={(e) => setLicenceExpiryDate(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">
                    Experience (years)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="0.5"
                    value={drivingExperience}
                    onChange={(e) => setDrivingExperience(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="block text-xs font-medium text-slate-700">
                    Verification status
                  </label>
                  <select
                    value={verificationStatus}
                    onChange={(e) => setVerificationStatus(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  >
                    <option value="pending_verification">Pending Verification</option>
                    <option value="verified">Verified</option>
                    <option value="suspended">Suspended</option>
                  </select>
                </div>
                <div className="sm:col-span-2">
                  <label className="block text-xs font-medium text-slate-700">Notes</label>
                  <input
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setEditingDriver(null)}>
                  Cancel
                </Button>
                <Button
                  disabled={updateProfileMutation.isPending}
                  onClick={() => updateProfileMutation.mutate()}
                >
                  Save profile
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Assign Vehicle Modal */}
      {assigningDriver && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">
                Assign Vehicle to {assigningDriver.full_name}
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setAssigningDriver(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              <SearchableSelect
                label="Vehicle"
                placeholder="Select active vehicle…"
                searchPlaceholder="Search registration…"
                options={vehicleOptions}
                value={selectedVehicleId}
                onChange={setSelectedVehicleId}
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
                <Button variant="outline" onClick={() => setAssigningDriver(null)}>
                  Cancel
                </Button>
                <Button
                  disabled={!selectedVehicleId || assignVehicleMutation.isPending}
                  onClick={() => assignVehicleMutation.mutate()}
                >
                  Assign
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Trip & Fuel History Modal */}
      {historyDriver && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-2xl">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">
                {historyDriver.driver.employee_code} — {historyDriver.driver.full_name}
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setHistoryDriver(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex gap-2 border-b border-slate-200 pb-2">
                <Button
                  variant={historyDriver.tab === "trips" ? "default" : "outline"}
                  size="sm"
                  onClick={() =>
                    setHistoryDriver({ driver: historyDriver.driver, tab: "trips" })
                  }
                >
                  Trip History
                </Button>
                <Button
                  variant={historyDriver.tab === "fuel" ? "default" : "outline"}
                  size="sm"
                  onClick={() =>
                    setHistoryDriver({ driver: historyDriver.driver, tab: "fuel" })
                  }
                >
                  Fuel History
                </Button>
              </div>

              {historyDriver.tab === "trips" ? (
                tripsQuery.isPending ? (
                  <p className="py-6 text-center text-sm text-slate-500">Loading trips…</p>
                ) : tripsQuery.data && tripsQuery.data.results.length > 0 ? (
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 uppercase text-slate-500">
                      <tr>
                        <th className="py-1.5 pr-3">Date</th>
                        <th className="py-1.5 pr-3">Trip No.</th>
                        <th className="py-1.5 pr-3">Vehicle</th>
                        <th className="py-1.5 pr-3">Route</th>
                        <th className="py-1.5">Distance</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {tripsQuery.data.results.map((t) => (
                        <tr key={t.id}>
                          <td className="py-2 pr-3">{t.trip_date}</td>
                          <td className="py-2 pr-3 font-mono">{t.trip_no}</td>
                          <td className="py-2 pr-3 font-mono">{t.vehicle_reg}</td>
                          <td className="py-2 pr-3">
                            {t.origin} → {t.destination}
                          </td>
                          <td className="py-2 tabular-nums">
                            {formatQuantity(t.distance_km, "km", 1)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <p className="py-6 text-center text-sm text-slate-500">No trips recorded.</p>
                )
              ) : fuelQuery.isPending ? (
                <p className="py-6 text-center text-sm text-slate-500">Loading fuel history…</p>
              ) : fuelQuery.data && fuelQuery.data.results.length > 0 ? (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 uppercase text-slate-500">
                    <tr>
                      <th className="py-1.5 pr-3">Date</th>
                      <th className="py-1.5 pr-3">Type</th>
                      <th className="py-1.5 pr-3">Vehicle</th>
                      <th className="py-1.5 pr-3">Litres</th>
                      <th className="py-1.5">Total Cost</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {fuelQuery.data.results.map((f) => (
                      <tr key={f.id}>
                        <td className="py-2 pr-3">{f.txn_date}</td>
                        <td className="py-2 pr-3 capitalize">{f.txn_type.replace("_", " ")}</td>
                        <td className="py-2 pr-3 font-mono">{f.vehicle_reg ?? "—"}</td>
                        <td className="py-2 pr-3 tabular-nums">
                          {formatQuantity(f.quantity_litres, "L", 2)}
                        </td>
                        <td className="py-2 tabular-nums font-medium">
                          {formatINR(f.total_cost)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="py-6 text-center text-sm text-slate-500">
                  No fuel records linked to this driver.
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
