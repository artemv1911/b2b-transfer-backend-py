"""
Seed script: creates one org + API key + bank account for local testing.
Run with: python scripts/seed.py

Prints the raw API key — copy it into curl requests.
"""
import asyncio
import hashlib
import hmac
import os
import secrets
import sys

# Allow running from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv
load_dotenv()

from sqlalchemy import select, delete
from app.config import settings
from app.db.base import AsyncSessionLocal
from app.db.models import ApiKey, BankAccount, Organization


def _generate_api_key() -> str:
    return f"sk_test_{secrets.token_hex(20)}"


def _hash_api_key(raw_key: str) -> str:
    return hmac.new(
        settings.api_key_salt.encode(),
        raw_key.encode(),
        digestmod=hashlib.sha256,
    ).hexdigest()


async def main() -> None:
    async with AsyncSessionLocal() as db:
        # Create or get org
        result = await db.execute(
            select(Organization).where(Organization.id == "seed-org-001")
        )
        org = result.scalar_one_or_none()
        if not org:
            org = Organization(id="seed-org-001", name="Acme Corp", status="ACTIVE")
            db.add(org)
            await db.flush()
        else:
            org.status = "ACTIVE"

        print(f"\nOrg: {org.id} ({org.name})")

        # Recreate API key
        await db.execute(delete(ApiKey).where(ApiKey.org_id == org.id))
        raw_key = _generate_api_key()
        key_hash = _hash_api_key(raw_key)
        api_key = ApiKey(org_id=org.id, key_hash=key_hash)
        db.add(api_key)
        await db.flush()
        print(f"API key: {api_key.id}")
        print(f"\n>>> RAW API KEY (use in Authorization header): {raw_key}\n")

        # Create or get bank account
        result = await db.execute(
            select(BankAccount).where(BankAccount.id == "seed-bank-001")
        )
        bank_account = result.scalar_one_or_none()
        if not bank_account:
            bank_account = BankAccount(
                id="seed-bank-001",
                org_id=org.id,
                account_number="****1234",
                routing_number="021000021",
                currency="USD",
                external_id="mock-external-account-id",
                status="VERIFIED",
            )
            db.add(bank_account)
            await db.flush()

        print(f"Bank account: {bank_account.id} ({bank_account.account_number})")
        print(f"Bank account ID to use in invoice requests: {bank_account.id}")

        await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
