import { render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AdminWeeklyPurchasesRoute, weeklyPurchasesLoader } from "./AdminWeeklyPurchases";
import type { WeeklyPurchasesData } from "./AdminWeeklyPurchases";

function week(overrides: Partial<WeeklyPurchasesData> = {}): WeeklyPurchasesData {
  const quiet = { customers: [], leads: 0, cents: 0 };
  const before = { ...quiet, upcoming: false, runningLeads: 0, runningCents: 0 };
  const after = { ...quiet, upcoming: true, runningLeads: 35_000, runningCents: 17_500 };
  return {
    weekStart: "2026-12-27",
    weekEnd: "2027-01-02",
    previousWeek: "2026-12-20",
    nextWeek: null,
    days: [
      { ...before, date: "2026-12-27" },
      {
        date: "2026-12-28",
        upcoming: false,
        customers: [
          { customer: { id: 1, name: "Harbor Insurance", href: "/app/admin/customers/1" }, leads: 20_000, cents: 10_000 },
          { customer: { id: 2, name: "Agent 1", href: "/app/admin/customers/2" }, leads: 5_000, cents: 2_500 },
        ],
        leads: 25_000,
        cents: 12_500,
        runningLeads: 25_000,
        runningCents: 12_500,
      },
      { ...before, date: "2026-12-29", runningLeads: 25_000, runningCents: 12_500 },
      {
        date: "2026-12-30",
        upcoming: false,
        customers: [
          { customer: { id: 2, name: "Agent 1", href: "/app/admin/customers/2" }, leads: 10_000, cents: 5_000 },
        ],
        leads: 10_000,
        cents: 5_000,
        runningLeads: 35_000,
        runningCents: 17_500,
      },
      { ...after, date: "2026-12-31" },
      { ...after, date: "2027-01-01" },
      { ...after, date: "2027-01-02" },
    ],
    leads: 35_000,
    cents: 17_500,
    ...overrides,
  };
}

function renderRoute(data: WeeklyPurchasesData) {
  const router = createMemoryRouter(
    [{ id: "week", path: "/admin/insights/purchases", loader: () => data, element: <AdminWeeklyPurchasesRoute /> }],
    { initialEntries: ["/admin/insights/purchases"], hydrationData: { loaderData: { week: data } } },
  );
  render(<RouterProvider router={router} />);
}

describe("Weekly purchases", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists each customer's leads and dollars under all seven days", () => {
    renderRoute(week());

    const days = screen.getAllByRole("region");
    expect(days).toHaveLength(7);
    expect(days.map((day) => day.getAttribute("aria-label")?.slice(0, 3))).toEqual([
      "Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat",
    ]);
    const wednesday = within(screen.getByRole("region", { name: /^Wed Dec 30/ }));
    const row = wednesday.getByRole("listitem");
    expect(row).toHaveTextContent("Agent 1");
    expect(row).toHaveTextContent("10,000 leads");
    expect(row).toHaveTextContent("$50.00");
    expect(within(row).getByRole("link", { name: "Agent 1" })).toHaveAttribute("href", "/admin/customers/2");
  });

  it("totals each day, the week so far, and the whole week", () => {
    renderRoute(week());

    const wednesday = screen.getByRole("region", { name: /^Wed Dec 30/ });
    expect(wednesday).toHaveTextContent("Day total10,000 leads$50.00");
    expect(wednesday).toHaveTextContent("Running total35,000 leads$175.00");
    expect(screen.getByText("Week total").parentElement).toHaveTextContent("Week total35,000 leads$175.00");
  });

  it("keeps each customer on one row all week, the week's largest first", () => {
    const data = week();
    // Bought only on Wednesday, and less than either of Monday's customers.
    data.days[3]!.customers.push({
      customer: { id: 3, name: "Cedar Point", href: "/app/admin/customers/3" },
      leads: 1_000,
      cents: 500,
    });
    renderRoute(data);

    const rows = (name: RegExp) =>
      within(screen.getByRole("region", { name }))
        .getAllByRole("listitem", { hidden: true })
        .map((item) => item.querySelector("a")?.textContent ?? "");
    expect(rows(/^Mon Dec 28/)).toEqual(["Harbor Insurance", "Agent 1", ""]);
    expect(rows(/^Wed Dec 30/)).toEqual(["", "Agent 1", "Cedar Point"]);
  });

  it("tells a day without purchases from a day still ahead", () => {
    renderRoute(week());

    const tuesday = screen.getByRole("region", { name: /^Tue Dec 29/ });
    expect(tuesday).toHaveTextContent("No purchases");
    expect(tuesday).toHaveTextContent("Running total25,000 leads$125.00");
    const thursday = screen.getByRole("region", { name: /^Thu Dec 31/ });
    expect(thursday).toHaveTextContent("Upcoming");
    expect(thursday).not.toHaveTextContent("total");
  });

  it("moves a week at a time, and stops at this week", () => {
    renderRoute(week());

    const weeks = within(screen.getByRole("navigation", { name: "Weeks" }));
    expect(weeks.getByRole("link", { name: "Previous week" })).toHaveAttribute(
      "href",
      "/app/admin/insights/purchases?week=2026-12-20",
    );
    expect(weeks.getByRole("button", { name: "Next week" })).toBeDisabled();
  });

  it("offers the next week from a past one", () => {
    renderRoute(week({ nextWeek: "2027-01-03" }));

    expect(screen.getByRole("link", { name: "Next week" })).toHaveAttribute(
      "href",
      "/app/admin/insights/purchases?week=2027-01-03",
    );
  });

  it("asks for the week in the address, in the operator's time zone", async () => {
    const fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(week()), { status: 200, headers: { "Content-Type": "application/json" } }),
    );
    vi.stubGlobal("fetch", fetch);

    await weeklyPurchasesLoader({
      request: new Request("http://localhost/app/admin/insights/purchases?week=2026-12-20"),
      params: {},
      context: {},
    } as unknown as Parameters<typeof weeklyPurchasesLoader>[0]);

    const asked = new URL(String(fetch.mock.calls[0]![0]), "http://localhost");
    expect(asked.pathname).toBe("/api/admin/weekly-purchases");
    expect(asked.searchParams.get("week")).toBe("2026-12-20");
    expect(asked.searchParams.get("tz")).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
  });
});
