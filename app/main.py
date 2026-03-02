import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from app.config import settings
from app.routes import bank_accounts, invoices, transfers, webhooks


# ---------------------------------------------------------------------------
# Logging setup (loguru)
# ---------------------------------------------------------------------------

logger.remove()
logger.add(
    sys.stderr,
    level=settings.log_level,
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}",
    colorize=True,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Server starting on port {settings.port}")
    yield
    logger.info("Server shutting down")


app = FastAPI(title="B2B Transfer Backend", lifespan=lifespan, redirect_slashes=False)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

app.include_router(bank_accounts.router, prefix="/v1/bank-accounts", tags=["bank-accounts"])
app.include_router(invoices.router, prefix="/v1/invoices", tags=["invoices"])
app.include_router(transfers.router, prefix="/v1/transfers", tags=["transfers"])
app.include_router(webhooks.router, prefix="/webhooks", tags=["webhooks"])


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok", "ts": datetime.now(timezone.utc).isoformat()}




# ---------------------------------------------------------------------------
# Global error handler
# ---------------------------------------------------------------------------

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(f"Unhandled error: url={request.url} err={exc}")
    return JSONResponse(status_code=500, content={"error": "Internal server error"})
