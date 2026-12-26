import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarCheck, CheckCircle2, FileDown, Search, Users } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { cn } from "@/utils/cn";

interface EmployeeLite {
  id: string;
  employee_code: string;
  full_name: string;
  designation: string;
  designation_name?: string;
}

interface CalendarRow {
  employee_id: string;
  employee_code: string;
  full_name: string;
  days: Record<string, string>;
}

interface CalendarResponse {
  year: number;
  month: number;
  days_in_month: number;
  rows: CalendarRow[];
}

const STATUS_BUTTONS = [
  { code: "present", short: "P", label: "Present", activeCls: "border-emerald-600 bg-emerald-600 text-white" },
  { code: "absent", short: "A", label: "Absent", activeCls: "border-red-600 bg-red-600 text-white" },
  { code: "half_day", short: "HD", label: "Half-day", activeCls: "border-amber-600 bg-amber-600 text-white" },
  { code: "paid_leave", short: "PL", label: "Paid leave", activeCls: "border-sky-600 bg-sky-600 text-white" },
  { code: "unpaid_leave", short: "UL", label: "Unpaid leave", activeCls: "border-orange-600 bg-orange-600 text-white" },
  { code: "weekly_off", short: "WO", label: "Weekly off", activeCls: "border-slate-600 bg-slate-600 text-white" },
  { code: "holiday", short: "H", label: "Holiday", activeCls: "border-purple-600 bg-purple-600 text-white" },
];

const SHORT_BY_STATUS: Record<string, string> = Object.fromEntries(
  STATUS_BUTTONS.map((b) => [b.code, b.short]),
);

const COLOR_BY_STATUS: Record<string, string> = {
  present: "bg-emerald-100 text-emerald-800",
  absent: "bg-red-100 text-red-800",
  half_day: "bg-amber-100 text-amber-800",
  paid_leave: "bg-sky-100 text-sky-800",
  unpaid_leave: "bg-orange-100 text-orange-800",
  weekly_off: "bg-slate-200 text-slate-700",
  holiday: "bg-purple-100 text-purple-800",
};

export function AttendancePage() {
  const { activePlant, hasPermission } = useAuth();
  const qc = useQueryClient();
  const now = new Date();

  const [tab, setTab] = useState<"daily" | "calendar">("daily");
  const [attendanceDate, setAttendanceDate] = useState(() => now.toISOString().slice(0, 10));
  const [calYear, setCalYear] = useState(now.getFullYear());
  const [calMonth, setCalMonth] = useState(now.getMonth() + 1);
  const [search, setSearch] = useState("");
  const [designationFilter, setDesignationFilter] = useState("");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canRecord = hasPermission("attendance.record");

  const employeesQuery = useQuery({
    queryKey: ["employees", "attendance-list", activePlant?.id],
    queryFn: () => {
      const params = new URLSearchParams({ page_size: "200", status: "active" });
      if (activePlant?.id) params.set("plant", activePlant.id);
      return apiRequest<PaginatedResponse<EmployeeLite>>(`/employees/?${params.toString()}`);
    },
    enabled: Boolean(activePlant?.id),
    retry: false,
  });

  const calendarQuery = useQuery({
    queryKey: ["attendance-calendar", activePlant?.id, calYear, calMonth],
    queryFn: () => {
      const params = new URLSearchParams({ year: String(calYear), month: String(calMonth) });
      if (activePlant?.id) params.set("plant", activePlant.id);
      return apiRequest<CalendarResponse>(`/attendance/calendar/?${params.toString()}`);
    },
    enabled: tab === "calendar" && Boolean(activePlant?.id),
    retry: false,
  });

  const designations = useMemo(() => {
    const set = new Set<string>();
    for (const e of employeesQuery.data?.results ?? []) {
      const d = e.designation_name || e.designation;
      if (d) set.add(d);
    }
    return Array.from(set).sort();
  }, [employeesQuery.data]);

  const filteredEmployees = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (employeesQuery.data?.results ?? []).filter((e) => {
      const d = e.designation_name || e.designation || "";
      if (designationFilter && d !== designationFilter) return false;
      if (!q) return true;
      return (
        e.full_name.toLowerCase().includes(q) ||
        e.employee_code.toLowerCase().includes(q) ||
        d.toLowerCase().includes(q)
      );
    });
  }, [employeesQuery.data, search, designationFilter]);

  const saveBulkMutation = useMutation({
    mutationFn: () => {
      const entries = Object.entries(draft).map(([employee_id, status]) => ({
        employee_id,
        status,
        overtime_hours: "0.00",
      }));
      return apiRequest<{ count: number }>("/attendance/bulk/", {
        method: "POST",
        body: {
          plant: activePlant?.id,
          attendance_date: attendanceDate,
          entries,
        },
      });
    },
    onSuccess: async (res) => {
      setFeedback(`Saved ${res.count} attendance record(s) for ${attendanceDate}.`);
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["attendance"] });
      await qc.invalidateQueries({ queryKey: ["attendance-calendar"] });
    },
    onError: (err) => {
      setFeedback(null);
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to save attendance.");
    },
  });

  const markAllPresent = () => {
    const next: Record<string, string> = { ...draft };
    for (const emp of filteredEmployees) {
      next[emp.id] = "present";
    }
    setDraft(next);
  };

  const dailyCounts = useMemo(() => {
    const counts: Record<string, number> = {
      present: 0,
      absent: 0,
      half_day: 0,
      paid_leave: 0,
      unpaid_leave: 0,
      weekly_off: 0,
      holiday: 0,
    };
    for (const status of Object.values(draft)) {
      if (status in counts) counts[status] = (counts[status] ?? 0) + 1;
    }
    return counts;
  }, [draft]);

  const markedCount = Object.keys(draft).length;

  const buildExportUrl = (fmt: "xlsx" | "pdf", monthOnly = false) => {
    const params = new URLSearchParams({ export_format: fmt });
    if (activePlant?.id) params.set("plant", activePlant.id);
    if (monthOnly) {
      const lastDay = new Date(calYear, calMonth, 0).getDate();
      const mm = String(calMonth).padStart(2, "0");
      params.set("date_from", `${calYear}-${mm}-01`);
      params.set("date_to", `${calYear}-${mm}-${String(lastDay).padStart(2, "0")}`);
    }
    return `/api/v1/attendance/export/?${params.toString()}`;
  };

  return (
    <div className="space-y-5 pb-20">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <CalendarCheck className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Attendance
          </h1>
          <p className="text-sm text-slate-600">
            Simple daily status tracking — no salary or wage inputs required. Missing dates are
            flagged for review before payroll finalization.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            href={buildExportUrl("xlsx", tab === "calendar")}
            className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <FileDown className="h-3.5 w-3.5" aria-hidden="true" />
            {tab === "calendar" ? "Month Excel" : "All Excel"}
          </a>
          <a
            href={buildExportUrl("pdf", tab === "calendar")}
            className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <FileDown className="h-3.5 w-3.5" aria-hidden="true" />
            {tab === "calendar" ? "Month PDF" : "All PDF"}
          </a>
          <Button
            variant={tab === "daily" ? "default" : "outline"}
            size="sm"
            onClick={() => setTab("daily")}
          >
            Daily Entry
          </Button>
          <Button
            variant={tab === "calendar" ? "default" : "outline"}
            size="sm"
            onClick={() => setTab("calendar")}
          >
            Monthly Calendar
          </Button>
        </div>
      </div>

      {feedback && (
        <div className="flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{feedback}</span>
        </div>
      )}
      {errorMsg && (
        <div
          role="alert"
          className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700"
        >
          {errorMsg}
        </div>
      )}

      {tab === "daily" ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-3">
            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor="att-date" className="text-xs font-medium text-slate-600">
                Date
              </label>
              <input
                id="att-date"
                type="date"
                value={attendanceDate}
                onChange={(e) => setAttendanceDate(e.target.value)}
                className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
              />
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-slate-400" />
                <input
                  type="search"
                  aria-label="Search employees"
                  placeholder="Search name or code…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className="rounded-md border border-slate-300 py-1.5 pl-8 pr-3 text-sm"
                />
              </div>
              <select
                aria-label="Filter designation"
                value={designationFilter}
                onChange={(e) => setDesignationFilter(e.target.value)}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="">All designations</option>
                {designations.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
            {canRecord && filteredEmployees.length > 0 && (
              <Button variant="outline" size="sm" onClick={markAllPresent}>
                <Users className="h-4 w-4" aria-hidden="true" />
                Mark All Present
              </Button>
            )}
          </div>

          <div className="flex flex-wrap gap-2 text-xs">
            <Badge variant="success">Present: {dailyCounts.present}</Badge>
            <Badge variant="danger">Absent: {dailyCounts.absent}</Badge>
            <Badge variant="warning">Half-day: {dailyCounts.half_day}</Badge>
            <Badge variant="info">Paid Leave: {dailyCounts.paid_leave}</Badge>
            <Badge variant="neutral">Unpaid Leave: {dailyCounts.unpaid_leave}</Badge>
            <Badge variant="neutral">Weekly Off: {dailyCounts.weekly_off}</Badge>
            <Badge variant="neutral">Holiday: {dailyCounts.holiday}</Badge>
          </div>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center justify-between text-sm text-slate-600">
                <span>Active Employees ({activePlant?.code ?? "No plant selected"})</span>
                <Badge variant="info">{markedCount} marked</Badge>
              </CardTitle>
            </CardHeader>
            <CardContent>
              {employeesQuery.isPending ? (
                <p className="py-8 text-center text-sm text-slate-500">Loading active roster…</p>
              ) : filteredEmployees.length === 0 ? (
                <p className="py-8 text-center text-sm text-slate-500">
                  No active employees match this filter.
                </p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {filteredEmployees.map((emp) => {
                    const current = draft[emp.id];
                    return (
                      <div
                        key={emp.id}
                        className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div>
                          <div className="font-medium text-slate-900">
                            {emp.full_name}{" "}
                            <span className="font-mono text-xs text-slate-500">
                              ({emp.employee_code})
                            </span>
                          </div>
                          <div className="text-xs text-slate-500">
                            {emp.designation_name || emp.designation || "Staff"}
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          {STATUS_BUTTONS.map((btn) => (
                            <button
                              key={btn.code}
                              type="button"
                              disabled={!canRecord}
                              aria-label={`Mark ${emp.full_name} as ${btn.label}`}
                              title={btn.label}
                              onClick={() =>
                                setDraft((prev) => ({ ...prev, [emp.id]: btn.code }))
                              }
                              className={cn(
                                "min-h-[40px] min-w-[40px] rounded-md border px-2 text-xs font-semibold transition-colors",
                                current === btn.code
                                  ? btn.activeCls
                                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50",
                              )}
                            >
                              {btn.short}
                            </button>
                          ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

          {canRecord && markedCount > 0 && (
            <div className="fixed bottom-4 left-4 right-4 z-20 mx-auto flex max-w-2xl items-center justify-between rounded-lg border border-slate-700 bg-slate-900 px-4 py-3 text-white shadow-lg lg:left-72">
              <span className="text-sm font-medium">{markedCount} employee(s) ready to save</span>
              <Button
                disabled={saveBulkMutation.isPending}
                onClick={() => saveBulkMutation.mutate()}
              >
                {saveBulkMutation.isPending ? "Saving…" : "Save Attendance"}
              </Button>
            </div>
          )}
        </>
      ) : (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="text-base">Monthly Attendance Calendar</CardTitle>
            <div className="flex items-center gap-2">
              <input
                type="number"
                aria-label="Calendar year"
                value={calYear}
                onChange={(e) => setCalYear(Number(e.target.value))}
                className="w-20 rounded-md border border-slate-300 px-2 py-1 text-sm"
              />
              <select
                aria-label="Calendar month"
                value={calMonth}
                onChange={(e) => setCalMonth(Number(e.target.value))}
                className="rounded-md border border-slate-300 px-2 py-1 text-sm"
              >
                {Array.from({ length: 12 }, (_, idx) => (
                  <option key={idx + 1} value={idx + 1}>
                    {new Date(2026, idx, 1).toLocaleString("en-IN", { month: "long" })}
                  </option>
                ))}
              </select>
            </div>
          </CardHeader>
          <CardContent>
            {calendarQuery.isPending ? (
              <p className="py-8 text-center text-sm text-slate-500">Loading calendar…</p>
            ) : calendarQuery.data && calendarQuery.data.rows.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="sticky left-0 bg-white py-2 pr-3">Employee</th>
                      {Array.from({ length: calendarQuery.data.days_in_month }, (_, i) => (
                        <th key={i + 1} className="px-1 py-2 text-center font-mono">
                          {i + 1}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {calendarQuery.data.rows.map((row) => (
                      <tr key={row.employee_id}>
                        <td className="sticky left-0 whitespace-nowrap bg-white py-2 pr-3">
                          <div className="font-medium text-slate-900">{row.full_name}</div>
                          <div className="font-mono text-[10px] text-slate-500">
                            {row.employee_code}
                          </div>
                        </td>
                        {Array.from({ length: calendarQuery.data.days_in_month }, (_, i) => {
                          const code = row.days[String(i + 1)];
                          return (
                            <td key={i + 1} className="px-0.5 py-1 text-center">
                              {code ? (
                                <span
                                  title={code}
                                  className={`inline-block min-w-[22px] rounded px-1 py-0.5 text-[10px] font-semibold ${COLOR_BY_STATUS[code] ?? "bg-slate-100"}`}
                                >
                                  {SHORT_BY_STATUS[code] ?? "?"}
                                </span>
                              ) : (
                                <span className="text-slate-300">·</span>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="py-8 text-center text-sm text-slate-500">No attendance rows yet.</p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
