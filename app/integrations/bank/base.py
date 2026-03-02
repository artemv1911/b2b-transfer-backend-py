from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal


@dataclass
class InitiatePullParams:
    amount: str           # decimal string e.g. "1234.56"
    currency: str
    org_bank_account_id: str   # internal BankAccount.id
    external_account_id: str   # bank-side account reference (Plaid access_token or account_id)
    idempotency_key: str
    description: str = ""


@dataclass
class PullResult:
    external_ref: str     # bank-assigned transfer ID
    status: Literal["PROCESSING", "SETTLED", "FAILED"]


class BankClient(ABC):
    @abstractmethod
    async def initiate_pull(self, params: InitiatePullParams) -> PullResult: ...

    @abstractmethod
    async def get_status(self, external_ref: str) -> PullResult: ...
