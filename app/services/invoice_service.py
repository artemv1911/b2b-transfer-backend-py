from datetime import datetime
from decimal import Decimal
from typing import Any

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Invoice, InvoiceStatus, Transfer


async def create_invoice(
    db: AsyncSession,
    *,
    org_id: str,
    bank_account_id: str | None,
    external_ref: str | None,
    amount: str,
    currency: str,
    recipient_name: str,
    recipient_bank_details: Any,
    due_date: datetime | None,
    raw_payload: Any,
) -> Invoice:
    # Idempotency: same org + externalRef → return existing
    if external_ref:
        result = await db.execute(
            select(Invoice)
            .where(Invoice.org_id == org_id, Invoice.external_ref == external_ref)
            .options(selectinload(Invoice.transfers))
        )
        existing = result.scalar_one_or_none()
        if existing:
            logger.info(f"Invoice already exists — returning existing: id={existing.id}")
            return existing

    invoice = Invoice(
        org_id=org_id,
        bank_account_id=bank_account_id,
        external_ref=external_ref,
        amount=Decimal(amount),
        currency=currency,
        recipient_name=recipient_name,
        recipient_bank_details=recipient_bank_details,
        due_date=due_date,
        raw_payload=raw_payload,
        status=InvoiceStatus.PENDING.value,
    )
    db.add(invoice)
    await db.flush()
    logger.info(f"Invoice created: id={invoice.id}")
    return invoice


async def get_invoice(db: AsyncSession, invoice_id: str, org_id: str) -> Invoice | None:
    result = await db.execute(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.org_id == org_id)
        .options(
            selectinload(Invoice.transfers).selectinload(Transfer.ledger_entries),
            selectinload(Invoice.transfers).selectinload(Transfer.events),
        )
    )
    return result.scalar_one_or_none()
