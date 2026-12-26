import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "@/app/AuthContext";
import { EmployeesPage } from "@/pages/EmployeesPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const DESIGNATIONS = [
  { id: "d-drv", code: "driver", name: "Driver", category: "driver", is_driver_role: true, is_system: true, is_active: true },
  { id: "d-hlp", code: "helper", name: "Helper", category: "helper", is_driver_role: false, is_system: true, is_active: true },
];

describe("EmployeesPage", () => {
  it("hides salary column for users without salary_view permission", async () => {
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
            permissions: ["employees.view", "attendance.view", "attendance.record"],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/designations/")) {
        return new Response(JSON.stringify(DESIGNATIONS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/employees/summary-counts/")) {
        return new Response(
          JSON.stringify({ total: 1, active: 1, inactive: 0, drivers: 0, helpers: 0, operators: 1, other_staff: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/employees/")) {
        return new Response(
          JSON.stringify({
            count: 1,
            next: null,
            previous: null,
            results: [
              {
                id: "e1",
                employee_code: "EMP-001",
                full_name: "Ramesh Patil",
                designation: "Operator",
                designation_ref: "d-hlp",
                designation_code: "operator",
                designation_name: "Operator",
                is_driver: false,
                department: "Ops",
                employment_type: "daily_wage",
                plant: "p1",
                plant_code: "P1",
                plant_name: "Main",
                status: "active",
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <MemoryRouter>
        <QueryClientProvider client={qc}>
          <AuthProvider>
            <EmployeesPage />
          </AuthProvider>
        </QueryClientProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Ramesh Patil")).toBeInTheDocument();
    });
    expect(screen.queryByText(/Current Rate/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add employee/i })).not.toBeInTheDocument();
  });

  it("shows conditional Driver fields only when Driver designation is selected", async () => {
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
            organization: { id: "o1", name: "Org", slug: "org", currency_code: "INR", timezone: "Asia/Kolkata" },
            plants: [{ id: "p1", code: "P1", name: "Main", city: "Pune" }],
            assignments: [],
            permissions: ["employees.view", "employees.manage", "employees.salary_view", "fleet.view"],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/designations/")) {
        return new Response(JSON.stringify(DESIGNATIONS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/employees/next-code/")) {
        return new Response(JSON.stringify({ employee_code: "EMP-0005" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/employees/summary-counts/")) {
        return new Response(
          JSON.stringify({ total: 0, active: 0, inactive: 0, drivers: 0, helpers: 0, operators: 0, other_staff: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ count: 0, next: null, previous: null, results: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <MemoryRouter initialEntries={["/employees?new=1&preset=driver"]}>
        <QueryClientProvider client={qc}>
          <AuthProvider>
            <EmployeesPage />
          </AuthProvider>
        </QueryClientProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("driver-fields-section")).toBeInTheDocument();
    });
    expect(screen.getByLabelText(/Driving licence number/i)).toBeInTheDocument();

    // Switching designation to Helper hides conditional Driver fields
    fireEvent.click(screen.getByLabelText(/Designation \*/i));
    await waitFor(() => {
      expect(screen.getByRole("option", { name: /Helper/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("option", { name: /Helper/i }));
    await waitFor(() => {
      expect(screen.queryByTestId("driver-fields-section")).not.toBeInTheDocument();
    });
  });
});
