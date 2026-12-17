"""ORM models for complaints, approvals, and audit logs."""

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    String, Text, Float, Boolean, DateTime, ForeignKey, Enum as SAEnum
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
import enum

from app.core.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class ComplaintCategory(str, enum.Enum):
    card_fraud = "card_fraud"
    failed_transaction = "failed_transaction"
    loan_query = "loan_query"
    account_access = "account_access"
    service_issue = "service_issue"
    other = "other"


class UrgencyLevel(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class ComplaintStatus(str, enum.Enum):
    pending = "pending"           # just received
    processing = "processing"     # LLM pipeline running
    awaiting_approval = "awaiting_approval"
    auto_resolved = "auto_resolved"
    resolved = "resolved"
    rejected = "rejected"


class RoutingTeam(str, enum.Enum):
    fraud = "fraud"
    payments = "payments"
    lending = "lending"
    support = "support"


class ApprovalStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


# ---------------------------------------------------------------------------
# Complaint
# ---------------------------------------------------------------------------

class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    # Raw input (stored as-is; PII redaction happens before LLM, not before storage)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    redacted_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256 of raw_text

    # Customer reference (optional — provided by caller)
    customer_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Classification results
    category: Mapped[Optional[str]] = mapped_column(
        SAEnum(ComplaintCategory), nullable=True
    )
    urgency: Mapped[Optional[str]] = mapped_column(
        SAEnum(UrgencyLevel), nullable=True
    )
    sentiment: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    complaint_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Pipeline outputs
    draft_reply: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    routing_team: Mapped[Optional[str]] = mapped_column(
        SAEnum(RoutingTeam), nullable=True
    )
    status: Mapped[str] = mapped_column(
        SAEnum(ComplaintStatus), default=ComplaintStatus.pending, nullable=False
    )

    # Flags
    injection_flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_human: Mapped[bool] = mapped_column(Boolean, default=False)

    # Relationships
    approval: Mapped[Optional["Approval"]] = relationship(
        back_populates="complaint", uselist=False
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="complaint", order_by="AuditLog.created_at"
    )


# ---------------------------------------------------------------------------
# Approval
# ---------------------------------------------------------------------------

class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    complaint_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("complaints.id"), nullable=False, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    status: Mapped[str] = mapped_column(
        SAEnum(ApprovalStatus), default=ApprovalStatus.pending, nullable=False
    )
    reviewer_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    reviewer_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    complaint: Mapped["Complaint"] = relationship(back_populates="approval")


# ---------------------------------------------------------------------------
# Audit Log  (append-only — never updated)
# ---------------------------------------------------------------------------

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    complaint_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("complaints.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), default="system")
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON string

    complaint: Mapped["Complaint"] = relationship(back_populates="audit_logs")
