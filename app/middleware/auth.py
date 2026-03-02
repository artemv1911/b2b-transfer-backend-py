import asyncio
import hashlib
import hmac

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db.base import get_db
from app.db.models import ApiKey, Organization, OrgStatus


def _hash_api_key(raw_key: str) -> str:
    return hmac.new(
        settings.api_key_salt.encode(),
        raw_key.encode(),
        digestmod=hashlib.sha256,
    ).hexdigest()


async def _update_last_used(api_key_id: str) -> None:
    from datetime import datetime, timezone
    from app.db.base import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(ApiKey).where(ApiKey.id == api_key_id))
        key = result.scalar_one_or_none()
        if key:
            key.last_used_at = datetime.now(timezone.utc)
            await db.commit()


async def get_current_org(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Organization:
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")

    raw_key = auth[7:]
    key_hash = _hash_api_key(raw_key)

    result = await db.execute(
        select(ApiKey).where(ApiKey.key_hash == key_hash).options(selectinload(ApiKey.org))
    )
    api_key = result.scalar_one_or_none()

    if not api_key:
        raise HTTPException(status_code=401, detail="Invalid API key")

    if api_key.org.status != OrgStatus.ACTIVE.value:
        raise HTTPException(status_code=403, detail="Organization not active")

    # Update lastUsedAt non-blocking (fire-and-forget)
    asyncio.create_task(_update_last_used(api_key.id))

    return api_key.org
