import hashlib
import hmac
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.base import get_db
from app.services.transfer_service import settle_bank_pull

router = APIRouter()


def _verify_bank_signature(raw_body: bytes, signature_header: str | None) -> bool:
    secret = settings.bank_webhook_secret
    if not secret:
        logger.warning("BANK_WEBHOOK_SECRET not configured — skipping signature verification")
        return True

    if not signature_header:
        return False

    expected = "sha256=" + hmac.new(
        secret.encode(), raw_body, digestmod=hashlib.sha256
    ).hexdigest()

    # Constant-time comparison to prevent timing attacks
    return hmac.compare_digest(signature_header.encode(), expected.encode())


@router.post("/bank")
async def bank_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    signature_header = request.headers.get("x-bank-signature")

    if not _verify_bank_signature(raw_body, signature_header):
        logger.warning(f"Bank webhook signature verification failed headers={dict(request.headers)}")
        raise HTTPException(status_code=401, detail="Invalid signature")

    try:
        payload: dict[str, Any] = json.loads(raw_body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    event_type = payload.get("event_type")
    transfer_id = payload.get("transfer_id")
    status = payload.get("status")

    logger.info(f"Bank webhook received: event_type={event_type} transfer_id={transfer_id}")

    if event_type == "TRANSFER_EVENTS_UPDATE" or status == "settled":
        if not transfer_id:
            raise HTTPException(status_code=400, detail="Missing transfer_id in webhook payload")
        await settle_bank_pull(db, external_ref=str(transfer_id), webhook_payload=payload)

    return {"received": True}
