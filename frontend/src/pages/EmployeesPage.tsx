import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  Edit2,
  Eye,
  History,
  Plus,
  Search,
  Settings2,
  Truck,
  UserMinus,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { SearchableSelect } from "@/components/SearchableSelect";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface DesignationRow {
  id: string;
  code: string;
  name: string;
  category: string;
  is_driver_role: boolean;
  is_system: boolean;
  is_active: boolean;
}

interface SalaryRate {
  id: string;
  rate_type: string;
  rate_amount: string;
  overtime_hourly_rate: string;
  effective_from: string;
  effective_to: string | null;
  reason?: string;
}

interface DriverProfileInfo {
  id: string;
  fleet_driver_id: string | null;
  licence_number: string;
  licence_category: string;
  licence_expiry_date: string | null;
  driving_experience: string | null;
  verification_status: string;
  is_active: boolean;
  notes: string;
}

interface EmployeeRow {
  id: string;
  employee_code: string;
  full_name: string;
  mobile_number?: string;
  address?: string;
  designation: string;
  designation_ref: string | null;
  designation_code: string;
  designation_name: string;
  designation_category?: string;
  is_driver: boolean;
  department: string;
  employment_type: string;
  salary_type?: string;
  joining_date?: string;
  plant: string;
  plant_code: string;
  plant_name: string;
  status: string;
  emergency_contact?: string;
  notes?: string;
  is_active: boolean;
  current_rate?: SalaryRate | null;
  driver_profile_info?: DriverProfileInfo | null;
}

interface SummaryCounts {
  total: number;
  active: number;
  inactive: number;
  drivers: number;
  helpers: number;
  operators: number;
  other_staff: number;
}

interface VehicleOptionRow {
  id: string;
  registration_no: string;
  vehicle_type: string;
  status: string;
  current_driver: { id: string; driver_code: string; full_name: string } | null;
}

const VERIFICATION_OPTIONS = [
  { value: "pending_verification", label: "Pending Verification" },
  { value: "verified", label: "Verified" },
  { value: "suspended", label: "Suspended" },
];

export function EmployeesPage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  // Directory filters
  const [search, setSearch] = useState("");
  const [filterDesignation, setFilterDesignation] = useState("");
  const [filterEmpType, setFilterEmpType] = useState("");
  const [filterSalaryType, setFilterSalaryType] = useState("");
  const [filterActive, setFilterActive] = useState("");
  const [page, setPage] = useState(1);

  // Panels / modals
  const [showForm, setShowForm] = useState(false);
  const [editingEmployee, setEditingEmployee] = useState<EmployeeRow | null>(null);
  const [viewingEmployee, setViewingEmployee] = useState<EmployeeRow | null>(null);
  const [salaryEmployee, setSalaryEmployee] = useState<EmployeeRow | null>(null);
  const [deactivatingEmployee, setDeactivatingEmployee] = useState<EmployeeRow | null>(null);
  const [deactivateReason, setDeactivateReason] = useState("");
  const [showManageDesignations, setShowManageDesignations] = useState(false);
  const [presetDriverPending, setPresetDriverPending] = useState(false);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Add/Edit Employee form state
  const [employeeCode, setEmployeeCode] = useState("");
  const [fullName, setFullName] = useState("");
  const [mobileNumber, setMobileNumber] = useState("");
  const [designationRef, setDesignationRef] = useState("");
  const [employmentType, setEmploymentType] = useState("permanent");
  const [salaryType, setSalaryType] = useState("monthly");
  const [rateAmount, setRateAmount] = useState("");
  const [salaryEffectiveFrom, setSalaryEffectiveFrom] = useState(() =>
    new Date().toISOString().slice(0, 10),
  );
  const [joiningDate, setJoiningDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [exitDate, setExitDate] = useState("");
  const [empStatus, setEmpStatus] = useState("active");
  const [address, setAddress] = useState("");
  const [notes, setNotes] = useState("");
  // Admin-reviewed legacy daily-wage -> monthly conversion modal
  const [convertingEmp, setConvertingEmp] = useState<EmployeeRow | null>(null);
  const [convertMonthlyAmt, setConvertMonthlyAmt] = useState("");
  const [convertEffectiveDate, setConvertEffectiveDate] = useState(() =>
    new Date().toISOString().slice(0, 10),
  );

  // Conditional Driver fields
  const [licenceNumber, setLicenceNumber] = useState("");
  const [licenceCategory, setLicenceCategory] = useState("");
  const [licenceExpiryDate, setLicenceExpiryDate] = useState("");
  const [drivingExperience, setDrivingExperience] = useState("");
  const [verificationStatus, setVerificationStatus] = useState("pending_verification");
  const [assignedVehicle, setAssignedVehicle] = useState("");

  // Add Designation form state
  const [newDesigName, setNewDesigName] = useState("");
  const [newDesigCategory, setNewDesigCategory] = useState("other");
  const [newDesigIsDriver, setNewDesigIsDriver] = useState(false);

  // Add Salary Rate form state
  const [newRateType, setNewRateType] = useState("daily_wage");
  const [newRateAmount, setNewRateAmount] = useState("");
  const [newRateOt, setNewRateOt] = useState("0");
  const [newRateEffective, setNewRateEffective] = useState(() =>
    new Date().toISOString().slice(0, 10),
  );
  const [newRateReason, setNewRateReason] = useState("");

  const canManage = hasPermission("employees.manage");
  const canViewSalary = hasPermission("employees.salary_view");
  const canViewFleet = hasPermission("fleet.view");

  const designationsQuery = useQuery({
    queryKey: ["designations"],
    queryFn: () => apiRequest<DesignationRow[]>("/designations/"),
    retry: false,
  });

  const designations = useMemo(() => designationsQuery.data ?? [], [designationsQuery.data]);
  const activeDesignations = useMemo(
    () => designations.filter((d) => d.is_active),
    [designations],
  );
  const selectedDesignation = useMemo(
    () => designations.find((d) => d.id === designationRef) ?? null,
    [designations, designationRef],
  );
  const isDriverSelected = Boolean(selectedDesignation?.is_driver_role);

  const designationOptions = useMemo(
    () =>
      activeDesignations.map((d) => ({
        value: d.id,
        label: d.name,
        badge: d.is_driver_role ? "Driver" : d.category,
      })),
    [activeDesignations],
  );

  const countsQuery = useQuery({
    queryKey: ["employees-counts", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<SummaryCounts>(`/employees/summary-counts/${qs}`);
    },
    retry: false,
  });

  const vehiclesQuery = useQuery({
    queryKey: ["vehicles-options", activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}&page_size=100` : "?page_size=100";
      return apiRequest<PaginatedResponse<VehicleOptionRow>>(`/vehicles/${qs}`);
    },
    enabled: canViewFleet && showForm && isDriverSelected && !editingEmployee,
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
            ? `Assigned: ${v.current_driver.full_name}`
            : "Unassigned",
          badge: v.vehicle_type,
        })),
    [vehiclesQuery.data],
  );

  const query = useQuery({
    queryKey: [
      "employees",
      activePlant?.id,
      page,
      search,
      filterDesignation,
      filterEmpType,
      filterSalaryType,
      filterActive,
    ],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: "25" });
      if (activePlant?.id) params.set("plant", activePlant.id);
      if (search.trim()) params.set("search", search.trim());
      if (filterDesignation) params.set("designation_ref", filterDesignation);
      if (filterEmpType) params.set("employment_type", filterEmpType);
      if (filterSalaryType) params.set("salary_type", filterSalaryType);
      if (filterActive) params.set("is_active", filterActive);
      return apiRequest<PaginatedResponse<EmployeeRow>>(`/employees/?${params.toString()}`);
    },
    retry: false,
  });

  const salaryHistoryQuery = useQuery({
    queryKey: ["employee-salary-rates", salaryEmployee?.id],
    queryFn: () => apiRequest<SalaryRate[]>(`/employees/${salaryEmployee!.id}/salary-rates/`),
    enabled: Boolean(salaryEmployee && canViewSalary),
    retry: false,
  });

  const resetForm = () => {
    setEditingEmployee(null);
    setEmployeeCode("");
    setFullName("");
    setMobileNumber("");
    setDesignationRef("");
    setEmploymentType("permanent");
    setSalaryType("monthly");
    setRateAmount("");
    const today = new Date().toISOString().slice(0, 10);
    setSalaryEffectiveFrom(today);
    setJoiningDate(today);
    setExitDate("");
    setEmpStatus("active");
    setAddress("");
    setNotes("");
    setLicenceNumber("");
    setLicenceCategory("");
    setLicenceExpiryDate("");
    setDrivingExperience("");
    setVerificationStatus("pending_verification");
    setAssignedVehicle("");
  };

  const openAddEmployee = async (presetDriver = false) => {
    resetForm();
    setErrorMsg(null);
    setSuccessMsg(null);
    setShowForm(true);
    if (presetDriver) {
      const driverDesig = activeDesignations.find((d) => d.is_driver_role);
      if (driverDesig) {
        setDesignationRef(driverDesig.id);
      } else {
        setPresetDriverPending(true);
      }
    }
    try {
      const next = await apiRequest<{ employee_code: string }>("/employees/next-code/");
      setEmployeeCode(next.employee_code);
    } catch {
      // Leave blank so backend auto-generates on save
    }
  };

  // Handle /employees?new=1&preset=driver from Drivers page "Add Employee as Driver"
  useEffect(() => {
    if (searchParams.get("new") === "1" && canManage) {
      const preset = searchParams.get("preset") === "driver";
      void openAddEmployee(preset);
      const nextParams = new URLSearchParams(searchParams);
      nextParams.delete("new");
      nextParams.delete("preset");
      setSearchParams(nextParams, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams, canManage]);

  // Apply deferred driver preset once designations finish loading
  useEffect(() => {
    if (presetDriverPending && activeDesignations.length > 0) {
      const driverDesig = activeDesignations.find((d) => d.is_driver_role);
      if (driverDesig) setDesignationRef(driverDesig.id);
      setPresetDriverPending(false);
    }
  }, [presetDriverPending, activeDesignations]);

  const openEditEmployee = (emp: EmployeeRow) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    setEditingEmployee(emp);
    setEmployeeCode(emp.employee_code);
    setFullName(emp.full_name);
    setMobileNumber(emp.mobile_number ?? "");
    setDesignationRef(emp.designation_ref ?? "");
    setEmploymentType(emp.employment_type);
    setSalaryType(emp.salary_type ?? "monthly");
    setRateAmount(emp.current_rate?.rate_amount ?? "");
    const today = new Date().toISOString().slice(0, 10);
    setSalaryEffectiveFrom(
      emp.current_rate ? today : (emp.joining_date ?? today),
    );
    setJoiningDate(emp.joining_date ?? today);
    setExitDate((emp as unknown as { exit_date?: string | null }).exit_date ?? "");
    setEmpStatus(emp.status);
    setAddress(emp.address ?? "");
    setNotes(emp.notes ?? "");
    const dp = emp.driver_profile_info;
    setLicenceNumber(dp?.licence_number ?? "");
    setLicenceCategory(dp?.licence_category ?? "");
    setLicenceExpiryDate(dp?.licence_expiry_date ?? "");
    setDrivingExperience(dp?.driving_experience ?? "");
    setVerificationStatus(dp?.verification_status ?? "pending_verification");
    setAssignedVehicle("");
    setShowForm(true);
  };

  const invalidateEmployeeModules = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["employees"] }),
      qc.invalidateQueries({ queryKey: ["employees-counts"] }),
      qc.invalidateQueries({ queryKey: ["employee-salary-rates"] }),
      qc.invalidateQueries({ queryKey: ["salary-slips"] }),
      qc.invalidateQueries({ queryKey: ["payroll-payable-summary"] }),
      qc.invalidateQueries({ queryKey: ["drivers"] }),
      qc.invalidateQueries({ queryKey: ["vehicles"] }),
      qc.invalidateQueries({ queryKey: ["vehicles-options"] }),
    ]);
  };

  const saveMutation = useMutation({
    mutationFn: () => {
      const driverPayload = isDriverSelected
        ? {
            licence_number: licenceNumber.trim(),
            licence_category: licenceCategory.trim(),
            licence_expiry_date: licenceExpiryDate || null,
            driving_experience: drivingExperience.trim() ? drivingExperience.trim() : null,
            verification_status: verificationStatus,
          }
        : undefined;

      if (editingEmployee) {
        return (async () => {
          const updated = await apiRequest<EmployeeRow>(`/employees/${editingEmployee.id}/`, {
            method: "PATCH",
            body: {
              full_name: fullName.trim(),
              mobile_number: mobileNumber.trim(),
              address: address.trim(),
              designation_ref: designationRef,
              employment_type: employmentType,
              salary_type: salaryType,
              joining_date: joiningDate,
              exit_date: exitDate || null,
              status: empStatus,
              notes: notes.trim(),
              ...(driverPayload ? { driver_profile: driverPayload } : {}),
            },
          });

          const trimmedRate = rateAmount.trim();
          const prevRate = editingEmployee.current_rate?.rate_amount;
          const prevNum = prevRate ? Number(prevRate) : null;
          const nextNum = trimmedRate ? Number(trimmedRate) : null;
          const rateChanged =
            canViewSalary &&
            nextNum !== null &&
            Number.isFinite(nextNum) &&
            nextNum > 0 &&
            (prevNum === null || Math.abs(nextNum - prevNum) > 0.001);

          if (rateChanged) {
            await apiRequest<SalaryRate>(`/employees/${editingEmployee.id}/salary-rates/`, {
              method: "POST",
              body: {
                rate_type: "monthly",
                rate_amount: trimmedRate,
                overtime_hourly_rate: "0",
                effective_from: salaryEffectiveFrom || joiningDate,
                reason:
                  prevNum === null
                    ? "Initial monthly salary set via Edit Employee"
                    : "Monthly salary updated via Edit Employee",
              },
            });
          }
          return updated;
        })();
      }

      return apiRequest<EmployeeRow>("/employees/", {
        method: "POST",
        body: {
          employee_code: employeeCode.trim().toUpperCase(),
          full_name: fullName.trim(),
          mobile_number: mobileNumber.trim(),
          address: address.trim(),
          designation_ref: designationRef || null,
          employment_type: employmentType,
          salary_type: "monthly",
          joining_date: joiningDate,
          plant: activePlant?.id,
          status: empStatus,
          notes: notes.trim(),
          initial_rate_amount: rateAmount.trim() ? rateAmount.trim() : null,
          salary_effective_from: salaryEffectiveFrom || joiningDate,
          ...(driverPayload ? { driver_profile: driverPayload } : {}),
          ...(isDriverSelected && assignedVehicle ? { assigned_vehicle: assignedVehicle } : {}),
        },
      });
    },
    onSuccess: async (saved) => {
      setShowForm(false);
      const wasEdit = Boolean(editingEmployee);
      resetForm();
      setErrorMsg(null);
      setSuccessMsg(
        wasEdit
          ? `Updated ${saved.employee_code} (${saved.full_name}).`
          : saved.is_driver
            ? `Created Driver ${saved.employee_code} (${saved.full_name}) and synced to Drivers module.`
            : `Created employee ${saved.employee_code} (${saved.full_name}).`,
      );
      await invalidateEmployeeModules();
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to save employee.");
    },
  });

  const deactivateMutation = useMutation({
    mutationFn: () =>
      apiRequest<EmployeeRow>(`/employees/${deactivatingEmployee!.id}/deactivate/`, {
        method: "POST",
        body: { reason: deactivateReason.trim() || "Deactivated via Employees module" },
      }),
    onSuccess: async (res) => {
      setDeactivatingEmployee(null);
      setDeactivateReason("");
      setSuccessMsg(`Deactivated ${res.employee_code}. Historical records preserved.`);
      setErrorMsg(null);
      await invalidateEmployeeModules();
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to deactivate employee.");
    },
  });

  const addDesignationMutation = useMutation({
    mutationFn: () => {
      const code = newDesigName
        .trim()
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "");
      return apiRequest<DesignationRow>("/designations/", {
        method: "POST",
        body: {
          code: code || "custom_role",
          name: newDesigName.trim(),
          category: newDesigCategory,
          is_driver_role: newDesigIsDriver,
          is_active: true,
        },
      });
    },
    onSuccess: async () => {
      setNewDesigName("");
      setNewDesigCategory("other");
      setNewDesigIsDriver(false);
      setSuccessMsg("Custom designation added.");
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["designations"] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to add designation.");
    },
  });

  const addRateMutation = useMutation({
    mutationFn: () =>
      apiRequest<SalaryRate>(`/employees/${salaryEmployee!.id}/salary-rates/`, {
        method: "POST",
        body: {
          rate_type: newRateType,
          rate_amount: newRateAmount,
          overtime_hourly_rate: newRateOt || "0",
          effective_from: newRateEffective,
          reason: newRateReason.trim(),
        },
      }),
    onSuccess: async () => {
      setNewRateAmount("");
      setNewRateReason("");
      setSuccessMsg("Effective-dated salary rate added.");
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["employee-salary-rates", salaryEmployee?.id] });
      await qc.invalidateQueries({ queryKey: ["employees"] });
      await qc.invalidateQueries({ queryKey: ["drivers"] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to add salary rate.");
    },
  });

  const convertMonthlyMutation = useMutation({
    mutationFn: () =>
      apiRequest<EmployeeRow>(`/employees/${convertingEmp!.id}/convert-to-monthly/`, {
        method: "POST",
        body: {
          monthly_salary: convertMonthlyAmt,
          effective_from: convertEffectiveDate,
        },
      }),
    onSuccess: async (res) => {
      setConvertingEmp(null);
      setConvertMonthlyAmt("");
      setSuccessMsg(`Converted ${res.employee_code} to Monthly Salary (₹${convertMonthlyAmt}).`);
      setErrorMsg(null);
      await invalidateEmployeeModules();
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Conversion failed.");
    },
  });

  const counts = countsQuery.data;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <Users className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Employees
          </h1>
          <p className="text-sm text-slate-600">
            Centralized employee master with structured designations and automatic Driver sync.
          </p>
        </div>
        {canManage && (
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              onClick={() => setShowManageDesignations((v) => !v)}
            >
              <Settings2 className="h-4 w-4" aria-hidden="true" />
              Designations
            </Button>
            <Button
              onClick={() => void openAddEmployee(false)}
              disabled={!activePlant}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add employee
            </Button>
          </div>
        )}
      </div>

      {/* Summary Counts */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Total</p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-slate-900">
              {counts ? counts.total : "—"}
            </p>
            <p className="text-xs text-slate-500">
              {counts ? `${counts.active} active · ${counts.inactive} inactive` : ""}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Drivers</p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-amber-700">
              {counts ? counts.drivers : "—"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Helpers</p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-slate-900">
              {counts ? counts.helpers : "—"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Operators</p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-slate-900">
              {counts ? counts.operators : "—"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Other Staff</p>
            <p className="mt-1 tabular-nums text-2xl font-semibold text-slate-900">
              {counts ? counts.other_staff : "—"}
            </p>
          </CardContent>
        </Card>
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

      {/* Manage Custom Designations Panel */}
      {showManageDesignations && canManage && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="text-base">Manage Designations</CardTitle>
            <Button variant="ghost" size="sm" onClick={() => setShowManageDesignations(false)}>
              <X className="h-4 w-4" />
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label htmlFor="desig-name" className="block text-xs font-medium text-slate-700">
                  New designation name
                </label>
                <input
                  id="desig-name"
                  value={newDesigName}
                  onChange={(e) => setNewDesigName(e.target.value)}
                  placeholder="e.g. Weighbridge Operator"
                  className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="desig-cat" className="block text-xs font-medium text-slate-700">
                  Category
                </label>
                <select
                  id="desig-cat"
                  value={newDesigCategory}
                  onChange={(e) => setNewDesigCategory(e.target.value)}
                  className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="driver">Driver</option>
                  <option value="helper">Helper</option>
                  <option value="operator">Operator</option>
                  <option value="staff">Staff</option>
                  <option value="other">Other</option>
                </select>
              </div>
              <label className="flex items-center gap-2 pb-2 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={newDesigIsDriver}
                  onChange={(e) => {
                    setNewDesigIsDriver(e.target.checked);
                    if (e.target.checked) setNewDesigCategory("driver");
                  }}
                />
                Integrates with Drivers module
              </label>
              <Button
                disabled={!newDesigName.trim() || addDesignationMutation.isPending}
                onClick={() => addDesignationMutation.mutate()}
              >
                Add designation
              </Button>
            </div>
            <div className="flex flex-wrap gap-2">
              {designations.map((d) => (
                <Badge key={d.id} variant={d.is_driver_role ? "warning" : "neutral"}>
                  {d.name}
                  {d.is_driver_role ? " (Driver Role)" : ""}
                </Badge>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Add / Edit Employee Form */}
      {showForm && canManage && (
        <Card className="border-amber-200">
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="text-base">
              {editingEmployee
                ? `Edit Employee: ${editingEmployee.employee_code}`
                : `New Employee (${activePlant?.code})`}
            </CardTitle>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setShowForm(false);
                resetForm();
              }}
            >
              <X className="h-4 w-4" />
            </Button>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="emp-code" className="block text-xs font-medium text-slate-700">
                  Employee ID
                </label>
                <input
                  id="emp-code"
                  value={employeeCode}
                  disabled={Boolean(editingEmployee)}
                  onChange={(e) => setEmployeeCode(e.target.value)}
                  placeholder="Auto (e.g. EMP-0001)"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm disabled:bg-slate-100"
                />
              </div>
              <div>
                <label htmlFor="emp-name" className="block text-xs font-medium text-slate-700">
                  Full name *
                </label>
                <input
                  id="emp-name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="emp-mobile" className="block text-xs font-medium text-slate-700">
                  Mobile number
                </label>
                <input
                  id="emp-mobile"
                  value={mobileNumber}
                  onChange={(e) => setMobileNumber(e.target.value)}
                  placeholder="10-digit mobile"
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <SearchableSelect
                id="emp-desig"
                label="Designation *"
                placeholder="Select designation…"
                searchPlaceholder="Search designation…"
                options={designationOptions}
                value={designationRef}
                onChange={setDesignationRef}
              />

              <div>
                <label htmlFor="emp-type" className="block text-xs font-medium text-slate-700">
                  Employment type (optional)
                </label>
                <select
                  id="emp-type"
                  value={employmentType}
                  onChange={(e) => setEmploymentType(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="permanent">Permanent</option>
                  <option value="contract">Contract</option>
                  <option value="temporary">Temporary</option>
                </select>
              </div>
              {canViewSalary && (
                <>
                  <div>
                    <label htmlFor="emp-rate" className="block text-xs font-medium text-slate-700">
                      Monthly salary amount (₹/month){editingEmployee ? "" : " *"}
                    </label>
                    <input
                      id="emp-rate"
                      type="number"
                      min="1"
                      step="0.01"
                      value={rateAmount}
                      onChange={(e) => setRateAmount(e.target.value)}
                      placeholder="18000.00"
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                    {editingEmployee && !editingEmployee.current_rate && (
                      <p className="mt-0.5 text-[11px] text-amber-700">
                        Not set yet — enter monthly salary to include in payroll.
                      </p>
                    )}
                  </div>
                  <div>
                    <label
                      htmlFor="emp-rate-eff"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Salary effective date
                    </label>
                    <input
                      id="emp-rate-eff"
                      type="date"
                      value={salaryEffectiveFrom}
                      onChange={(e) => setSalaryEffectiveFrom(e.target.value)}
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>
                </>
              )}
              {editingEmployee && (
                <div>
                  <label htmlFor="emp-exit" className="block text-xs font-medium text-slate-700">
                    Exit date (if left mid-month)
                  </label>
                  <input
                    id="emp-exit"
                    type="date"
                    value={exitDate}
                    onChange={(e) => setExitDate(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              )}

              <div>
                <label htmlFor="emp-join" className="block text-xs font-medium text-slate-700">
                  Joining date
                </label>
                <input
                  id="emp-join"
                  type="date"
                  value={joiningDate}
                  onChange={(e) => setJoiningDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="emp-status" className="block text-xs font-medium text-slate-700">
                  Employment status
                </label>
                <select
                  id="emp-status"
                  value={empStatus}
                  onChange={(e) => setEmpStatus(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="active">Active</option>
                  <option value="on_leave">On Leave</option>
                  <option value="inactive">Inactive</option>
                </select>
              </div>
              <div>
                <label htmlFor="emp-address" className="block text-xs font-medium text-slate-700">
                  Address (optional)
                </label>
                <input
                  id="emp-address"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className={editingEmployee ? "sm:col-span-2" : "sm:col-span-3"}>
                <label htmlFor="emp-notes" className="block text-xs font-medium text-slate-700">
                  Notes (optional)
                </label>
                <input
                  id="emp-notes"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            {/* Conditional Driver Information Section */}
            {isDriverSelected && (
              <div
                data-testid="driver-fields-section"
                className="rounded-lg border border-amber-200 bg-amber-50/50 p-4"
              >
                <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-amber-900">
                  <Truck className="h-4 w-4 text-amber-600" aria-hidden="true" />
                  Driver Information (auto-synced to Drivers module)
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <label htmlFor="drv-lic" className="block text-xs font-medium text-slate-700">
                      Driving licence number
                    </label>
                    <input
                      id="drv-lic"
                      value={licenceNumber}
                      onChange={(e) => setLicenceNumber(e.target.value)}
                      placeholder="MH12-2026-0001234"
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 font-mono text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="drv-cat" className="block text-xs font-medium text-slate-700">
                      Licence category
                    </label>
                    <input
                      id="drv-cat"
                      value={licenceCategory}
                      onChange={(e) => setLicenceCategory(e.target.value)}
                      placeholder="HMV / LMV-TR"
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="drv-exp-dt" className="block text-xs font-medium text-slate-700">
                      Licence expiry date
                    </label>
                    <input
                      id="drv-exp-dt"
                      type="date"
                      value={licenceExpiryDate}
                      onChange={(e) => setLicenceExpiryDate(e.target.value)}
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="drv-exp-yr" className="block text-xs font-medium text-slate-700">
                      Driving experience (years, optional)
                    </label>
                    <input
                      id="drv-exp-yr"
                      type="number"
                      min="0"
                      step="0.5"
                      value={drivingExperience}
                      onChange={(e) => setDrivingExperience(e.target.value)}
                      placeholder="5"
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="drv-ver" className="block text-xs font-medium text-slate-700">
                      Driver status
                    </label>
                    <select
                      id="drv-ver"
                      value={verificationStatus}
                      onChange={(e) => setVerificationStatus(e.target.value)}
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                    >
                      {VERIFICATION_OPTIONS.map((o) => (
                        <option key={o.value} value={o.value}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  {!editingEmployee && (
                    <SearchableSelect
                      id="drv-veh"
                      label="Assigned vehicle (optional)"
                      placeholder="Unassigned"
                      searchPlaceholder="Search vehicle reg…"
                      options={vehicleOptions}
                      value={assignedVehicle}
                      onChange={setAssignedVehicle}
                      allowClear
                    />
                  )}
                </div>
                <p className="mt-2 text-xs text-amber-800">
                  Incomplete driver profiles can be saved as Pending Verification; vehicle
                  assignment requires Verified status unless organization policy permits otherwise.
                </p>
              </div>
            )}

            {editingEmployee && editingEmployee.is_driver && !isDriverSelected && (
              <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                Changing designation from Driver to{" "}
                <strong>{selectedDesignation?.name ?? "non-driver"}</strong> will remove this
                employee from active driver dropdowns and close active vehicle assignments while
                preserving all historical driving, fuel, trip, attendance, and payroll records.
              </div>
            )}

            <div className="flex gap-2">
              <Button
                disabled={!fullName.trim() || !designationRef || saveMutation.isPending}
                onClick={() => saveMutation.mutate()}
              >
                {saveMutation.isPending
                  ? "Saving…"
                  : editingEmployee
                    ? "Save changes"
                    : "Save employee"}
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  setShowForm(false);
                  resetForm();
                }}
              >
                Cancel
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Employee Directory Table & Filters */}
      <Card>
        <CardHeader className="space-y-3 pb-3">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <CardTitle className="text-sm text-slate-600">
              {query.data ? `${query.data.count} employee(s)` : "Directory"}
            </CardTitle>
            <div className="relative w-full sm:w-72">
              <Search
                className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400"
                aria-hidden="true"
              />
              <input
                type="search"
                aria-label="Search employees"
                placeholder="Search code, name, mobile…"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full rounded-md border border-slate-300 py-2 pl-9 pr-3 text-sm"
              />
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-4">
            <SearchableSelect
              placeholder="All designations"
              searchPlaceholder="Filter designation…"
              options={designationOptions}
              value={filterDesignation}
              onChange={(v) => {
                setFilterDesignation(v);
                setPage(1);
              }}
              allowClear
            />
            <select
              aria-label="Filter employment type"
              value={filterEmpType}
              onChange={(e) => {
                setFilterEmpType(e.target.value);
                setPage(1);
              }}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">All employment types</option>
              <option value="daily_wage">Daily Wage</option>
              <option value="permanent">Permanent</option>
              <option value="contract">Contract</option>
              <option value="temporary">Temporary</option>
            </select>
            <select
              aria-label="Filter salary type"
              value={filterSalaryType}
              onChange={(e) => {
                setFilterSalaryType(e.target.value);
                setPage(1);
              }}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">All salary types</option>
              <option value="daily_wage">Daily Wage</option>
              <option value="monthly">Monthly</option>
            </select>
            <select
              aria-label="Filter active status"
              value={filterActive}
              onChange={(e) => {
                setFilterActive(e.target.value);
                setPage(1);
              }}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Active &amp; Inactive</option>
              <option value="true">Active only</option>
              <option value="false">Inactive only</option>
            </select>
          </div>
        </CardHeader>
        <CardContent>
          {query.isPending ? (
            <p className="py-8 text-center text-sm text-slate-500">Loading employees…</p>
          ) : query.isError ? (
            <p role="alert" className="py-8 text-center text-sm text-red-700">
              {query.error instanceof ApiError ? query.error.message : "Unable to load employees."}
            </p>
          ) : query.data.results.length === 0 ? (
            <p className="py-8 text-center text-sm text-slate-500">
              No employees found for this filter.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Code</th>
                    <th className="py-2 pr-4">Name</th>
                    <th className="py-2 pr-4">Designation</th>
                    <th className="py-2 pr-4">Type</th>
                    {canViewSalary && <th className="py-2 pr-4">Current Rate</th>}
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((emp) => (
                    <tr key={emp.id} className="hover:bg-slate-50">
                      <td className="py-2.5 pr-4 font-mono text-xs font-medium text-slate-700">
                        {emp.employee_code}
                      </td>
                      <td className="py-2.5 pr-4 font-medium text-slate-900">
                        {emp.full_name}
                        {emp.mobile_number ? (
                          <div className="text-xs font-normal text-slate-500">
                            {emp.mobile_number}
                          </div>
                        ) : null}
                      </td>
                      <td className="py-2.5 pr-4 text-slate-700">
                        <span>{emp.designation_name || emp.designation || "—"}</span>
                        {emp.is_driver && (
                          <Badge variant="warning" className="ml-2">
                            Driver
                          </Badge>
                        )}
                      </td>
                      <td className="py-2.5 pr-4 capitalize text-slate-600">
                        {emp.employment_type.replace("_", " ")}
                      </td>
                      {canViewSalary && (
                        <td className="tabular-nums py-2.5 pr-4 text-slate-800">
                          {emp.current_rate
                            ? `${formatINR(emp.current_rate.rate_amount)} / ${
                                emp.current_rate.rate_type === "daily_wage" ? "day" : "mo"
                              }`
                            : "Not set"}
                        </td>
                      )}
                      <td className="py-2.5 pr-4">
                        <Badge variant={emp.status === "active" && emp.is_active ? "success" : "neutral"}>
                          {emp.is_active ? emp.status : "inactive"}
                        </Badge>
                      </td>
                      <td className="py-2.5 text-right">
                        <div className="inline-flex items-center gap-1">
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={`View ${emp.full_name}`}
                            title="View profile"
                            onClick={() => setViewingEmployee(emp)}
                          >
                            <Eye className="h-4 w-4" />
                          </Button>
                          {canManage && (
                            <Button
                              variant="ghost"
                              size="sm"
                              aria-label={`Edit ${emp.full_name}`}
                              title="Edit employee"
                              onClick={() => openEditEmployee(emp)}
                            >
                              <Edit2 className="h-4 w-4" />
                            </Button>
                          )}
                          {canViewSalary && emp.salary_type === "daily_wage" && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => setConvertingEmp(emp)}
                            >
                              Convert to Monthly
                            </Button>
                          )}
                          {canViewSalary && (
                            <Button
                              variant="ghost"
                              size="sm"
                              aria-label={`Salary history for ${emp.full_name}`}
                              title="Salary history"
                              onClick={() => {
                                setSalaryEmployee(emp);
                                setNewRateType("monthly");
                              }}
                            >
                              <History className="h-4 w-4" />
                            </Button>
                          )}
                          {canManage && emp.is_active && (
                            <Button
                              variant="ghost"
                              size="sm"
                              aria-label={`Deactivate ${emp.full_name}`}
                              title="Deactivate"
                              onClick={() => setDeactivatingEmployee(emp)}
                            >
                              <UserMinus className="h-4 w-4 text-red-600" />
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {query.data && query.data.count > 25 && (
            <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3">
              <Button
                variant="outline"
                size="sm"
                disabled={!query.data.previous}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </Button>
              <span className="text-xs text-slate-500">Page {page}</span>
              <Button
                variant="outline"
                size="sm"
                disabled={!query.data.next}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* View Profile Modal */}
      {viewingEmployee && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-lg">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">
                {viewingEmployee.employee_code} — {viewingEmployee.full_name}
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setViewingEmployee(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <span className="text-xs text-slate-500">Designation</span>
                  <p className="font-medium">
                    {viewingEmployee.designation_name || viewingEmployee.designation}
                  </p>
                </div>
                <div>
                  <span className="text-xs text-slate-500">Plant</span>
                  <p className="font-medium">{viewingEmployee.plant_code}</p>
                </div>
                <div>
                  <span className="text-xs text-slate-500">Mobile</span>
                  <p>{viewingEmployee.mobile_number || "—"}</p>
                </div>
                <div>
                  <span className="text-xs text-slate-500">Employment</span>
                  <p className="capitalize">
                    {viewingEmployee.employment_type.replace("_", " ")}
                  </p>
                </div>
                <div>
                  <span className="text-xs text-slate-500">Joining Date</span>
                  <p>{viewingEmployee.joining_date ?? "—"}</p>
                </div>
                <div>
                  <span className="text-xs text-slate-500">Status</span>
                  <p className="capitalize">{viewingEmployee.status}</p>
                </div>
              </div>
              {viewingEmployee.driver_profile_info && (
                <div className="rounded-md border border-amber-200 bg-amber-50 p-3">
                  <p className="text-xs font-semibold uppercase text-amber-800">Driver Profile</p>
                  <div className="mt-1 grid grid-cols-2 gap-2 text-xs">
                    <div>Licence: {viewingEmployee.driver_profile_info.licence_number || "—"}</div>
                    <div>
                      Category: {viewingEmployee.driver_profile_info.licence_category || "—"}
                    </div>
                    <div>
                      Expiry: {viewingEmployee.driver_profile_info.licence_expiry_date ?? "—"}
                    </div>
                    <div>
                      Status: {viewingEmployee.driver_profile_info.verification_status.replace("_", " ")}
                    </div>
                  </div>
                </div>
              )}
              {viewingEmployee.address && (
                <div>
                  <span className="text-xs text-slate-500">Address</span>
                  <p>{viewingEmployee.address}</p>
                </div>
              )}
              {viewingEmployee.notes && (
                <div>
                  <span className="text-xs text-slate-500">Notes</span>
                  <p>{viewingEmployee.notes}</p>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Salary History Modal */}
      {salaryEmployee && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-xl">
            <CardHeader className="flex flex-row items-center justify-between pb-3">
              <CardTitle className="text-base">
                Salary History: {salaryEmployee.employee_code} ({salaryEmployee.full_name})
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setSalaryEmployee(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-4">
              {canManage && (
                <div className="grid gap-2 rounded-md border border-slate-200 bg-slate-50 p-3 sm:grid-cols-2">
                  <div>
                    <label className="block text-xs font-medium text-slate-700">Salary type</label>
                    <select
                      value={newRateType}
                      onChange={(e) => setNewRateType(e.target.value)}
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
                    >
                      <option value="monthly">Monthly Salary</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700">Amount (₹)</label>
                    <input
                      type="number"
                      step="0.01"
                      value={newRateAmount}
                      onChange={(e) => setNewRateAmount(e.target.value)}
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700">
                      Effective from
                    </label>
                    <input
                      type="date"
                      value={newRateEffective}
                      onChange={(e) => setNewRateEffective(e.target.value)}
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700">OT rate (₹/hr)</label>
                    <input
                      type="number"
                      step="0.01"
                      value={newRateOt}
                      onChange={(e) => setNewRateOt(e.target.value)}
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
                    />
                  </div>
                  <div className="sm:col-span-2 flex gap-2">
                    <input
                      placeholder="Reason for revision"
                      value={newRateReason}
                      onChange={(e) => setNewRateReason(e.target.value)}
                      className="flex-1 rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
                    />
                    <Button
                      size="sm"
                      disabled={!newRateAmount || Number(newRateAmount) <= 0 || addRateMutation.isPending}
                      onClick={() => addRateMutation.mutate()}
                    >
                      Add rate
                    </Button>
                  </div>
                </div>
              )}

              <div className="max-h-60 overflow-y-auto">
                {salaryHistoryQuery.isPending ? (
                  <p className="py-4 text-center text-sm text-slate-500">Loading history…</p>
                ) : salaryHistoryQuery.data && salaryHistoryQuery.data.length > 0 ? (
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 uppercase text-slate-500">
                      <tr>
                        <th className="py-1.5 pr-3">Effective From</th>
                        <th className="py-1.5 pr-3">Type</th>
                        <th className="py-1.5 pr-3">Amount</th>
                        <th className="py-1.5">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {salaryHistoryQuery.data.map((r) => (
                        <tr key={r.id}>
                          <td className="py-2 pr-3">{r.effective_from}</td>
                          <td className="py-2 pr-3 capitalize">{r.rate_type.replace("_", " ")}</td>
                          <td className="tabular-nums py-2 pr-3 font-medium">
                            {formatINR(r.rate_amount)}
                          </td>
                          <td className="py-2 text-slate-600">{r.reason || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <p className="py-4 text-center text-sm text-slate-500">No salary rates yet.</p>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Admin-reviewed Convert Legacy Daily-Wage to Monthly Modal */}
      {convertingEmp && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader>
              <CardTitle className="text-base">
                Convert {convertingEmp.employee_code} to Monthly Salary
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <p className="text-slate-600">
                Historical daily-wage records are preserved untouched. Enter the explicit fixed
                monthly salary for <strong>{convertingEmp.full_name}</strong>:
              </p>
              <input
                type="number"
                step="0.01"
                min="1"
                placeholder="Monthly salary (₹)"
                value={convertMonthlyAmt}
                onChange={(e) => setConvertMonthlyAmt(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
              <input
                type="date"
                value={convertEffectiveDate}
                onChange={(e) => setConvertEffectiveDate(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setConvertingEmp(null)}>
                  Cancel
                </Button>
                <Button
                  disabled={!convertMonthlyAmt || Number(convertMonthlyAmt) <= 0 || convertMonthlyMutation.isPending}
                  onClick={() => convertMonthlyMutation.mutate()}
                >
                  Confirm Conversion
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Deactivate Confirmation Modal */}
      {deactivatingEmployee && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md">
            <CardHeader>
              <CardTitle className="text-base">
                Deactivate {deactivatingEmployee.employee_code}?
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-slate-600">
                <strong>{deactivatingEmployee.full_name}</strong> will be marked inactive and
                removed from active dropdowns and vehicle assignments. All historical attendance,
                salary, trip, and fuel records will be preserved.
              </p>
              <input
                value={deactivateReason}
                onChange={(e) => setDeactivateReason(e.target.value)}
                placeholder="Reason (optional)"
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setDeactivatingEmployee(null)}>
                  Cancel
                </Button>
                <Button
                  className="bg-red-600 hover:bg-red-700"
                  disabled={deactivateMutation.isPending}
                  onClick={() => deactivateMutation.mutate()}
                >
                  Confirm deactivate
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
