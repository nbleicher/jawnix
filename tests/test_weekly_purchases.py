"""Weekly purchases: each Customer's charged Batches by day.

Seam: seeded Batch Requests and ledger entries in; ``weekly_purchases`` and
``GET /api/admin/weekly-purchases`` out.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from jawnix.api import app
from jawnix.auth import Principal, require_admin, require_principal
from jawnix.config import get_settings
from jawnix.database import get_db
from jawnix.models import Agent, CreditLedgerEntry, CustomerProfile, LeadRequest
from jawnix.weekly_purchases import weekly_purchases


CENTRAL = ZoneInfo("America/Chicago")
# Wednesday of the week of Dec 27 – Jan 2.
NOW = datetime(2026, 12, 30, 18, 0, tzinfo=timezone.utc)


def customer(session, name: str) -> Agent:
    item = Agent(slug=name.lower().replace(" ", "-"), name=name)
    session.add(item)
    session.flush()
    return item


def purchase(
    session,
    owner: Agent,
    leads: int,
    cents: int,
    charged_at: datetime,
    status: str = "delivered",
) -> None:
    user_id = uuid.uuid4()
    session.add(
        CustomerProfile(
            user_id=user_id,
            email=f"{user_id}@example.com",
            licensed_states=["TX"],
            agent=owner,
        )
    )
    session.flush()
    request = LeadRequest(
        user_id=user_id,
        agent=owner,
        lead_count=leads,
        states_snapshot=["TX"],
        state_mode="all_saved",
        delivery_email="ops@example.com",
        status=status,
        created_at=charged_at,
    )
    session.add(request)
    session.flush()
    session.add(
        CreditLedgerEntry(
            customer_id=owner.id,
            kind="batch_charge",
            amount_cents=-cents,
            reason="Fixture",
            actor_user_id="system:test",
            batch_request_id=request.id,
            created_at=charged_at,
        )
    )
    session.flush()


def read(session, **kwargs):
    return weekly_purchases(session, zone=CENTRAL, now=NOW, **kwargs)


def test_the_week_runs_sunday_to_saturday_and_marks_the_days_ahead(session):
    week = read(session)

    assert (week["weekStart"], week["weekEnd"]) == ("2026-12-27", "2027-01-02")
    assert [day["date"] for day in week["days"]] == [
        "2026-12-27",
        "2026-12-28",
        "2026-12-29",
        "2026-12-30",
        "2026-12-31",
        "2027-01-01",
        "2027-01-02",
    ]
    assert [day["upcoming"] for day in week["days"]] == [False] * 4 + [True] * 3
    assert (week["leads"], week["cents"]) == (0, 0)


def test_a_customers_day_is_one_line_and_totals_run_through_the_week(session):
    harbor = customer(session, "Harbor Insurance")
    atlas = customer(session, "Atlas Group")
    monday = datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)
    purchase(session, harbor, 10_000, 1_500, monday)
    purchase(session, harbor, 20_000, 3_000, monday + timedelta(hours=2))
    purchase(session, atlas, 10_000, 5_000, monday)
    purchase(session, atlas, 10_000, 5_000, monday + timedelta(days=2))

    week = read(session)
    sunday, monday_row, tuesday, wednesday = week["days"][:4]

    assert sunday["customers"] == []
    assert [
        (row["customer"]["name"], row["leads"], row["cents"])
        for row in monday_row["customers"]
    ] == [("Atlas Group", 10_000, 5_000), ("Harbor Insurance", 30_000, 4_500)]
    assert monday_row["customers"][0]["customer"]["href"] == (
        f"/app/admin/customers/{atlas.id}"
    )
    assert (monday_row["leads"], monday_row["cents"]) == (40_000, 9_500)
    assert (tuesday["leads"], tuesday["cents"]) == (0, 0)
    assert (tuesday["runningLeads"], tuesday["runningCents"]) == (40_000, 9_500)
    assert (wednesday["runningLeads"], wednesday["runningCents"]) == (50_000, 14_500)
    assert (week["leads"], week["cents"]) == (50_000, 14_500)


def test_days_follow_the_operators_time_zone(session):
    harbor = customer(session, "Harbor Insurance")
    # 11:30 pm Saturday and 12:30 am Sunday in Chicago.
    purchase(session, harbor, 1_000, 150, datetime(2026, 12, 27, 5, 30, tzinfo=timezone.utc))
    purchase(session, harbor, 2_000, 300, datetime(2026, 12, 27, 6, 30, tzinfo=timezone.utc))

    this_week = read(session)
    last_week = read(session, week=date(2026, 12, 20))

    assert this_week["days"][0]["leads"] == 2_000
    assert this_week["leads"] == 2_000
    assert last_week["days"][6]["leads"] == 1_000


def test_only_charged_batches_that_were_not_canceled_count(session):
    harbor = customer(session, "Harbor Insurance")
    monday = datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)
    purchase(session, harbor, 10_000, 1_500, monday, status="canceled")
    # The email bounced; the Customer was still charged.
    purchase(session, harbor, 20_000, 3_000, monday, status="failed")
    session.add(
        CreditLedgerEntry(
            customer_id=harbor.id,
            kind="purchase",
            amount_cents=50_000,
            actor_user_id="system:test",
            created_at=monday,
        )
    )
    session.flush()

    week = read(session)

    assert (week["leads"], week["cents"]) == (20_000, 3_000)


def test_weeks_step_back_without_end_and_forward_to_this_week(session):
    this_week = read(session)
    # Any day of a week names it.
    earlier = read(session, week=date(2026, 12, 23))
    ahead = read(session, week=date(2027, 3, 1))

    assert (this_week["previousWeek"], this_week["nextWeek"]) == ("2026-12-20", None)
    assert earlier["weekStart"] == "2026-12-20"
    assert (earlier["previousWeek"], earlier["nextWeek"]) == ("2026-12-13", "2026-12-27")
    assert not any(day["upcoming"] for day in earlier["days"])
    assert ahead["weekStart"] == "2026-12-27"


def test_a_week_with_a_clock_change_keeps_its_day_boundaries(session):
    harbor = customer(session, "Harbor Insurance")
    # 11:30 pm on Saturday Nov 7, the week clocks fell back in Chicago.
    purchase(session, harbor, 1_000, 150, datetime(2026, 11, 8, 5, 30, tzinfo=timezone.utc))

    week = read(session, week=date(2026, 11, 1))

    assert week["days"][6]["leads"] == 1_000


def test_the_endpoint_is_for_administrators_and_checks_its_inputs(session, settings):
    harbor = customer(session, "Harbor Insurance")
    purchase(session, harbor, 10_000, 5_000, datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc))
    session.commit()
    path = "/api/admin/weekly-purchases"

    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app)
        app.dependency_overrides[require_admin] = lambda: Principal(
            user_id=uuid.uuid4(),
            email="admin@example.com",
            role="admin",
            audience="admin",
            assurance="aal2",
            csrf="t",
        )
        response = client.get(path, params={"week": "2026-12-15", "tz": "America/Chicago"})
        unknown = client.get(path, params={"tz": "Mars/Olympus"})
        ancient = client.get(path, params={"week": "0001-01-01"})

        del app.dependency_overrides[require_admin]
        app.dependency_overrides[require_principal] = lambda: Principal(
            user_id=uuid.uuid4(),
            email="customer@example.com",
            role="customer",
            audience="customer",
            csrf="t",
        )
        refused = client.get(path)
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200, response.text
    assert response.json()["weekStart"] == "2026-12-13"
    assert response.json()["cents"] == 5_000
    assert unknown.status_code == 422
    assert ancient.status_code == 422
    assert refused.status_code == 403
