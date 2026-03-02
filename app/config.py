from pathlib import Path

from pydantic_settings import BaseSettings

# Resolve .env relative to this file so uvicorn --reload subprocesses find it
_ENV_FILE = Path(__file__).parent.parent / ".env"


class Settings(BaseSettings):
    database_url: str = "postgresql://b2b:secret@localhost:5432/b2b_transfer"
    api_key_salt: str = ""
    plaid_client_id: str = ""
    plaid_secret: str = ""
    plaid_env: str = "sandbox"
    bank_webhook_secret: str = ""
    fbo_account_id: str = ""
    bank_adapter: str = "mock"
    port: int = 3000
    log_level: str = "INFO"

    model_config = {"env_file": str(_ENV_FILE), "extra": "ignore"}


settings = Settings()
