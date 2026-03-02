from decimal import Decimal

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AccountType, Direction, LedgerEntry


async def write_ledger_entries(
    db: AsyncSession,
    transfer_id: str,
    entries: list[dict],
) -> list[LedgerEntry]:
    """
    Write a set of ledger entries for a transfer.
    Each entry dict: {account_type, direction, amount (str), currency}
    """
    created = []
    for e in entries:
        entry = LedgerEntry(
            transfer_id=transfer_id,
            account_type=e["account_type"],
            direction=e["direction"],
            amount=Decimal(e["amount"]),
            currency=e["currency"],
        )
        db.add(entry)
        created.append(entry)

    await db.flush()
    logger.info(f"Ledger entries written: transfer_id={transfer_id} count={len(created)}")
    return created


async def write_bank_pull_entries(
    db: AsyncSession,
    transfer_id: str,
    amount: str,
    currency: str,
) -> list[LedgerEntry]:
    """
    Standard bank pull double-entry:
      DEBIT  ORG_BANK  (funds leave org's account)
      CREDIT FBO       (funds arrive in FBO)
    """
    return await write_ledger_entries(
        db,
        transfer_id,
        [
            {"account_type": AccountType.ORG_BANK.value, "direction": Direction.DEBIT.value, "amount": amount, "currency": currency},
            {"account_type": AccountType.FBO.value, "direction": Direction.CREDIT.value, "amount": amount, "currency": currency},
        ],
    )
