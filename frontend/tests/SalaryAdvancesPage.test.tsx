import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "@/app/AuthContext";
import { SalaryAdvancesPage } from "@/pages/SalaryAdvancesPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("SalaryAdvancesPage", () => {
  it("renders summary totals and quick amount buttons", async () => {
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
            id: "u1",
            email: "owner@test.in",
            full_name: "Owner",
            mfa_enabled: false,
            organization: {
              id: "o1",
              name: "Org",
              slug: "org",
              currency_code: "INR",
              timezone: "Asia/Kolkata",
            },
            plants: [{ id: "p1", code: "P1", name: "Main", city: "Pune" }],
            assignments: [],
            permissions: ["payroll.view", "payroll.manage"],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/payroll/advances/summary/")) {
        return new Response(
          JSON.stringify({
            count: 3,
            total_advance_paid: "800.00",
            total_advance_recovered: "0.00",
            outstanding_advance_balance: "800.00",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({ count: 0, next: null, previous: null, results: [] }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <SalaryAdvancesPage />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getAllByText(/800\.00/).length).toBeGreaterThanOrEqual(2);
    });

    fireEvent.click(screen.getByRole("button", { name: /Record advance/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "₹500" })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "₹500" }));
    expect((screen.getByLabelText(/Advance amount/i) as HTMLInputElement).value).toBe("500");
  });
});
