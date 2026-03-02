import asyncio
from typing import Literal

import plaid
from loguru import logger
from plaid.api import plaid_api
from plaid.model.ach_class import ACHClass
from plaid.model.transfer_authorization_create_request import TransferAuthorizationCreateRequest
from plaid.model.transfer_authorization_user_in_request import TransferAuthorizationUserInRequest
from plaid.model.transfer_create_request import TransferCreateRequest
from plaid.model.transfer_get_request import TransferGetRequest
from plaid.model.transfer_network import TransferNetwork
from plaid.model.transfer_type import TransferType

from app.config import settings
from app.integrations.bank.base import BankClient, InitiatePullParams, PullResult


def _build_plaid_client() -> plaid_api.PlaidApi:
    env_map = {
        "sandbox": plaid.Environment.Sandbox,
        "development": plaid.Environment.Development,
        "production": plaid.Environment.Production,
    }
    configuration = plaid.Configuration(
        host=env_map.get(settings.plaid_env, plaid.Environment.Sandbox),
        api_key={
            "clientId": settings.plaid_client_id,
            "secret": settings.plaid_secret,
        },
    )
    api_client = plaid.ApiClient(configuration)
    return plaid_api.PlaidApi(api_client)


def _map_plaid_status(plaid_status: str) -> Literal["PROCESSING", "SETTLED", "FAILED"]:
    if plaid_status in ("pending", "posted"):
        return "PROCESSING"
    if plaid_status == "settled":
        return "SETTLED"
    if plaid_status in ("cancelled", "failed", "returned"):
        return "FAILED"
    return "PROCESSING"


class PlaidBankClient(BankClient):
    def __init__(self) -> None:
        self._client = _build_plaid_client()

    async def initiate_pull(self, params: InitiatePullParams) -> PullResult:
        return await asyncio.to_thread(self._initiate_pull_sync, params)

    def _initiate_pull_sync(self, params: InitiatePullParams) -> PullResult:
        logger.info(f"PlaidBankClient.initiate_pull params={params}")

        if not settings.fbo_account_id:
            raise ValueError("FBO_ACCOUNT_ID not configured")

        auth_request = TransferAuthorizationCreateRequest(
            access_token=params.external_account_id,
            account_id=params.external_account_id,
            type=TransferType("debit"),
            network=TransferNetwork("ach"),
            amount=params.amount,
            ach_class=ACHClass("ppd"),
            user=TransferAuthorizationUserInRequest(legal_name="B2B Transfer Platform"),
            idempotency_key=params.idempotency_key,
        )
        auth_response = self._client.transfer_authorization_create(auth_request)
        authorization = auth_response["authorization"]
        authorization_id = authorization["id"]
        decision = authorization["decision"]

        if decision != "approved":
            logger.warning(f"Plaid authorization not approved: {decision} id={authorization_id}")
            raise RuntimeError(f"Transfer authorization declined: {decision}")

        create_request = TransferCreateRequest(
            idempotency_key=params.idempotency_key,
            access_token=params.external_account_id,
            account_id=params.external_account_id,
            authorization_id=authorization_id,
            amount=params.amount,
            description=params.description or "B2B invoice payment",
        )
        create_response = self._client.transfer_create(create_request)
        transfer = create_response["transfer"]
        logger.info(f"Plaid transfer created: id={transfer['id']} status={transfer['status']}")

        return PullResult(
            external_ref=transfer["id"],
            status=_map_plaid_status(transfer["status"]),
        )

    async def get_status(self, external_ref: str) -> PullResult:
        return await asyncio.to_thread(self._get_status_sync, external_ref)

    def _get_status_sync(self, external_ref: str) -> PullResult:
        response = self._client.transfer_get(TransferGetRequest(transfer_id=external_ref))
        transfer = response["transfer"]
        return PullResult(
            external_ref=transfer["id"],
            status=_map_plaid_status(transfer["status"]),
        )
