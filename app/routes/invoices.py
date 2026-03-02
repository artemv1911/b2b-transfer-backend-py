from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, ConfigDict, PlainSerializer, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.base import get_db
from app.db.models import Invoice, Organization, Transfer
from app.middleware.auth import get_current_org
from app.middleware.idempotency import require_idempotency_key
from app.services.invoice_service import create_invoice, get_invoice
from app.services.transfer_service import initiate_bank_pull

router = APIRouter()

DecimalAsStr = Annotated[Decimal, PlainSerializer(lambda x: str(x), return_type=str, when_used="json")]


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class RecipientBankDetails(BaseModel):
    account_number: str
    routing_number: Optional[str] = None
    bank_name: Optional[str] = None
    iban: Optional[str] = None
    swift_code: Optional[str] = None
    country: Optional[str] = None


class CreateInvoiceRequest(BaseModel):
    amount: str
    currency: str = "USD"
    recipient_name: str
    recipient_bank_details: RecipientBankDetails
    bank_account_id: str
    external_ref: Optional[str] = None
    due_date: Optional[datetime] = None

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v: str) -> str:
        import re
        if not re.match(r"^\d+(\.\d{1,6})?$", v):
            raise ValueError("Amount must be a valid decimal (up to 6 decimal places)")
        return v

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v: str) -> str:
        if len(v) != 3:
            raise ValueError("Currency must be a 3-character ISO code")
        return v.upper()


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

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


class TransferResponse(BaseModel):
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


class InvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    org_id: str
    bank_account_id: Optional[str]
    external_ref: Optional[str]
    amount: DecimalAsStr
    currency: str
    recipient_name: str
    recipient_bank_details: Any
    due_date: Optional[datetime]
    status: str
    raw_payload: Any
    created_at: datetime
    updated_at: datetime
    transfers: list[TransferResponse] = []


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[InvoiceResponse])
async def list_invoices(
    db: AsyncSession = Depends(get_db),
    org: Organization = Depends(get_current_org),
    limit: int = 50,
) -> list[InvoiceResponse]:
    result = await db.execute(
        select(Invoice)
        .where(Invoice.org_id == org.id)
        .order_by(Invoice.created_at.desc())
        .limit(limit)
        .options(
                selectinload(Invoice.transfers).selectinload(Transfer.ledger_entries),
                selectinload(Invoice.transfers).selectinload(Transfer.events),
            )
    )
    return [InvoiceResponse.model_validate(i) for i in result.scalars().all()]


@router.post("/", response_model=InvoiceResponse, status_code=201)
async def create_invoice_endpoint(
    body: CreateInvoiceRequest,
    db: AsyncSession = Depends(get_db),
    org: Organization = Depends(get_current_org),
    idempotency_key: str = Depends(require_idempotency_key),
) -> InvoiceResponse:
    external_ref = body.external_ref or idempotency_key

    invoice = await create_invoice(
        db,
        org_id=org.id,
        bank_account_id=body.bank_account_id,
        external_ref=external_ref,
        amount=body.amount,
        currency=body.currency,
        recipient_name=body.recipient_name,
        recipient_bank_details=body.recipient_bank_details.model_dump(),
        due_date=body.due_date,
        raw_payload=body.model_dump(mode="json"),
    )
    await db.commit()

    # Only initiate pull for freshly created (PENDING) invoices
    if invoice.status == "PENDING":
        try:
            await initiate_bank_pull(
                db,
                invoice_id=invoice.id,
                org_id=org.id,
                amount=body.amount,
                currency=body.currency,
                bank_account_id=body.bank_account_id,
            )
        except Exception as err:
            logger.error(f"Bank pull failed: invoice_id={invoice.id} err={err}")

    result = await get_invoice(db, invoice.id, org.id)
    if not result:
        raise HTTPException(status_code=500, detail="Failed to fetch invoice after creation")
    return InvoiceResponse.model_validate(result)


@router.get("/{invoice_id}", response_model=InvoiceResponse)
async def get_invoice_endpoint(
    invoice_id: str,
    db: AsyncSession = Depends(get_db),
    org: Organization = Depends(get_current_org),
) -> InvoiceResponse:
    invoice = await get_invoice(db, invoice_id, org.id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return InvoiceResponse.model_validate(invoice)
