"""The daily scraped lead import against real PostgreSQL."""

import httpx
import pytest
from sqlalchemy import select

from jawnix.config import Settings
from jawnix.models import AuditEntry, Job, Lead
from jawnix.scraped_leads import import_scraped_leads

from test_postgres_lead_databases import DATABASE_URL, stores

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="requires disposable PostgreSQL")
assert stores is not None  # fixture import

TOKEN = "scraped-leads-test-token-000000000000"


def connected() -> Settings:
    return Settings(
        _env_file=None,
        JAWNIX_SCRAPER_OPS_URL="http://scraper.test",
        JAWNIX_SCRAPER_CONTROL_TOKEN=TOKEN,
    )


def scraper(files: dict[str, str], requested: list[str] | None = None) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        name = request.url.path.removeprefix("/api/database/exports/stored/")
        if requested is not None:
            requested.append(name)
        if name not in files:
            return httpx.Response(404, json={"detail": "Export not found"})
        return httpx.Response(200, json={"filename": name, "content": files[name]})

    return httpx.MockTransport(handle)


def test_only_phones_new_to_production_join_db1(stores):
    _, factory, _ = stores
    with factory.begin() as db:
        db.add(Lead(phone="6155550101", title="Known in DB1", state="TN", source_flow="manifest"))
        db.add(Lead(phone="6155550102", title="", state="", source_flow="db2_registry", in_db1=False))
    requested: list[str] = []
    files = {
        "TN.csv": (
            "phone,title\n6155550101,Renamed\n6155550102,DB2 only\n"
            '6155550103,"Smith, Sons & Co"\n6155550103,Repeat\n1155550104,Not dialable\n'
        ),
        "OH.csv": "phone,title\n2165550105,Lake Plumbing\n",
        "TOLL-FREE.csv": "phone,title\n8005550106,Toll free\n",
    }
    with factory.begin() as db:
        result = import_scraped_leads(db, connected(), transport=scraper(files, requested))
    assert result == {"read": 6, "added": 2, "rejected": 1, "states": 2}
    assert "TOLL-FREE.csv" not in requested
    with factory() as db:
        leads = {
            lead.phone: (lead.title, lead.state, lead.in_db1, lead.source_flow)
            for lead in db.scalars(select(Lead))
        }
        assert leads["6155550101"] == ("Known in DB1", "TN", True, "manifest")
        assert leads["6155550102"] == ("", "", False, "db2_registry")
        assert leads["6155550103"][1:] == ("TN", True, "scraper:google_maps")
        assert leads["2165550105"] == ("Lake Plumbing", "OH", True, "scraper:google_maps")
        assert len(leads) == 4
        entry = db.scalar(select(AuditEntry).where(AuditEntry.action == "scraped_leads_imported"))
        assert entry.details["added"] == 2
        assert {job.kind for job in db.scalars(select(Job))} == {
            "fulfill_round_robin",
            "refresh_inventory_snapshots",
        }


def test_a_repeat_run_adds_and_records_nothing(stores):
    _, factory, _ = stores
    files = {"OH.csv": "phone,title\n2165550105,Lake Plumbing\n"}
    for expected in (1, 0):
        with factory.begin() as db:
            assert import_scraped_leads(db, connected(), transport=scraper(files))["added"] == expected
    with factory() as db:
        assert len(list(db.scalars(select(AuditEntry)))) == 1


@pytest.mark.parametrize(
    "transport,error",
    [
        (scraper({}), RuntimeError),
        (httpx.MockTransport(lambda request: httpx.Response(503)), httpx.HTTPStatusError),
    ],
)
def test_a_missing_or_failing_export_fails_the_run(stores, transport, error):
    _, factory, _ = stores
    with pytest.raises(error):
        with factory.begin() as db:
            import_scraped_leads(db, connected(), transport=transport)
    with factory() as db:
        assert db.scalar(select(Lead.id)) is None
