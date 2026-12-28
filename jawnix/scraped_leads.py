"""Daily import: scraped leads that production does not have yet join DB1."""
from __future__ import annotations

import csv
import io
import logging
import re

import httpx
from sqlalchemy.orm import Session

from .activity import record_activity
from .config import Settings
from .inventory_snapshots import enqueue_inventory_refresh
from .jobs import enqueue_job
from .states import US_STATES, normalize_phone

log = logging.getLogger("jawnix.scraped-leads")

IMPORT_SCRAPED_LEADS_JOB = "import_scraped_leads"
SOURCE_FLOW = "scraper:google_maps"
_DIALABLE = re.compile(r"[2-9]\d{2}[2-9]\d{6}")


def _fetch_exports(
    settings: Settings, transport: httpx.BaseTransport | None = None
) -> dict[str, str]:
    """The Scraper's daily by-state files, keyed by state.

    It also writes files for toll-free, Canadian, and unknown area codes. Those
    are not US states, so they are never requested.
    """
    exports = {}
    with httpx.Client(
        base_url=settings.scraper_ops_url.rstrip("/"),
        headers={"Authorization": f"Bearer {settings.scraper_control_token}"},
        timeout=settings.scraper_ops_timeout_seconds,
        transport=transport,
    ) as client:
        for state in sorted(US_STATES):
            response = client.get(f"/api/database/exports/stored/{state}.csv")
            if response.status_code == 404:
                continue
            response.raise_for_status()
            exports[state] = response.json()["content"]
    if not exports:
        raise RuntimeError("The Scraper returned no lead export files.")
    return exports


def import_scraped_leads(
    session: Session,
    settings: Settings,
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """Add phones production has never seen to DB1.

    Every run reads the full export, so a missed day is caught up by the next.
    A phone already in Lead Inventory is left alone, including one that is only
    in DB2 or DB3.
    """
    exports = _fetch_exports(settings, transport)
    read = rejected = 0
    driver = session.connection().connection.driver_connection
    with driver.cursor() as cursor:
        cursor.execute(
            "CREATE TEMP TABLE scraped_lead_stage "
            "(phone varchar(10), title text, state varchar(2)) ON COMMIT DROP"
        )
        with cursor.copy("COPY scraped_lead_stage FROM STDIN") as copy:
            for state, content in exports.items():
                for row in csv.DictReader(io.StringIO(content)):
                    read += 1
                    phone = normalize_phone(row["phone"])
                    if phone is None or not _DIALABLE.fullmatch(phone):
                        rejected += 1
                        continue
                    copy.write_row((phone, (row["title"] or "").replace("\0", ""), state))
        cursor.execute(
            """
            INSERT INTO lead_inventory
                (phone, title, state, first_seen_at, source_flow, legacy_title,
                 legacy_state, suppressed, suppression_reason, in_db1)
            SELECT DISTINCT ON (stage.phone)
                stage.phone, stage.title, stage.state, now(), %s, '', '', false, '', true
            FROM scraped_lead_stage AS stage
            WHERE NOT EXISTS (
                SELECT 1 FROM lead_inventory WHERE lead_inventory.phone = stage.phone
            )
            ORDER BY stage.phone
            ON CONFLICT (phone) DO NOTHING
            """,
            (SOURCE_FLOW,),
        )
        added = cursor.rowcount
    result = {"read": read, "added": added, "rejected": rejected, "states": len(exports)}
    if added:
        record_activity(
            session,
            action="scraped_leads_imported",
            target_type="lead_inventory",
            target_id="db1",
            actor_id="system:scraped-leads",
            reason="Daily import of scraped leads missing from production",
            details=result,
        )
        enqueue_job(session, "fulfill_round_robin")
        enqueue_inventory_refresh(session, reason="scraped_leads")
    log.info("Scraped lead import: %s", result)
    return result
