import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _gen_id() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Python enums (stored as VARCHAR — native_enum=False avoids PG TYPE migrations)
# ---------------------------------------------------------------------------

class OrgStatus(str, Enum):
    PENDING_KYB = "PENDING_KYB"
    ACTIVE = "ACTIVE"


class BankAccountStatus(str, Enum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    DISABLED = "DISABLED"


class InvoiceStatus(str, Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    SETTLED = "SETTLED"
    FAILED = "FAILED"


class TransferStep(str, Enum):
    BANK_PULL = "BANK_PULL"
    FBO_TO_BVNK = "FBO_TO_BVNK"
    BVNK_TO_FIREBLOCKS = "BVNK_TO_FIREBLOCKS"
    FIREBLOCKS_TO_RECIPIENT = "FIREBLOCKS_TO_RECIPIENT"


class TransferStatus(str, Enum):
    INITIATED = "INITIATED"
    PROCESSING = "PROCESSING"
    SETTLED = "SETTLED"
    FAILED = "FAILED"


class AccountType(str, Enum):
    ORG_BANK = "ORG_BANK"
    FBO = "FBO"
    BVNK_ACCOUNT = "BVNK_ACCOUNT"
    FIREBLOCKS_VAULT = "FIREBLOCKS_VAULT"
    RECIPIENT_WALLET = "RECIPIENT_WALLET"


class Direction(str, Enum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


# ---------------------------------------------------------------------------
# ORM models
# ---------------------------------------------------------------------------

class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_gen_id)
    name: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default=OrgStatus.PENDING_KYB.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="org")
    bank_accounts: Mapped[list["BankAccount"]] = relationship(back_populates="org")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="org")
    transfers: Mapped[list["Transfer"]] = relationship(back_populates="org")


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_gen_id)
    org_id: Mapped[str] = mapped_column(String, ForeignKey("organizations.id"), nullable=False)
    key_hash: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    org: Mapped["Organization"] = relationship(back_populates="api_keys")

    __table_args__ = (Index("ix_api_keys_key_hash", "key_hash"),)


class BankAccount(Base):
    __tablename__ = "bank_accounts"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_gen_id)
    org_id: Mapped[str] = mapped_column(String, ForeignKey("organizations.id"), nullable=False)
    external_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    account_number: Mapped[str] = mapped_column(String, nullable=False)
    routing_number: Mapped[str] = mapped_column(String, nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String, nullable=False, default=BankAccountStatus.PENDING.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    org: Mapped["Organization"] = relationship(back_populates="bank_accounts")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="bank_account")


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_gen_id)
    org_id: Mapped[str] = mapped_column(String, ForeignKey("organizations.id"), nullable=False)
    bank_account_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("bank_accounts.id"), nullable=True
    )
    external_ref: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False, default="USD")
    recipient_name: Mapped[str] = mapped_column(String, nullable=False)
    recipient_bank_details: Mapped[Any] = mapped_column(JSONB, nullable=False)
    due_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default=InvoiceStatus.PENDING.value)
    raw_payload: Mapped[Any] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    org: Mapped["Organization"] = relationship(back_populates="invoices")
    bank_account: Mapped[Optional["BankAccount"]] = relationship(back_populates="invoices")
    transfers: Mapped[list["Transfer"]] = relationship(back_populates="invoice")
    events: Mapped[list["Event"]] = relationship(back_populates="invoice")

    __table_args__ = (UniqueConstraint("org_id", "external_ref", name="uq_invoice_org_external_ref"),)


class Transfer(Base):
    __tablename__ = "transfers"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_gen_id)
    invoice_id: Mapped[str] = mapped_column(String, ForeignKey("invoices.id"), nullable=False)
    org_id: Mapped[str] = mapped_column(String, ForeignKey("organizations.id"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False, default="USD")
    step: Mapped[str] = mapped_column(String, nullable=False, default=TransferStep.BANK_PULL.value)
    status: Mapped[str] = mapped_column(String, nullable=False, default=TransferStatus.INITIATED.value)
    idempotency_key: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    external_ref: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    settled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="transfers")
    org: Mapped["Organization"] = relationship(back_populates="transfers")
    ledger_entries: Mapped[list["LedgerEntry"]] = relationship(back_populates="transfer")
    events: Mapped[list["Event"]] = relationship(back_populates="transfer")

    __table_args__ = (Index("ix_transfers_external_ref", "external_ref"),)


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_gen_id)
    transfer_id: Mapped[str] = mapped_column(String, ForeignKey("transfers.id"), nullable=False)
    account_type: Mapped[str] = mapped_column(String, nullable=False)
    direction: Mapped[str] = mapped_column(String, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False, default="USD")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    transfer: Mapped["Transfer"] = relationship(back_populates="ledger_entries")


class Event(Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_gen_id)
    transfer_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("transfers.id"), nullable=True
    )
    invoice_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("invoices.id"), nullable=True
    )
    type: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[Any] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    transfer: Mapped[Optional["Transfer"]] = relationship(back_populates="events")
    invoice: Mapped[Optional["Invoice"]] = relationship(back_populates="events")

    __table_args__ = (
        Index("ix_events_transfer_id", "transfer_id"),
        Index("ix_events_invoice_id", "invoice_id"),
    )
