import { type ReactNode, createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, apiRequest } from "@/services/api";
import type { CurrentUser, PlantSummary } from "@/types/auth";

interface AuthContextValue {
  user: CurrentUser | null;
  isLoading: boolean;
  activePlant: PlantSummary | null;
  setActivePlant: (plant: PlantSummary) => void;
  hasPermission: (permCode: string) => boolean;
  login: (email: string, password: string) => Promise<{ mfaRequired: boolean }>;
  verifyMfaLogin: (code: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [activePlant, setActivePlantState] = useState<PlantSummary | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const syncUser = useCallback((nextUser: CurrentUser | null) => {
    setUser(nextUser);
    if (!nextUser || nextUser.plants.length === 0) {
      setActivePlantState(null);
      return;
    }
    setActivePlantState((prev) => {
      if (prev && nextUser.plants.some((p) => p.id === prev.id)) {
        return prev;
      }
      return nextUser.plants[0] ?? null;
    });
  }, []);

  const refreshUser = useCallback(async () => {
    try {
      await apiRequest<{ csrf_token: string }>("/auth/csrf/");
      const me = await apiRequest<CurrentUser>("/auth/me/");
      syncUser(me);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        syncUser(null);
      } else {
        syncUser(null);
      }
    } finally {
      setIsLoading(false);
    }
  }, [syncUser]);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  const login = useCallback(
    async (email: string, password: string): Promise<{ mfaRequired: boolean }> => {
      await apiRequest<{ csrf_token: string }>("/auth/csrf/");
      const res = await apiRequest<{ mfa_required: boolean; user?: CurrentUser }>("/auth/login/", {
        method: "POST",
        body: { email, password },
      });
      if (res.mfa_required) {
        return { mfaRequired: true };
      }
      if (res.user) {
        syncUser(res.user);
      }
      return { mfaRequired: false };
    },
    [syncUser],
  );

  const verifyMfaLogin = useCallback(
    async (code: string): Promise<void> => {
      const res = await apiRequest<{ user: CurrentUser }>("/auth/mfa/login-verify/", {
        method: "POST",
        body: { code },
      });
      syncUser(res.user);
    },
    [syncUser],
  );

  const logout = useCallback(async (): Promise<void> => {
    try {
      await apiRequest<void>("/auth/logout/", { method: "POST" });
    } finally {
      syncUser(null);
    }
  }, [syncUser]);

  const hasPermission = useCallback(
    (permCode: string): boolean => {
      if (!user) return false;
      return user.permissions.includes(permCode);
    },
    [user],
  );

  const setActivePlant = useCallback((plant: PlantSummary) => {
    setActivePlantState(plant);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        activePlant,
        setActivePlant,
        hasPermission,
        login,
        verifyMfaLogin,
        logout,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}
