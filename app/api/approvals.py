"""Approval queue endpoints.

GET  /approvals?status=pending
POST /approvals/{id}/approve
POST /approvals/{id}/reject
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.database import get_db
from app.models.models import Approval, ApprovalStatus, Complaint, ComplaintStatus
from app.schemas.schemas import ApprovalResponse, ApprovalActionRequest
from app.services.audit import write_audit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalResponse])
async def list_approvals(
    status: Optional[str] = Query(default=None, description="Filter by status: pending|approved|rejected"),
    db: AsyncSession = Depends(get_db),
) -> list[ApprovalResponse]:
    """List approval queue entries, optionally filtered by status."""
    stmt = select(Approval).order_by(Approval.created_at.desc())
    if status:
        stmt = stmt.where(Approval.status == status)
    rows = (await db.execute(stmt)).scalars().all()
    return [ApprovalResponse.model_validate(r) for r in rows]


@router.post("/{approval_id}/approve", response_model=ApprovalResponse)
async def approve(
    approval_id: str,
    body: ApprovalActionRequest,
    db: AsyncSession = Depends(get_db),
) -> ApprovalResponse:
    """Approve a pending complaint. Updates approval and complaint status."""
    approval = await db.get(Approval, approval_id)
    if not approval:
        raise HTTPException(status_code=404, detail="Approval not found")
    if approval.status != ApprovalStatus.pending:
        raise HTTPException(status_code=409, detail=f"Approval is already {approval.status}")

    approval.status = ApprovalStatus.approved
    approval.reviewer_name = body.reviewer_name
    approval.reviewer_reason = body.reason
    approval.reviewed_at = datetime.now(timezone.utc)

    complaint = await db.get(Complaint, approval.complaint_id)
    if complaint:
        complaint.status = ComplaintStatus.resolved

    await db.commit()
    await db.refresh(approval)
    logger.info("approval_approved", extra={"approval_id": approval_id, "reviewer": body.reviewer_name})
    await write_audit(db, approval.complaint_id, "approval_approved", {
        "reviewer": body.reviewer_name, "reason": body.reason,
    }, actor=body.reviewer_name)
    await db.commit()
    return ApprovalResponse.model_validate(approval)


@router.post("/{approval_id}/reject", response_model=ApprovalResponse)
async def reject(
    approval_id: str,
    body: ApprovalActionRequest,
    db: AsyncSession = Depends(get_db),
) -> ApprovalResponse:
    """Reject a pending complaint."""
    approval = await db.get(Approval, approval_id)
    if not approval:
        raise HTTPException(status_code=404, detail="Approval not found")
    if approval.status != ApprovalStatus.pending:
        raise HTTPException(status_code=409, detail=f"Approval is already {approval.status}")

    approval.status = ApprovalStatus.rejected
    approval.reviewer_name = body.reviewer_name
    approval.reviewer_reason = body.reason
    approval.reviewed_at = datetime.now(timezone.utc)

    complaint = await db.get(Complaint, approval.complaint_id)
    if complaint:
        complaint.status = ComplaintStatus.rejected

    await db.commit()
    await db.refresh(approval)
    logger.info("approval_rejected", extra={"approval_id": approval_id, "reviewer": body.reviewer_name})
    await write_audit(db, approval.complaint_id, "approval_rejected", {
        "reviewer": body.reviewer_name, "reason": body.reason,
    }, actor=body.reviewer_name)
    await db.commit()
    return ApprovalResponse.model_validate(approval)
