import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, KeyRound, ShieldCheck, Users } from "lucide-react";
import { useAuth } from "@/app/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, apiRequest } from "@/services/api";
import type { ManagedPlant, ManagedUser, OrgSettings, PaginatedResponse } from "@/types/auth";

export function SettingsPage() {
  const { user, hasPermission, refreshUser } = useAuth();
  const qc = useQueryClient();
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Security form states
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [reauthPassword, setReauthPassword] = useState("");
  const [mfaSetupSecret, setMfaSetupSecret] = useState<string | null>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [policyDraft, setPolicyDraft] = useState<Partial<OrgSettings>>({});

  const canManageOrg = hasPermission("org.settings.manage");
  const canManageUsers = hasPermission("users.manage");

  const settingsQuery = useQuery({
    queryKey: ["org-settings"],
    queryFn: () => apiRequest<OrgSettings>("/organization/settings/"),
    enabled: canManageOrg,
    retry: false,
  });

  const plantsQuery = useQuery({
    queryKey: ["plants"],
    queryFn: () => apiRequest<PaginatedResponse<ManagedPlant>>("/plants/?page_size=50"),
    retry: false,
  });

  const usersQuery = useQuery({
    queryKey: ["users"],
    queryFn: () => apiRequest<PaginatedResponse<ManagedUser>>("/users/?page_size=50"),
    enabled: canManageUsers,
    retry: false,
  });

  const policyMutation = useMutation({
    mutationFn: () =>
      apiRequest<OrgSettings>("/organization/settings/", {
        method: "PATCH",
        body: { ...policyDraft, payroll_policy_confirmed: true },
      }),
    onSuccess: async () => {
      setPolicyDraft({});
      setFeedback("Monthly payroll policy saved and confirmed.");
      setErrorMsg(null);
      await qc.invalidateQueries({ queryKey: ["org-settings"] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to update policy.");
    },
  });

  const passwordMutation = useMutation({
    mutationFn: () =>
      apiRequest("/auth/password-change/", {
        method: "POST",
        body: { current_password: currentPassword, new_password: newPassword },
      }),
    onSuccess: () => {
      setFeedback("Password updated. Other active sessions were invalidated.");
      setErrorMsg(null);
      setCurrentPassword("");
      setNewPassword("");
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Password update failed.");
    },
  });

  const startMfaMutation = useMutation({
    mutationFn: async () => {
      await apiRequest("/auth/reauthenticate/", {
        method: "POST",
        body: { password: reauthPassword },
      });
      return apiRequest<{ secret: string; otpauth_uri: string }>("/auth/mfa/setup/", {
        method: "POST",
      });
    },
    onSuccess: (data) => {
      setMfaSetupSecret(data.secret);
      setReauthPassword("");
      setErrorMsg(null);
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not start MFA setup.");
    },
  });

  const confirmMfaMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ mfa_enabled: boolean; recovery_codes: string[] }>("/auth/mfa/confirm/", {
        method: "POST",
        body: { code: mfaCode },
      }),
    onSuccess: async (data) => {
      setRecoveryCodes(data.recovery_codes);
      setMfaSetupSecret(null);
      setMfaCode("");
      setFeedback("MFA enabled. Save your recovery codes securely — they are shown only once.");
      await refreshUser();
      await qc.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Invalid MFA code.");
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Settings &amp; Security</h1>
        <p className="text-sm text-slate-600">
          Organization policies, assigned plants, user access, and account security controls.
        </p>
      </div>

      {feedback && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {feedback}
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

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Plants */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Building2 className="h-4 w-4 text-amber-600" aria-hidden="true" />
              Assigned Plants
            </CardTitle>
          </CardHeader>
          <CardContent>
            {plantsQuery.isPending ? (
              <p className="text-sm text-slate-500">Loading plants…</p>
            ) : plantsQuery.data && plantsQuery.data.results.length > 0 ? (
              <ul className="divide-y divide-slate-100 text-sm">
                {plantsQuery.data.results.map((plant) => (
                  <li key={plant.id} className="flex items-center justify-between py-2.5">
                    <div>
                      <div className="font-medium text-slate-900">
                        {plant.code} — {plant.name}
                      </div>
                      <div className="text-xs text-slate-500">
                        {plant.city}, {plant.state} • {plant.timezone}
                      </div>
                    </div>
                    <Badge variant={plant.is_active ? "success" : "neutral"}>
                      {plant.is_active ? "Active" : "Inactive"}
                    </Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-slate-500">No plants assigned.</p>
            )}
          </CardContent>
        </Card>

        {/* Organization & Monthly Payroll Policy (Owner) */}
        {canManageOrg && (
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center justify-between text-base">
                <span>Monthly Payroll Policy</span>
                {settingsQuery.data && (
                  <Badge variant={settingsQuery.data.payroll_policy_confirmed ? "success" : "warning"}>
                    {settingsQuery.data.payroll_policy_confirmed ? "Confirmed" : "Needs Review"}
                  </Badge>
                )}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm text-slate-700">
              {settingsQuery.isPending ? (
                <p className="text-slate-500">Loading policies…</p>
              ) : settingsQuery.data ? (
                <>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <div>
                      <label className="block text-xs font-medium text-slate-600">
                        Calculation Basis
                      </label>
                      <select
                        value={
                          policyDraft.payable_day_policy ?? settingsQuery.data.payable_day_policy
                        }
                        onChange={(e) =>
                          setPolicyDraft((p) => ({ ...p, payable_day_policy: e.target.value }))
                        }
                        className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-xs"
                      >
                        <option value="fixed_30">Fixed 30 Days</option>
                        <option value="calendar_days">Actual Calendar Days (28–31)</option>
                        <option value="working_days">Scheduled Working Days</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-600">
                        Rounding Rule
                      </label>
                      <select
                        value={
                          policyDraft.salary_rounding_mode ??
                          settingsQuery.data.salary_rounding_mode
                        }
                        onChange={(e) =>
                          setPolicyDraft((p) => ({ ...p, salary_rounding_mode: e.target.value }))
                        }
                        className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-xs"
                      >
                        <option value="two_decimal">Nearest Paise (0.01)</option>
                        <option value="nearest_rupee">Nearest Rupee (1.00)</option>
                      </select>
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={policyDraft.weekly_off_paid ?? settingsQuery.data.weekly_off_paid}
                        onChange={(e) =>
                          setPolicyDraft((p) => ({ ...p, weekly_off_paid: e.target.checked }))
                        }
                      />
                      Weekly offs paid
                    </label>
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={
                          policyDraft.paid_holiday_paid ?? settingsQuery.data.paid_holiday_paid
                        }
                        onChange={(e) =>
                          setPolicyDraft((p) => ({ ...p, paid_holiday_paid: e.target.checked }))
                        }
                      />
                      Holidays paid
                    </label>
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={policyDraft.paid_leave_paid ?? settingsQuery.data.paid_leave_paid}
                        onChange={(e) =>
                          setPolicyDraft((p) => ({ ...p, paid_leave_paid: e.target.checked }))
                        }
                      />
                      Paid leave paid
                    </label>
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={
                          policyDraft.unpaid_leave_deducted ??
                          settingsQuery.data.unpaid_leave_deducted
                        }
                        onChange={(e) =>
                          setPolicyDraft((p) => ({ ...p, unpaid_leave_deducted: e.target.checked }))
                        }
                      />
                      Deduct unpaid leave
                    </label>
                    <label className="flex items-center gap-2 sm:col-span-2">
                      <input
                        type="checkbox"
                        checked={
                          policyDraft.google_drive_salary_slips_enabled ??
                          settingsQuery.data.google_drive_salary_slips_enabled
                        }
                        onChange={(e) =>
                          setPolicyDraft((p) => ({
                            ...p,
                            google_drive_salary_slips_enabled: e.target.checked,
                          }))
                        }
                      />
                      Opt-in: queue individual salary slips for Drive backup (requires OAuth setup)
                    </label>
                  </div>
                  <Button
                    size="sm"
                    disabled={policyMutation.isPending}
                    onClick={() => policyMutation.mutate()}
                  >
                    Save &amp; Confirm Policy
                  </Button>
                </>
              ) : null}
            </CardContent>
          </Card>
        )}

        {/* Password Change */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <KeyRound className="h-4 w-4 text-amber-600" aria-hidden="true" />
              Change Password
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div>
              <label htmlFor="cur-pw" className="block text-xs font-medium text-slate-700">
                Current password
              </label>
              <input
                id="cur-pw"
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="new-pw" className="block text-xs font-medium text-slate-700">
                New password (min 12 chars)
              </label>
              <input
                id="new-pw"
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <Button
              size="sm"
              disabled={!currentPassword || newPassword.length < 12 || passwordMutation.isPending}
              onClick={() => passwordMutation.mutate()}
            >
              Update password
            </Button>
          </CardContent>
        </Card>

        {/* MFA Setup */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between text-base">
              <span className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-amber-600" aria-hidden="true" />
                Two-Factor Authentication (TOTP)
              </span>
              <Badge variant={user?.mfa_enabled ? "success" : "warning"}>
                {user?.mfa_enabled ? "Enabled" : "Not enabled"}
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {recoveryCodes && (
              <div className="rounded-md border border-amber-200 bg-amber-50 p-3">
                <p className="font-medium text-amber-900">Save these recovery codes once:</p>
                <div className="mt-2 grid grid-cols-2 gap-1 font-mono text-xs text-amber-950">
                  {recoveryCodes.map((c) => (
                    <span key={c}>{c}</span>
                  ))}
                </div>
              </div>
            )}

            {!user?.mfa_enabled && !mfaSetupSecret && (
              <>
                <p className="text-slate-600">
                  Confirm your password to generate a TOTP secret for your authenticator app.
                </p>
                <input
                  type="password"
                  placeholder="Current password"
                  aria-label="Confirm password to enable MFA"
                  value={reauthPassword}
                  onChange={(e) => setReauthPassword(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
                <Button
                  size="sm"
                  disabled={!reauthPassword || startMfaMutation.isPending}
                  onClick={() => startMfaMutation.mutate()}
                >
                  Start MFA setup
                </Button>
              </>
            )}

            {mfaSetupSecret && (
              <div className="space-y-2">
                <p className="text-xs text-slate-600">
                  Add this Base32 key to your authenticator app:
                </p>
                <code className="block rounded bg-slate-100 p-2 font-mono text-xs">
                  {mfaSetupSecret}
                </code>
                <input
                  type="text"
                  placeholder="6-digit code"
                  aria-label="Authenticator verification code"
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
                <Button
                  size="sm"
                  disabled={mfaCode.trim().length < 6 || confirmMfaMutation.isPending}
                  onClick={() => confirmMfaMutation.mutate()}
                >
                  Confirm &amp; enable MFA
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Users table (Owner only) */}
      {canManageUsers && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Users className="h-4 w-4 text-amber-600" aria-hidden="true" />
              Organization Users
            </CardTitle>
          </CardHeader>
          <CardContent>
            {usersQuery.isPending ? (
              <p className="text-sm text-slate-500">Loading users…</p>
            ) : usersQuery.data ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="py-2 pr-4">Name</th>
                      <th className="py-2 pr-4">Email</th>
                      <th className="py-2 pr-4">Roles</th>
                      <th className="py-2 pr-4">MFA</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {usersQuery.data.results.map((u) => (
                      <tr key={u.id}>
                        <td className="py-2.5 pr-4 font-medium text-slate-900">{u.full_name}</td>
                        <td className="py-2.5 pr-4 text-slate-600">{u.email}</td>
                        <td className="py-2.5 pr-4">
                          <div className="flex flex-wrap gap-1">
                            {u.assignments.map((a) => (
                              <Badge key={a.id} variant="neutral">
                                {a.role_name} ({a.plant_code})
                              </Badge>
                            ))}
                          </div>
                        </td>
                        <td className="py-2.5 pr-4">
                          <Badge variant={u.mfa_enabled ? "success" : "warning"}>
                            {u.mfa_enabled ? "On" : "Off"}
                          </Badge>
                        </td>
                        <td className="py-2.5">
                          <Badge variant={u.is_active ? "success" : "danger"}>
                            {u.is_active ? "Active" : "Inactive"}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
