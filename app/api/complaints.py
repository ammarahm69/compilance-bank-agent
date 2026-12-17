"""POST /complaints and GET /complaints/{id} endpoints.

Full pipeline per request:
  1. Injection check        → flag & human queue if detected
  2. PII redaction          → placeholders, mapping kept in memory
  3. Token budget check     → block LLM calls if daily budget exhausted
  4. Persist complaint      → complaint row created
  5. Classify               → LLM extracts category/urgency/sentiment/amount/summary
  6. Route                  → category → team
  7. Approval rules         → decide auto-resolve vs human queue
  8. Agent loop             → tool calls + draft reply (skipped if human queue)
  9. Persist result
  Audit log written at every step.
"""

import hashlib
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional

from app.core.database import get_db
from app.core.injection import check_injection
from app.core.redaction import redact
from app.core.llm_client import get_llm_client, LLMClient
from app.core.token_budget import token_budget
from app.models.models import Approval, Complaint, ComplaintStatus
from app.schemas.schemas import ComplaintSubmitRequest, ComplaintResponse
from app.services.approval_rules import needs_human_approval
from app.services.audit import write_audit
from app.services.classifier import classify_complaint
from app.services.agent import run_agent
from app.services.router import route_complaint

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/complaints", tags=["complaints"])


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


async def _queue_for_human(
    complaint: Complaint,
    db: AsyncSession,
    reason: str,
    actor: str = "system",
) -> None:
    """Set complaint to awaiting_approval, create Approval row, write audit."""
    complaint.status = ComplaintStatus.awaiting_approval
    complaint.requires_human = True
    db.add(Approval(complaint_id=complaint.id))
    await write_audit(db, complaint.id, "routed_to_human", {"reason": reason}, actor)


@router.get("", response_model=list[ComplaintResponse])
async def list_complaints(
    status: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[ComplaintResponse]:
    """List complaints, optionally filtered by status."""
    from sqlalchemy import select
    stmt = select(Complaint).order_by(Complaint.created_at.desc())
    if status:
        stmt = stmt.where(Complaint.status == status)
    rows = (await db.execute(stmt)).scalars().all()
    return [ComplaintResponse.model_validate(r) for r in rows]


@router.post("", response_model=ComplaintResponse, status_code=201)
async def submit_complaint(
    body: ComplaintSubmitRequest,
    db: AsyncSession = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> ComplaintResponse:
    """Accept a raw complaint and run the full triage pipeline."""

    # 1. Injection check
    injection_flagged = check_injection(body.text)

    # 2. Redact PII
    redaction = redact(body.text)

    # 3. Persist complaint
    complaint = Complaint(
        raw_text=body.text,
        redacted_text=redaction.redacted_text,
        input_hash=_sha256(body.text),
        customer_id=body.customer_id,
        status=ComplaintStatus.processing,
        injection_flagged=injection_flagged,
    )
    db.add(complaint)
    await db.flush()

    # Audit: received
    await write_audit(db, complaint.id, "complaint_received", {
        "input_hash": complaint.input_hash,
        "redactions_made": redaction.redaction_count,
        "customer_id": body.customer_id,
    })

    # 4. Short-circuit: injection
    if injection_flagged:
        await write_audit(db, complaint.id, "injection_detected", {"raw_text_length": len(body.text)})
        await _queue_for_human(complaint, db, "prompt_injection_detected")
        await db.commit()
        await db.refresh(complaint)
        return ComplaintResponse.model_validate(complaint)

    # 5. Token budget check
    if token_budget.exceeded:
        logger.warning("token_budget_exceeded", extra={"complaint_id": complaint.id})
        await write_audit(db, complaint.id, "token_budget_exceeded", {
            "daily_limit": token_budget._limit,
            "used": token_budget.used,
        })
        await _queue_for_human(complaint, db, "token_budget_exhausted")
        await db.commit()
        await db.refresh(complaint)
        return ComplaintResponse.model_validate(complaint)

    # 6. Classify
    try:
        result = await classify_complaint(redaction.redacted_text, llm)
        complaint.category = result.category
        complaint.urgency = result.urgency
        complaint.sentiment = result.sentiment
        complaint.amount = result.amount
        complaint.complaint_date = result.complaint_date
        complaint.summary = result.summary

        await write_audit(db, complaint.id, "classification_complete", {
            "category": result.category,
            "urgency": result.urgency,
            "sentiment": result.sentiment,
            "amount": result.amount,
        })
    except ValueError as exc:
        await write_audit(db, complaint.id, "classification_failed", {"error": str(exc)})
        await _queue_for_human(complaint, db, "classification_failed")
        await db.commit()
        await db.refresh(complaint)
        return ComplaintResponse.model_validate(complaint)

    # 7. Route
    team = route_complaint(result.category)
    complaint.routing_team = team
    await write_audit(db, complaint.id, "routed", {"team": team})

    # 8. Approval rules
    requires_human, reason = needs_human_approval(
        category=result.category,
        urgency=result.urgency,
        amount=result.amount,
        injection_flagged=False,
    )
    complaint.requires_human = requires_human

    if requires_human:
        await _queue_for_human(complaint, db, reason)
        await db.commit()
        await db.refresh(complaint)
        return ComplaintResponse.model_validate(complaint)

    # 9. Agent loop
    try:
        agent_result = await run_agent(
            redacted_text=redaction.redacted_text,
            category=result.category,
            urgency=result.urgency,
            summary=result.summary,
            routing_team=team,
            llm=llm,
            customer_id=body.customer_id,
            complaint_id=complaint.id,
        )
        complaint.draft_reply = agent_result.draft_reply

        await write_audit(db, complaint.id, "agent_complete", {
            "tool_calls": agent_result.tool_calls_made,
            "ticket": agent_result.ticket,
        })
    except Exception as exc:
        logger.error("agent_failed", extra={"complaint_id": complaint.id, "error": str(exc)})
        complaint.draft_reply = "Thank you for contacting us. Your complaint has been registered."
        await write_audit(db, complaint.id, "agent_failed", {"error": str(exc)})

    complaint.status = ComplaintStatus.auto_resolved
    await write_audit(db, complaint.id, "auto_resolved", {"status": "auto_resolved"})

    await db.commit()
    await db.refresh(complaint)
    return ComplaintResponse.model_validate(complaint)


@router.get("/{complaint_id}", response_model=ComplaintResponse)
async def get_complaint(
    complaint_id: str,
    db: AsyncSession = Depends(get_db),
) -> ComplaintResponse:
    """Fetch a complaint by ID."""
    row = await db.get(Complaint, complaint_id)
    if not row:
        raise HTTPException(status_code=404, detail="Complaint not found")
    return ComplaintResponse.model_validate(row)
