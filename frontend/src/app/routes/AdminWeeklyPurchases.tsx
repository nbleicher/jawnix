import type { CSSProperties } from "react";
import type { LoaderFunctionArgs } from "react-router";
import { Link, useLoaderData } from "react-router";

import { ActionLink, Button, ButtonLink } from "../../design-system/primitives/Button";
import { Cluster, Page } from "../../design-system/primitives/layout";
import { Heading, Text } from "../../design-system/primitives/typography";
import { api } from "../api";
import { routePath } from "../routePath";
import { formatCents } from "../billing/money";
import { formatDay, plural } from "../operator/format";
import type { RecordLink } from "../operator/format";
import { useDocumentTitle } from "../shell/useDocumentTitle";
import "./AdminWeeklyPurchases.css";

/**
 * Weekly purchases: seven days side by side, each listing what every
 * Customer bought that day, with the day's total and the week's running
 * total beneath it. A Customer keeps one row all week, so a row reads
 * across the days.
 *
 * Mirrors `weekly_purchases` in jawnix/weekly_purchases.py.
 */

interface Amount {
  leads: number;
  cents: number;
}

export interface PurchaseDay extends Amount {
  /** "2026-12-30", the operator's calendar day. */
  date: string;
  /** Still ahead, so it has no totals yet. */
  upcoming: boolean;
  customers: (Amount & { customer: RecordLink })[];
  runningLeads: number;
  runningCents: number;
}

export interface WeeklyPurchasesData extends Amount {
  weekStart: string;
  weekEnd: string;
  previousWeek: string;
  /** Null on this week: there is nothing after it yet. */
  nextWeek: string | null;
  days: PurchaseDay[];
}

export async function weeklyPurchasesLoader({
  request,
}: LoaderFunctionArgs): Promise<WeeklyPurchasesData> {
  const search = new URLSearchParams({
    tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
  });
  const week = new URL(request.url).searchParams.get("week");
  if (week) search.set("week", week);
  return api<WeeklyPurchasesData>(`/api/admin/weekly-purchases?${search.toString()}`);
}

/** A calendar day read as local noon, so no time zone moves it. */
function noon(day: string): string {
  return `${day}T12:00:00`;
}

function weekHref(week: string): string {
  return `/app/admin/insights/purchases?week=${week}`;
}

function Figures({ leads, cents }: Amount) {
  return (
    <span className="jx-week__figures">
      <span>{plural(leads, "lead")}</span>
      <span>{formatCents(cents)}</span>
    </span>
  );
}

/** Everyone who bought this week, one row each: the week's largest first. */
function weekCustomers(days: PurchaseDay[]): RecordLink[] {
  const week = new Map<number, { customer: RecordLink; cents: number }>();
  for (const row of days.flatMap((day) => day.customers)) {
    const cents = (week.get(row.customer.id)?.cents ?? 0) + row.cents;
    week.set(row.customer.id, { customer: row.customer, cents });
  }
  return [...week.values()]
    .sort((a, b) => b.cents - a.cents || a.customer.name.localeCompare(b.customer.name))
    .map((row) => row.customer);
}

function Day({ day, customers }: { day: PurchaseDay; customers: RecordLink[] }) {
  const date = new Date(noon(day.date));
  const weekday = date.toLocaleString("en-US", { weekday: "short" });
  // Against itself, so the year stays in the week's heading.
  const label = `${weekday} ${formatDay(noon(day.date), date)}`;
  return (
    <section className="jx-week__day" aria-label={label}>
      <h3 className="jx-week__date">{label}</h3>
      {day.customers.length ? (
        <ul className="jx-week__customers">
          {customers.map((customer) => {
            const row = day.customers.find((bought) => bought.customer.id === customer.id);
            // Holds the Customer's row open on a day they bought nothing.
            if (!row) return <li key={customer.id} aria-hidden="true" />;
            return (
              <li key={customer.id}>
                <Link to={routePath(customer.href)}>{customer.name}</Link>
                <Figures leads={row.leads} cents={row.cents} />
              </li>
            );
          })}
        </ul>
      ) : (
        <Text size="sm" tone="muted" className="jx-week__none">
          {day.upcoming ? "Upcoming" : "No purchases"}
        </Text>
      )}
      {day.upcoming ? null : (
        <dl className="jx-week__totals">
          <div>
            <dt>Day total</dt>
            <dd>
              <Figures leads={day.leads} cents={day.cents} />
            </dd>
          </div>
          <div>
            <dt>Running total</dt>
            <dd>
              <Figures leads={day.runningLeads} cents={day.runningCents} />
            </dd>
          </div>
        </dl>
      )}
    </section>
  );
}

export function AdminWeeklyPurchasesRoute() {
  const data = useLoaderData<WeeklyPurchasesData>();
  const now = new Date();
  useDocumentTitle("Weekly purchases");
  const customers = weekCustomers(data.days);
  const range = `${formatDay(noon(data.weekStart), now)} – ${formatDay(noon(data.weekEnd), now)}`;

  return (
    <Page
      title="Weekly purchases"
      width="data"
      density="data"
      description="Leads each customer bought and what they were charged, by day. Credit top-ups are not included."
      actions={<ActionLink href="/app/admin/insights">Back to Insights</ActionLink>}
    >
      <Cluster justify="space-between">
        <Heading level={2}>{range}</Heading>
        <nav aria-label="Weeks" className="jx-week__pager">
          <ButtonLink variant="secondary" href={weekHref(data.previousWeek)}>
            Previous week
          </ButtonLink>
          {data.nextWeek ? (
            <ButtonLink variant="secondary" href={weekHref(data.nextWeek)}>
              Next week
            </ButtonLink>
          ) : (
            <Button disabled>Next week</Button>
          )}
        </nav>
      </Cluster>

      <div className="jx-week">
        <div
          className="jx-week__days"
          style={{ "--jx-week-customers": Math.max(customers.length, 1) } as CSSProperties}
        >
          {data.days.map((day) => (
            <Day key={day.date} day={day} customers={customers} />
          ))}
        </div>
        <div className="jx-week__total">
          <span>Week total</span>
          <Figures leads={data.leads} cents={data.cents} />
        </div>
      </div>
    </Page>
  );
}
