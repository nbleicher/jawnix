"""Screenshots a Customer attaches to a delivered batch.

A Customer shows the operator what their own tools found in a batch's files,
such as how many duplicate numbers each file had. Only PNG, JPEG, and WebP
images are kept, recognized by their bytes rather than their names, and the
operator reads them on the batch page.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import BinaryIO

from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .activity import record_activity
from .config import Settings
from .jobs import enqueue_job
from .models import BatchScreenshot, LeadRequest, RequestStatus
from .schemas import CustomerBatchScreenshot

MAX_SCREENSHOT_BYTES = 10 * 1024 * 1024
MAX_SCREENSHOTS_PER_BATCH = 10
#: Tells the operator on Telegram. Not tied to the batch's request_id, so a
#: queued or failed notice never reads as batch work on the batch page.
SCREENSHOT_NOTICE_JOB = "notify_batch_screenshot"
_CHUNK_BYTES = 1024 * 1024


class ScreenshotRefused(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class _TooLarge(Exception):
    pass


def _image_type(head: bytes) -> tuple[str, str] | None:
    """The content type and extension the leading bytes prove, if any."""

    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def _store(stream: BinaryIO, path: Path) -> int:
    written = 0
    try:
        with path.open("xb") as target:
            while chunk := stream.read(_CHUNK_BYTES):
                written += len(chunk)
                if written > MAX_SCREENSHOT_BYTES:
                    raise _TooLarge
                target.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return written


def attach_screenshot(
    db: Session,
    item: LeadRequest,
    *,
    stream: BinaryIO,
    filename: str | None,
    actor_id: uuid.UUID,
    settings: Settings,
) -> BatchScreenshot:
    """Keep one image against a delivered batch, record who attached it, and
    queue the operator's Telegram notice.

    The caller holds the batch row for update, so the per-batch limit holds
    under concurrent uploads.
    """

    if item.status != RequestStatus.delivered.value:
        raise ScreenshotRefused(409, "Attach a screenshot once the batch is delivered.")
    count = db.scalar(
        select(func.count(BatchScreenshot.id)).where(BatchScreenshot.request_id == item.id)
    )
    if (count or 0) >= MAX_SCREENSHOTS_PER_BATCH:
        raise ScreenshotRefused(
            409, f"A batch holds up to {MAX_SCREENSHOTS_PER_BATCH} screenshots."
        )
    kind = _image_type(stream.read(12))
    stream.seek(0)
    if kind is None:
        raise ScreenshotRefused(422, "Attach a PNG, JPEG, or WebP image.")
    content_type, extension = kind

    shot = BatchScreenshot(
        id=uuid.uuid4(),
        request_id=item.id,
        uploaded_by=str(actor_id),
        filename=(Path(filename).name if filename else "")[:255] or f"screenshot.{extension}",
        content_type=content_type,
        byte_count=0,
        storage_path="",
    )
    directory = Path(settings.batch_dir) / "screenshots"
    path = directory / f"{shot.id}.{extension}"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        shot.byte_count = _store(stream, path)
    except _TooLarge:
        raise ScreenshotRefused(413, "Screenshots must be 10 MB or smaller.") from None
    except OSError as exc:
        raise ScreenshotRefused(503, "The screenshot could not be stored.") from exc
    shot.storage_path = str(path)
    db.add(shot)
    record_activity(
        db,
        action="batch_screenshot_attached",
        target_type="batch_request",
        target_id=item.id,
        actor_id=actor_id,
        reason="Customer attached a screenshot to the batch.",
        details={
            "requestId": str(item.id),
            "screenshotId": str(shot.id),
            "filename": shot.filename,
            "byteCount": shot.byte_count,
        },
    )
    enqueue_job(db, SCREENSHOT_NOTICE_JOB, payload={"screenshot_id": str(shot.id)})
    return shot


def batch_screenshots(db: Session, item: LeadRequest) -> list[BatchScreenshot]:
    return list(
        db.scalars(
            select(BatchScreenshot)
            .where(BatchScreenshot.request_id == item.id)
            .order_by(BatchScreenshot.created_at, BatchScreenshot.id)
        )
    )


def customer_screenshots(db: Session, item: LeadRequest) -> list[CustomerBatchScreenshot]:
    return [
        CustomerBatchScreenshot(
            id=shot.id,
            filename=shot.filename,
            uploaded_at=shot.created_at,
            href=f"/api/me/batch-requests/{item.id}/screenshots/{shot.id}",
        )
        for shot in batch_screenshots(db, item)
    ]


def operator_screenshots(db: Session, item: LeadRequest) -> list[dict[str, object]]:
    return [
        {
            "id": str(shot.id),
            "filename": shot.filename,
            "uploadedAt": shot.created_at,
            "href": f"/api/admin/requests/{item.id}/screenshots/{shot.id}",
        }
        for shot in batch_screenshots(db, item)
    ]


def find_screenshot(
    db: Session, item: LeadRequest, screenshot_id: uuid.UUID
) -> BatchScreenshot | None:
    return db.scalar(
        select(BatchScreenshot).where(
            BatchScreenshot.id == screenshot_id,
            BatchScreenshot.request_id == item.id,
        )
    )


def screenshot_response(shot: BatchScreenshot) -> FileResponse | None:
    """The image, shown inline and never sniffed as anything else; None when
    its file is gone."""

    path = Path(shot.storage_path)
    if not path.is_file():
        return None
    return FileResponse(
        path,
        media_type=shot.content_type,
        filename=shot.filename,
        content_disposition_type="inline",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )
