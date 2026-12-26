import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CheckCheck, RefreshCw } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";

interface NotificationRow {
  id: string;
  category: string;
  severity: "info" | "warning" | "critical";
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export function NotificationsPage() {
  const { hasPermission } = useAuth();
  const qc = useQueryClient();
  const canScan = hasPermission("plants.manage");

  const query = useQuery({
    queryKey: ["notifications"],
    queryFn: () => apiRequest<PaginatedResponse<NotificationRow>>("/notifications/?page_size=50"),
    retry: false,
  });

  const readMutation = useMutation({
    mutationFn: (id: string) => apiRequest(`/notifications/${id}/read/`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });

  const readAllMutation = useMutation({
    mutationFn: () => apiRequest("/notifications/read-all/", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });

  const scanMutation = useMutation({
    mutationFn: () => apiRequest("/notifications/scan/", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
            <Bell className="h-6 w-6 text-amber-600" aria-hidden="true" />
            Notifications &amp; Alerts
          </h1>
          <p className="text-sm text-slate-600">
            Deduplicated, role-filtered operational and financial reminders.
          </p>
        </div>
        <div className="flex gap-2">
          {canScan && (
            <Button
              size="sm"
              variant="outline"
              disabled={scanMutation.isPending}
              onClick={() => scanMutation.mutate()}
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Scan Alerts
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={readAllMutation.isPending}
            onClick={() => readAllMutation.mutate()}
          >
            <CheckCheck className="h-4 w-4" aria-hidden="true" />
            Mark All Read
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">
            {query.data ? `${query.data.count} notification(s)` : "Alerts"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {query.data && query.data.results.length > 0 ? (
            <ul className="divide-y divide-slate-100">
              {query.data.results.map((n) => (
                <li
                  key={n.id}
                  className={`flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between ${
                    n.is_read ? "opacity-60" : ""
                  }`}
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <Badge
                        variant={
                          n.severity === "critical"
                            ? "danger"
                            : n.severity === "warning"
                              ? "warning"
                              : "info"
                        }
                      >
                        {n.severity}
                      </Badge>
                      <span className="font-medium text-slate-900">{n.title}</span>
                    </div>
                    <p className="mt-1 text-sm text-slate-600">{n.message}</p>
                  </div>
                  {!n.is_read && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => readMutation.mutate(n.id)}
                    >
                      Mark read
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">All caught up — no alerts.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
