from loguru import logger

from app.integrations.bank.base import BankClient, InitiatePullParams, PullResult


class MockBankClient(BankClient):
    """
    Mock bank client for local development and testing.
    Returns PROCESSING immediately; use POST /webhooks/bank to simulate settlement.
    """

    async def initiate_pull(self, params: InitiatePullParams) -> PullResult:
        external_ref = f"mock-transfer-{params.idempotency_key[:12]}"
        logger.info(f"[MockBank] Pull initiated: {external_ref} amount={params.amount}")
        return PullResult(external_ref=external_ref, status="PROCESSING")

    async def get_status(self, external_ref: str) -> PullResult:
        return PullResult(external_ref=external_ref, status="PROCESSING")
