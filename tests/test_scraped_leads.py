"""When the daily scraped lead import is queued, and how the worker runs it."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from jawnix.config import Settings
from jawnix.database import Base
from jawnix.jobs import job_lane
from jawnix.models import Job
from jawnix.scraped_leads import IMPORT_SCRAPED_LEADS_JOB
from jawnix.worker import process_job
from jawnix_data.scheduler import enqueue_daily_scraped_leads

DUE = datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'scraped-leads.db'}")
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def configured(url: str) -> Settings:
    return Settings(_env_file=None, JAWNIX_NIGHTLY_REVIEW_HOUR_UTC=9, JAWNIX_SCRAPER_OPS_URL=url)


def test_scheduler_queues_one_import_per_day(factory, monkeypatch):
    monkeypatch.setattr("jawnix_data.scheduler.SessionLocal", factory)
    settings = configured("http://scraper.test")
    marker = None
    counts = []
    for now in (DUE - timedelta(minutes=1), DUE, DUE + timedelta(hours=1), DUE + timedelta(days=1)):
        marker = enqueue_daily_scraped_leads(settings, now=now, last_enqueued=marker)
        with factory() as db:
            counts.append(len(list(db.scalars(select(Job).where(Job.kind == IMPORT_SCRAPED_LEADS_JOB)))))
    assert counts == [0, 1, 1, 2]


def test_nothing_is_queued_without_a_scraper(factory, monkeypatch):
    monkeypatch.setattr("jawnix_data.scheduler.SessionLocal", factory)
    assert enqueue_daily_scraped_leads(configured(""), now=DUE, last_enqueued=None) is None
    with factory() as db:
        assert db.scalar(select(Job.id)) is None


@pytest.mark.parametrize("attempts,expected", [(1, "queued"), (3, "failed")])
def test_a_failed_import_retries_then_shows_as_failed(factory, monkeypatch, attempts, expected):
    monkeypatch.setattr("jawnix.worker.SessionLocal", factory)
    monkeypatch.setattr("jawnix.worker.get_settings", lambda: configured("http://scraper.test"))

    def unreachable(session, settings):
        raise RuntimeError("scraper unreachable")

    monkeypatch.setattr("jawnix.worker.import_scraped_leads", unreachable)
    with factory.begin() as db:
        job = Job(kind=IMPORT_SCRAPED_LEADS_JOB, payload={}, status="running", attempts=attempts)
        db.add(job)
        db.flush()
        job_id = job.id
    process_job(job_id)
    with factory() as db:
        job = db.get(Job, job_id)
        assert (job.status, job.last_error) == (expected, "scraper unreachable")


def test_the_import_runs_on_the_imports_worker():
    assert job_lane(IMPORT_SCRAPED_LEADS_JOB) == "imports"
