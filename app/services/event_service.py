from typing import Any

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Event


async def append_event(
    db: AsyncSession,
    *,
    type: str,
    payload: Any,
    transfer_id: str | None = None,
    invoice_id: str | None = None,
) -> Event:
    event = Event(
        type=type,
        payload=payload,
        transfer_id=transfer_id,
        invoice_id=invoice_id,
    )
    db.add(event)
    await db.flush()  # get generated id; caller commits
    logger.info(f"Event appended: id={event.id} type={event.type}")
    return event
