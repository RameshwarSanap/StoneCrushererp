import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "@/app/AuthContext";
import { FuelPage } from "@/pages/FuelPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("FuelPage", () => {
  it("computes live preview total for 50 L @ ₹95/L = ₹4,750.00 (AC-04)", async () => {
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
            email: "sup@test.in",
            full_name: "Sup",
            mfa_enabled: false,
            organization: { id: "o1", name: "Org", slug: "org", currency_code: "INR", timezone: "Asia/Kolkata" },
            plants: [{ id: "p1", code: "P1", name: "Main", city: "Pune" }],
            assignments: [],
            permissions: ["fuel.view", "fuel.record"],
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
          <FuelPage />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByLabelText(/Litres/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Litres/i), { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText(/Price \/ L/i), { target: { value: "95" } });
    expect(screen.getByTestId("fuel-preview-total").textContent).toContain("4,750.00");
  });
});
