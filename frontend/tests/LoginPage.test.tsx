import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "@/app/AuthContext";
import { LoginPage } from "@/pages/LoginPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("LoginPage", () => {
  it("validates inputs and transitions cleanly to MFA step when required", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/auth/csrf/")) {
        return new Response(JSON.stringify({ csrf_token: "tok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/auth/me/")) {
        return new Response(
          JSON.stringify({
            error: { code: "authentication_required", message: "Not authenticated", details: {}, request_id: null },
          }),
          { status: 401, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/auth/login/")) {
        return new Response(JSON.stringify({ mfa_required: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response("{}", { status: 404 });
    });

    render(
      <MemoryRouter>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: "owner@alpha.test" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "StrongPassword!123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Sign in$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Two-Factor Verification/i)).toBeInTheDocument();
    });
  });
});
