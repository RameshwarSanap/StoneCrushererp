import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, FileDown } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest, getCookie } from "@/services/api";

interface CatalogItem {
  key: string;
  title: string;
  permission: string;
}

interface PreviewResponse {
  key: string;
  title: string;
  headers: string[];
  rows: unknown[][];
}

export function ReportsPage() {
  const { activePlant } = useAuth();
  const [selectedKey, setSelectedKey] = useState<string | null>(null);

  const catalogQuery = useQuery({
    queryKey: ["report-catalog"],
    queryFn: () => apiRequest<{ results: CatalogItem[] }>("/reports/"),
    retry: false,
  });

  const previewQuery = useQuery({
    queryKey: ["report-preview", selectedKey, activePlant?.id],
    queryFn: () => {
      const qs = activePlant?.id ? `?plant=${activePlant.id}` : "";
      return apiRequest<PreviewResponse>(`/reports/${selectedKey}/${qs}`);
    },
    enabled: Boolean(selectedKey),
    retry: false,
  });

  const handleExport = async (key: string, format: "xlsx" | "pdf") => {
    const qs = activePlant?.id
      ? `?export_format=${format}&plant=${activePlant.id}`
      : `?export_format=${format}`;
    const headers = new Headers();
    const csrf = getCookie("csrftoken");
    if (csrf) headers.set("X-CSRFToken", csrf);

    const res = await fetch(`/api/v1/reports/${key}/export/${qs}`, {
      method: "POST",
      headers,
      credentials: "include",
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${key}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <BarChart3 className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Reports &amp; Analytics
        </h1>
        <p className="text-sm text-slate-600">
          Authorized backend-generated reports with formula-injection-safe Excel and PDF exports.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {catalogQuery.data?.results.map((item) => (
          <Card
            key={item.key}
            className={selectedKey === item.key ? "border-amber-500 ring-1 ring-amber-500" : ""}
          >
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">{item.title}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" onClick={() => setSelectedKey(item.key)}>
                Preview
              </Button>
              <Button size="sm" onClick={() => void handleExport(item.key, "xlsx")}>
                <FileDown className="h-3.5 w-3.5" aria-hidden="true" />
                Excel
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => void handleExport(item.key, "pdf")}
              >
                PDF
              </Button>
            </CardContent>
          </Card>
        ))}
      </div>

      {previewQuery.data && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">
              {previewQuery.data.title} ({previewQuery.data.rows.length} row(s))
            </CardTitle>
          </CardHeader>
          <CardContent>
            {previewQuery.data.rows.length === 0 ? (
              <p className="py-6 text-center text-sm text-slate-500">
                No matching records for this report.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 uppercase text-slate-500">
                    <tr>
                      {previewQuery.data.headers.map((h) => (
                        <th key={h} className="py-2 pr-4">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {previewQuery.data.rows.slice(0, 100).map((row, rIdx) => (
                      <tr key={rIdx}>
                        {row.map((cell, cIdx) => (
                          <td key={cIdx} className="py-2 pr-4 text-slate-700">
                            {String(cell ?? "—")}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
