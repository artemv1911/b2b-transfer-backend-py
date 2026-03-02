from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, PlainSerializer
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.db.models import Organization
from app.middleware.auth import get_current_org
from app.services.transfer_service import get_transfer

router = APIRouter()

DecimalAsStr = Annotated[Decimal, PlainSerializer(lambda x: str(x), return_type=str, when_used="json")]


class LedgerEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    transfer_id: str
    account_type: str
    direction: str
    amount: DecimalAsStr
    currency: str
    created_at: datetime


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    transfer_id: Optional[str]
    invoice_id: Optional[str]
    type: str
    payload: Any
    created_at: datetime


class InvoiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    external_ref: Optional[str]
    amount: DecimalAsStr
    currency: str
    recipient_name: str
    status: str


class TransferDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    invoice_id: str
    org_id: str
    amount: DecimalAsStr
    currency: str
    step: str
    status: str
    idempotency_key: str
    external_ref: Optional[str]
    settled_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    ledger_entries: list[LedgerEntryResponse] = []
    events: list[EventResponse] = []
    invoice: Optional[InvoiceSummary] = None


@router.get("/{transfer_id}", response_model=TransferDetailResponse)
async def get_transfer_endpoint(
    transfer_id: str,
    db: AsyncSession = Depends(get_db),
    org: Organization = Depends(get_current_org),
) -> TransferDetailResponse:
    transfer = await get_transfer(db, transfer_id, org.id)
    if not transfer:
        raise HTTPException(status_code=404, detail="Transfer not found")
    return TransferDetailResponse.model_validate(transfer)
