import { WifiOff } from "lucide-react";
import { useOnlineStatus } from "@/hooks/useOnlineStatus";
import { getDictionary } from "@/utils/i18n";

export function ConnectivityBanner() {
  const isOnline = useOnlineStatus();
  const t = getDictionary("en");

  if (isOnline) {
    return null;
  }

  return (
    <div
      role="alert"
      className="flex items-center justify-center gap-2 bg-amber-700 px-4 py-2 text-sm font-medium text-white"
    >
      <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{t.offlineBanner}</span>
    </div>
  );
}
