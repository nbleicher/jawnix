"""Weekly purchases: what each Customer bought, day by day.

One Sunday-to-Saturday week. A purchase is a charged Batch: the leads it
holds and the Batch Charge it wrote to the Credit Ledger, on the day of the
charge. A canceled Batch was refunded, so it is not a purchase; a Batch whose
notification failed was still charged, so it is. Credit top-ups are on
Insights, not here.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CreditLedgerEntry, Customer, LeadRequest, RequestStatus


WEEK_DAYS = 7


def _week_start(day: date) -> date:
    """The Sunday on or before ``day``."""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def _midnight(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=zone).astimezone(timezone.utc)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def weekly_purchases(
    db: Session,
    *,
    zone: ZoneInfo,
    week: date | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """The week holding ``week`` (this week by default), in ``zone``'s days.

    A date after this week reads as this week: nothing is bought there yet.
    """
    today = _utc(now or datetime.now(timezone.utc)).astimezone(zone).date()
    current = _week_start(today)
    start = min(_week_start(week), current) if week else current
    dates = [start + timedelta(days=offset) for offset in range(WEEK_DAYS)]

    bought: dict[date, dict[int, dict[str, object]]] = {day: {} for day in dates}
    for customer_id, name, leads, amount, charged_at in db.execute(
        select(
            Customer.id,
            Customer.name,
            LeadRequest.lead_count,
            CreditLedgerEntry.amount_cents,
            CreditLedgerEntry.created_at,
        )
        .join(LeadRequest, LeadRequest.id == CreditLedgerEntry.batch_request_id)
        .join(Customer, Customer.id == CreditLedgerEntry.customer_id)
        .where(
            CreditLedgerEntry.kind == "batch_charge",
            CreditLedgerEntry.created_at >= _midnight(start, zone),
            CreditLedgerEntry.created_at
            < _midnight(start + timedelta(days=WEEK_DAYS), zone),
            LeadRequest.status != RequestStatus.canceled.value,
        )
    ):
        row = bought[_utc(charged_at).astimezone(zone).date()].setdefault(
            customer_id,
            {
                "customer": {
                    "id": customer_id,
                    "name": name,
                    "href": f"/app/admin/customers/{customer_id}",
                },
                "leads": 0,
                "cents": 0,
            },
        )
        row["leads"] += int(leads)
        # Batch Charges are negative ledger entries.
        row["cents"] -= int(amount)

    days = []
    running_leads = running_cents = 0
    for day in dates:
        customers = sorted(
            bought[day].values(),
            key=lambda row: (-row["cents"], str(row["customer"]["name"]).casefold()),
        )
        leads = sum(row["leads"] for row in customers)
        cents = sum(row["cents"] for row in customers)
        running_leads += leads
        running_cents += cents
        days.append(
            {
                "date": day.isoformat(),
                "upcoming": day > today,
                "customers": customers,
                "leads": leads,
                "cents": cents,
                "runningLeads": running_leads,
                "runningCents": running_cents,
            }
        )

    return {
        "weekStart": start.isoformat(),
        "weekEnd": dates[-1].isoformat(),
        "previousWeek": (start - timedelta(days=WEEK_DAYS)).isoformat(),
        "nextWeek": (
            (start + timedelta(days=WEEK_DAYS)).isoformat()
            if start < current
            else None
        ),
        "days": days,
        "leads": running_leads,
        "cents": running_cents,
    }
