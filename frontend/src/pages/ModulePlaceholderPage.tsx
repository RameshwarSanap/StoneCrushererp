import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface ModulePlaceholderPageProps {
  title: string;
  phase: string;
  description: string;
}

export function ModulePlaceholderPage({
  title,
  phase,
  description,
}: ModulePlaceholderPageProps) {
  return (
    <div className="mx-auto max-w-3xl">
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between gap-2">
            <CardTitle className="text-xl">{title}</CardTitle>
            <Badge variant="info">{phase}</Badge>
          </div>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-slate-600">{description}</p>
          <p className="mt-3 text-xs text-slate-500">
            No sample or hardcoded operational data is rendered here. This module will connect to
            live authorized PostgreSQL endpoints when {phase} is implemented.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
