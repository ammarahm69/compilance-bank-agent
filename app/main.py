"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.core.logging import setup_logging
from fastapi.middleware.cors import CORSMiddleware
from app.core.rate_limit import RateLimitMiddleware
from app.api.health import router as health_router
from app.api.complaints import router as complaints_router
from app.api.approvals import router as approvals_router
from app.api.audit_logs import router as audit_logs_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.log_level)
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(complaints_router)
app.include_router(approvals_router)
app.include_router(audit_logs_router)
