import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Invoice, InvoiceStatus, Transfer, TransferStatus, TransferStep
from app.services.bank_service import get_bank_client
from app.services.event_service import append_event
from app.services.ledger_service import write_bank_pull_entries
from app.integrations.bank.base import InitiatePullParams


def _generate_idempotency_key(invoice_id: str, step: str) -> str:
    return hashlib.sha256(f"{invoice_id}:{step}".encode()).hexdigest()


async def initiate_bank_pull(
    db: AsyncSession,
    *,
    invoice_id: str,
    org_id: str,
    amount: str,
    currency: str,
    bank_account_id: str,
) -> Transfer:
    idempotency_key = _generate_idempotency_key(invoice_id, "BANK_PULL")

    # Idempotency check
    result = await db.execute(
        select(Transfer).where(Transfer.idempotency_key == idempotency_key)
    )
    existing = result.scalar_one_or_none()
    if existing:
        logger.info(f"Transfer already exists — returning existing: id={existing.id}")
        return existing

    # Verify bank account belongs to org
    from app.db.models import BankAccount
    ba_result = await db.execute(
        select(BankAccount).where(
            BankAccount.id == bank_account_id,
            BankAccount.org_id == org_id,
        )
    )
    bank_account = ba_result.scalar_one_or_none()
    if not bank_account:
        raise ValueError("Bank account not found or does not belong to org")

    # Create Transfer in INITIATED state
    transfer = Transfer(
        invoice_id=invoice_id,
        org_id=org_id,
        amount=Decimal(amount),
        currency=currency,
        step=TransferStep.BANK_PULL.value,
        status=TransferStatus.INITIATED.value,
        idempotency_key=idempotency_key,
    )
    db.add(transfer)
    await db.flush()
    logger.info(f"Transfer created: id={transfer.id}")

    await append_event(
        db,
        type="bank_pull.initiated",
        transfer_id=transfer.id,
        invoice_id=invoice_id,
        payload={"amount": amount, "currency": currency, "bank_account_id": bank_account_id},
    )

    try:
        bank_client = get_bank_client()
        result_pull = await bank_client.initiate_pull(
            InitiatePullParams(
                amount=amount,
                currency=currency,
                org_bank_account_id=bank_account_id,
                external_account_id=bank_account.external_id or bank_account_id,
                idempotency_key=idempotency_key,
                description=f"Invoice {invoice_id}",
            )
        )

        transfer.status = (
            TransferStatus.SETTLED.value
            if result_pull.status == "SETTLED"
            else TransferStatus.PROCESSING.value
        )
        transfer.external_ref = result_pull.external_ref
        if result_pull.status == "SETTLED":
            transfer.settled_at = datetime.now(timezone.utc)

        await write_bank_pull_entries(db, transfer.id, amount, currency)

        # Update invoice to PROCESSING
        inv_result = await db.execute(select(Invoice).where(Invoice.id == invoice_id))
        invoice = inv_result.scalar_one()
        invoice.status = InvoiceStatus.PROCESSING.value

        await append_event(
            db,
            type="bank_pull.processing",
            transfer_id=transfer.id,
            invoice_id=invoice_id,
            payload={"external_ref": result_pull.external_ref, "status": result_pull.status},
        )

        await db.commit()
        logger.info(f"Bank pull processing: transfer_id={transfer.id} external_ref={result_pull.external_ref}")
        return transfer

    except Exception as err:
        transfer.status = TransferStatus.FAILED.value

        inv_result = await db.execute(select(Invoice).where(Invoice.id == invoice_id))
        invoice = inv_result.scalar_one()
        invoice.status = InvoiceStatus.FAILED.value

        await append_event(
            db,
            type="bank_pull.failed",
            transfer_id=transfer.id,
            invoice_id=invoice_id,
            payload={"error": str(err)},
        )

        await db.commit()
        raise


async def settle_bank_pull(
    db: AsyncSession,
    external_ref: str,
    webhook_payload: dict[str, Any],
) -> Transfer | None:
    result = await db.execute(
        select(Transfer).where(
            Transfer.external_ref == external_ref,
            Transfer.step == TransferStep.BANK_PULL.value,
        )
    )
    transfer = result.scalar_one_or_none()

    if not transfer:
        logger.warning(f"Webhook received for unknown externalRef: {external_ref}")
        return None

    if transfer.status == TransferStatus.SETTLED.value:
        logger.info(f"Transfer already settled — ignoring duplicate webhook: id={transfer.id}")
        return transfer

    transfer.status = TransferStatus.SETTLED.value
    transfer.settled_at = datetime.now(timezone.utc)

    inv_result = await db.execute(select(Invoice).where(Invoice.id == transfer.invoice_id))
    invoice = inv_result.scalar_one()
    invoice.status = InvoiceStatus.SETTLED.value

    await append_event(
        db,
        type="bank_pull.settled",
        transfer_id=transfer.id,
        invoice_id=transfer.invoice_id,
        payload={"external_ref": external_ref, "webhook_payload": webhook_payload},
    )

    await db.commit()
    logger.info(f"Bank pull settled via webhook: transfer_id={transfer.id}")

    # TODO: Trigger Step 2 (FBO → BVNK) here
    return transfer


async def get_transfer(db: AsyncSession, transfer_id: str, org_id: str) -> Transfer | None:
    result = await db.execute(
        select(Transfer)
        .where(Transfer.id == transfer_id, Transfer.org_id == org_id)
        .options(
            selectinload(Transfer.ledger_entries),
            selectinload(Transfer.events),
            selectinload(Transfer.invoice),
        )
    )
    return result.scalar_one_or_none()
