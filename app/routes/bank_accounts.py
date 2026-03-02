from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.db.models import BankAccount, Organization
from app.middleware.auth import get_current_org

router = APIRouter()


class LinkBankAccountRequest(BaseModel):
    account_number: str
    routing_number: str
    currency: str = "USD"
    external_id: Optional[str] = None


class BankAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    org_id: str
    external_id: Optional[str]
    account_number: str
    routing_number: str
    currency: str
    status: str
    created_at: datetime
    updated_at: datetime


@router.post("/", response_model=BankAccountResponse, status_code=201)
async def link_bank_account(
    body: LinkBankAccountRequest,
    db: AsyncSession = Depends(get_db),
    org: Organization = Depends(get_current_org),
) -> BankAccountResponse:
    if len(body.account_number) < 4:
        raise HTTPException(status_code=400, detail="account_number must be at least 4 characters")
    if len(body.routing_number) != 9:
        raise HTTPException(status_code=400, detail="routing_number must be exactly 9 characters")

    masked = f"****{body.account_number[-4:]}"

    account = BankAccount(
        org_id=org.id,
        account_number=masked,
        routing_number=body.routing_number,
        currency=body.currency,
        external_id=body.external_id,
        status="PENDING",
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)
    return BankAccountResponse.model_validate(account)


@router.get("/", response_model=list[BankAccountResponse])
async def list_bank_accounts(
    db: AsyncSession = Depends(get_db),
    org: Organization = Depends(get_current_org),
) -> list[BankAccountResponse]:
    result = await db.execute(
        select(BankAccount)
        .where(BankAccount.org_id == org.id)
        .order_by(BankAccount.created_at.desc())
    )
    accounts = result.scalars().all()
    return [BankAccountResponse.model_validate(a) for a in accounts]
