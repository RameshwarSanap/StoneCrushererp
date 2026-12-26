import { useQuery } from "@tanstack/react-query";
import { Activity, Database, RefreshCw, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchLiveness, fetchReadiness } from "@/services/api";
import { getDictionary } from "@/utils/i18n";

export function HomePage() {
  const t = getDictionary("en");

  const livenessQuery = useQuery({
    queryKey: ["health", "live"],
    queryFn: fetchLiveness,
    retry: false,
  });

  const readinessQuery = useQuery({
    queryKey: ["health", "ready"],
    queryFn: fetchReadiness,
    retry: false,
  });

  const handleRecheck = () => {
    void livenessQuery.refetch();
    void readinessQuery.refetch();
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            {t.status.foundationTitle}
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-600">{t.status.foundationSubtitle}</p>
        </div>
        <Button
          variant="outline"
          onClick={handleRecheck}
          disabled={livenessQuery.isFetching || readinessQuery.isFetching}
        >
          <RefreshCw
            className={`h-4 w-4 ${livenessQuery.isFetching || readinessQuery.isFetching ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          {t.status.retry}
        </Button>
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium text-slate-600">
              {t.status.liveHealth}
            </CardTitle>
            <Activity className="h-4 w-4 text-slate-400" aria-hidden="true" />
          </CardHeader>
          <CardContent>
            {livenessQuery.isPending ? (
              <Badge variant="info">{t.status.checking}</Badge>
            ) : livenessQuery.isError ? (
              <Badge variant="danger">{t.status.unreachable}</Badge>
            ) : (
              <Badge variant="success">{t.status.healthy}</Badge>
            )}
            <p className="mt-2 text-xs text-slate-500">Live probe: GET /health/live</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium text-slate-600">
              {t.status.readiness}
            </CardTitle>
            <Database className="h-4 w-4 text-slate-400" aria-hidden="true" />
          </CardHeader>
          <CardContent>
            {readinessQuery.isPending ? (
              <Badge variant="info">{t.status.checking}</Badge>
            ) : readinessQuery.isError ? (
              <Badge variant="warning">{t.status.unreachable}</Badge>
            ) : readinessQuery.data.status === "ready" ? (
              <Badge variant="success">{t.status.healthy}</Badge>
            ) : (
              <Badge variant="warning">{t.status.degraded}</Badge>
            )}
            <p className="mt-2 text-xs text-slate-500">Live probe: GET /health/ready</p>
            {readinessQuery.data?.checks && (
              <div className="mt-2 space-y-1 text-xs text-slate-600">
                {Object.entries(readinessQuery.data.checks).map(([key, value]) => (
                  <div key={key} className="flex items-center justify-between">
                    <span className="capitalize">{key}</span>
                    <span className="font-medium">{value}</span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium text-slate-600">
              Security Posture
            </CardTitle>
            <ShieldCheck className="h-4 w-4 text-amber-600" aria-hidden="true" />
          </CardHeader>
          <CardContent>
            <Badge variant="neutral">Phase 1 Baseline</Badge>
            <ul className="mt-2 space-y-1 text-xs text-slate-600">
              <li>• Same-origin cookie + CSRF client</li>
              <li>• Zero tokens in localStorage</li>
              <li>• Strict TypeScript &amp; ESLint</li>
              <li>• Deny-by-default DRF backend</li>
            </ul>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
