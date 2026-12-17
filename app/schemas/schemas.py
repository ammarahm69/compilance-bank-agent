"""Pydantic schemas for LLM-structured outputs and API request/response."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field

from app.models.models import ComplaintCategory, UrgencyLevel


# ---------------------------------------------------------------------------
# LLM structured output schema
# ---------------------------------------------------------------------------

class ClassificationResult(BaseModel):
    """Validated output from the classification + extraction LLM call."""

    category: ComplaintCategory = Field(
        description="Primary complaint category."
    )
    urgency: UrgencyLevel = Field(
        description="Urgency level based on financial risk and customer impact."
    )
    sentiment: str = Field(
        description="Customer sentiment: positive, neutral, frustrated, angry, distressed.",
        pattern=r"^(positive|neutral|frustrated|angry|distressed)$",
    )
    amount: Optional[float] = Field(
        default=None,
        description="Monetary amount mentioned in PKR, or null if none.",
    )
    complaint_date: Optional[str] = Field(
        default=None,
        description="Date mentioned in the complaint (ISO 8601 or natural language), or null.",
    )
    summary: str = Field(
        description="One-sentence neutral summary of the complaint (max 120 chars), no PII.",
        max_length=120,
    )


# ---------------------------------------------------------------------------
# API request / response schemas
# ---------------------------------------------------------------------------

class ComplaintSubmitRequest(BaseModel):
    text: str = Field(min_length=10, max_length=5000)
    customer_id: Optional[str] = Field(default=None, max_length=64)


class ComplaintResponse(BaseModel):
    id: str
    status: str
    category: Optional[str] = None
    urgency: Optional[str] = None
    sentiment: Optional[str] = None
    amount: Optional[float] = None
    complaint_date: Optional[str] = None
    summary: Optional[str] = None
    draft_reply: Optional[str] = None
    routing_team: Optional[str] = None
    injection_flagged: bool
    requires_human: bool

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Approval schemas
# ---------------------------------------------------------------------------

class ApprovalResponse(BaseModel):
    id: str
    complaint_id: str
    status: str
    reviewer_name: Optional[str] = None
    reviewer_reason: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ApprovalActionRequest(BaseModel):
    reviewer_name: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=500)


# ---------------------------------------------------------------------------
# Audit log schema
# ---------------------------------------------------------------------------

class AuditLogResponse(BaseModel):
    id: str
    complaint_id: str
    created_at: datetime
    event_type: str
    actor: str
    detail: Optional[str] = None

    model_config = {"from_attributes": True}
