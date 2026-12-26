import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Factory, ShieldAlert } from "lucide-react";
import { z } from "zod";
import { useAuth } from "@/app/AuthContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError } from "@/services/api";

const loginSchema = z.object({
  email: z.string().email("Enter a valid email address."),
  password: z.string().min(1, "Password is required."),
});

const mfaSchema = z.object({
  code: z.string().min(6, "Enter your 6-digit code or recovery code."),
});

export function LoginPage() {
  const navigate = useNavigate();
  const { login, verifyMfaLogin } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [mfaStep, setMfaStep] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const parsed = loginSchema.safeParse({ email, password });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? "Please check your inputs.");
      return;
    }
    setSubmitting(true);
    try {
      const result = await login(parsed.data.email, parsed.data.password);
      if (result.mfaRequired) {
        setMfaStep(true);
      } else {
        navigate("/", { replace: true });
      }
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Unable to sign in. Please try again later.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const parsed = mfaSchema.safeParse({ code: mfaCode.trim() });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? "Enter a valid code.");
      return;
    }
    setSubmitting(true);
    try {
      await verifyMfaLogin(parsed.data.code);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Verification failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-900 p-4">
      <div className="w-full max-w-md space-y-6">
        <div className="flex items-center justify-center gap-3 text-white">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-amber-600">
            <Factory className="h-6 w-6" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">StoneCrusher ERP</h1>
            <p className="text-xs text-slate-400">Smart Plant Management System</p>
          </div>
        </div>

        <Card className="border-slate-700 bg-white">
          <CardHeader>
            <CardTitle className="text-lg">
              {mfaStep ? "Two-Factor Verification" : "Sign in to your plant"}
            </CardTitle>
            <p className="text-sm text-slate-600">
              {mfaStep
                ? "Enter the 6-digit code from your authenticator app or a single-use recovery code."
                : "Use your authorized organization credentials. Sessions use secure HttpOnly cookies."}
            </p>
          </CardHeader>
          <CardContent>
            {error && (
              <div
                role="alert"
                className="mb-4 flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700"
              >
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}

            {!mfaStep ? (
              <form onSubmit={(e) => void handleLogin(e)} className="space-y-4" noValidate>
                <div>
                  <label htmlFor="email" className="block text-sm font-medium text-slate-700">
                    Email address
                  </label>
                  <input
                    id="email"
                    type="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm shadow-sm focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-500/30"
                  />
                </div>
                <div>
                  <label htmlFor="password" className="block text-sm font-medium text-slate-700">
                    Password
                  </label>
                  <input
                    id="password"
                    type="password"
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm shadow-sm focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-500/30"
                  />
                </div>
                <Button type="submit" className="w-full" disabled={submitting}>
                  {submitting ? "Signing in…" : "Sign in"}
                </Button>
              </form>
            ) : (
              <form onSubmit={(e) => void handleMfa(e)} className="space-y-4" noValidate>
                <div>
                  <label htmlFor="mfa-code" className="block text-sm font-medium text-slate-700">
                    Verification or recovery code
                  </label>
                  <input
                    id="mfa-code"
                    type="text"
                    inputMode="text"
                    autoComplete="one-time-code"
                    required
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value)}
                    className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm tracking-widest shadow-sm focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-500/30"
                  />
                </div>
                <Button type="submit" className="w-full" disabled={submitting}>
                  {submitting ? "Verifying…" : "Verify & Continue"}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  className="w-full"
                  onClick={() => {
                    setMfaStep(false);
                    setMfaCode("");
                    setError(null);
                  }}
                >
                  Back to sign in
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
