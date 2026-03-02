from app.config import settings
from app.integrations.bank.base import BankClient

_client: BankClient | None = None


def get_bank_client() -> BankClient:
    global _client
    if _client is None:
        if settings.bank_adapter == "mock":
            from app.integrations.bank.mock_client import MockBankClient
            _client = MockBankClient()
        else:
            from app.integrations.bank.plaid_client import PlaidBankClient
            _client = PlaidBankClient()
    return _client


def set_bank_client(client: BankClient) -> None:
    """Allow injection for testing."""
    global _client
    _client = client
