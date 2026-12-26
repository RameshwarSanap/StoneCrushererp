import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ScrollText, Search } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest } from "@/services/api";
import type { AuditLogEntry, PaginatedResponse } from "@/types/auth";
import { formatDateIN } from "@/utils/format";

export function AuditLogsPage() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  const query = useQuery({
    queryKey: ["audit-logs", page, search],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: "25" });
      if (search.trim()) {
        params.set("search", search.trim());
      }
      return apiRequest<PaginatedResponse<AuditLogEntry>>(`/audit-logs/?${params.toString()}`);
    },
    retry: false,
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <ScrollText className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Audit Logs
          </h1>
          <p className="text-sm text-slate-600">
            Append-only history of sensitive authentication, RBAC, and operational events.
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search
            className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400"
            aria-hidden="true"
          />
          <input
            type="search"
            aria-label="Search audit logs"
            placeholder="Search action, entity, actor…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            className="w-full rounded-md border border-slate-300 bg-white py-2 pl-9 pr-3 text-sm focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-500/30"
          />
        </div>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">
            {query.data ? `${query.data.count} recorded event(s)` : "Audit Trail"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {query.isPending ? (
            <div className="py-10 text-center text-sm text-slate-500">Loading audit logs…</div>
          ) : query.isError ? (
            <div role="alert" className="py-8 text-center text-sm text-red-700">
              {query.error instanceof ApiError
                ? query.error.message
                : "Failed to load audit logs."}
            </div>
          ) : query.data.results.length === 0 ? (
            <div className="py-10 text-center text-sm text-slate-500">
              No matching audit events found.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Date</th>
                    <th className="py-2 pr-4">Action</th>
                    <th className="py-2 pr-4">Entity</th>
                    <th className="py-2 pr-4">Actor</th>
                    <th className="py-2 pr-4">Plant</th>
                    <th className="py-2">Request ID</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((entry) => (
                    <tr key={entry.id} className="hover:bg-slate-50">
                      <td className="whitespace-nowrap py-2.5 pr-4 text-slate-600">
                        {formatDateIN(entry.created_at)}
                      </td>
                      <td className="py-2.5 pr-4">
                        <Badge variant="info">{entry.action}</Badge>
                      </td>
                      <td className="py-2.5 pr-4 font-mono text-xs text-slate-700">
                        {entry.entity_type}
                        {entry.entity_id ? `:${entry.entity_id.slice(0, 8)}` : ""}
                      </td>
                      <td className="py-2.5 pr-4 text-slate-700">
                        {entry.actor_email ?? "—"}
                      </td>
                      <td className="py-2.5 pr-4 text-slate-600">{entry.plant_code ?? "—"}</td>
                      <td className="py-2.5 font-mono text-xs text-slate-400">
                        {entry.request_id ? entry.request_id.slice(0, 8) : "—"}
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
    </div>
  );
}
