import { useQuery } from "@tanstack/react-query";
import { Store } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/api";
import type { PaginatedResponse } from "@/types/auth";
import { formatINR } from "@/utils/format";

interface PartyRow {
  id: string;
  code: string;
  name: string;
  mobile_number: string;
  gstin: string;
  opening_balance: string;
  is_active: boolean;
}

export function CustomersPage() {
  const query = useQuery({
    queryKey: ["customers"],
    queryFn: () => apiRequest<PaginatedResponse<PartyRow>>("/customers/?page_size=50"),
    retry: false,
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-900">
          <Store className="h-6 w-6 text-amber-600" aria-hidden="true" />
          Customers
        </h1>
        <p className="text-sm text-slate-600">
          Customer profiles, configurable GSTIN metadata, and opening balances.
        </p>
      </div>
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm text-slate-600">
            {query.data ? `${query.data.count} customer(s)` : "Customers"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {query.data && query.data.results.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-4">Code</th>
                    <th className="py-2 pr-4">Name</th>
                    <th className="py-2 pr-4">Mobile</th>
                    <th className="py-2 pr-4">Opening Balance</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {query.data.results.map((c) => (
                    <tr key={c.id}>
                      <td className="py-2.5 pr-4 font-mono text-xs">{c.code}</td>
                      <td className="py-2.5 pr-4 font-medium">{c.name}</td>
                      <td className="py-2.5 pr-4 text-slate-600">{c.mobile_number || "—"}</td>
                      <td className="tabular-nums py-2.5 pr-4">
                        {formatINR(c.opening_balance)}
                      </td>
                      <td className="py-2.5">
                        <Badge variant={c.is_active ? "success" : "neutral"}>
                          {c.is_active ? "Active" : "Inactive"}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="py-8 text-center text-sm text-slate-500">No customers added yet.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
