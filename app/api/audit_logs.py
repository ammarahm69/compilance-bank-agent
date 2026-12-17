"""GET /audit-logs endpoint."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.database import get_db
from app.models.models import AuditLog
from app.schemas.schemas import AuditLogResponse

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])


@router.get("", response_model=list[AuditLogResponse])
async def list_audit_logs(
    complaint_id: str = Query(..., description="Filter by complaint ID"),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLogResponse]:
    """Return all audit log entries for a given complaint, oldest first."""
    stmt = (
        select(AuditLog)
        .where(AuditLog.complaint_id == complaint_id)
        .order_by(AuditLog.created_at)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [AuditLogResponse.model_validate(r) for r in rows]
