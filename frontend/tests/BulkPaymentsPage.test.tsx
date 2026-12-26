import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "@/app/AuthContext";
import { BulkPaymentsPage } from "@/pages/BulkPaymentsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("BulkPaymentsPage", () => {
  it("requires explicit confirmation and sends an Idempotency-Key header", async () => {
    let capturedIdempKey: string | null = null;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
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
            email: "acc@test.in",
            full_name: "Accountant",
            mfa_enabled: false,
            organization: { id: "o1", name: "Org", slug: "org", currency_code: "INR", timezone: "Asia/Kolkata" },
            plants: [{ id: "p1", code: "P1", name: "Main", city: "Pune" }],
            assignments: [],
            permissions: ["payroll.view", "payments.record"],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/payroll/records/payable-summary/")) {
        return new Response(
          JSON.stringify({
            total_approved_payable: "15000.00",
            total_paid_to_date: "10000.00",
            total_pending_to_date: "5000.00",
            total_draft_estimated: "0.00",
            total_outstanding_advances: "0.00",
            payable_record_count: 1,
            pending_by_employee: { "emp-1": "5000.00" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/employees/")) {
        return new Response(
          JSON.stringify({
            count: 1,
            next: null,
            previous: null,
            results: [{ id: "emp-1", employee_code: "EMP-101", full_name: "Vijay Shinde", designation: "Driver" }],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/payroll/records/")) {
        return new Response(
          JSON.stringify({
            count: 1,
            next: null,
            previous: null,
            results: [
              {
                id: "rec-1",
                employee: "emp-1",
                payroll_period: "per-1",
                employee_code: "EMP-101",
                employee_name: "Vijay Shinde",
                net_payable: "15000.00",
                paid_amount: "10000.00",
                pending_amount: "5000.00",
                status: "partially_paid",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/payroll/payment-batches/")) {
        const hdrs = new Headers(init?.headers);
        capturedIdempKey = hdrs.get("Idempotency-Key");
        return new Response(
          JSON.stringify({ batch_no: "PAY-001", total_amount: "5000.00" }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <BulkPaymentsPage />
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Vijay Shinde")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: /Preview & Confirm Batch/i }));
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: /Confirm bulk payment batch/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Confirm & Record Payments/i }));
    await waitFor(() => {
      expect(screen.getByText(/PAY-001/i)).toBeInTheDocument();
    });
    expect(capturedIdempKey).toBeTruthy();
  });
});
