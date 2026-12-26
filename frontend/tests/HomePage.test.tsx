import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { HomePage } from "@/pages/HomePage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("HomePage", () => {
  it("displays live health statuses fetched from backend endpoints", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/health/live")) {
        return new Response(JSON.stringify({ status: "ok", service: "stonecrusher-erp" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({ status: "ready", checks: { database: "ok", cache: "ok" } }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <HomePage />
      </QueryClientProvider>,
    );

    expect(screen.getByText(/System Foundation Ready/i)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getAllByText("Operational").length).toBeGreaterThanOrEqual(2);
    });
  });

  it("shows unreachable state honestly when backend is offline", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Network down"));

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <HomePage />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getAllByText("Backend unreachable").length).toBe(2);
    });
  });
});
