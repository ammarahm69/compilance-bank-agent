"""Tests for audit logging service."""

import json
import pytest
from app.services.audit import write_audit
from app.models.models import AuditLog


@pytest.mark.asyncio
async def test_write_audit_creates_row(db_session):
    # Need a complaint row first — use raw insert to avoid full pipeline
    from app.models.models import Complaint, ComplaintStatus
    import hashlib

    complaint = Complaint(
        raw_text="Test complaint",
        input_hash=hashlib.sha256(b"Test complaint").hexdigest(),
        status=ComplaintStatus.processing,
    )
    db_session.add(complaint)
    await db_session.flush()

    entry = await write_audit(
        db_session,
        complaint.id,
        "complaint_received",
        {"redactions_made": 2, "input_hash": complaint.input_hash},
    )
    await db_session.commit()

    assert entry.id is not None
    assert entry.event_type == "complaint_received"
    assert entry.actor == "system"
    detail = json.loads(entry.detail)
    assert detail["redactions_made"] == 2


@pytest.mark.asyncio
async def test_write_audit_custom_actor(db_session):
    from app.models.models import Complaint, ComplaintStatus
    import hashlib

    complaint = Complaint(
        raw_text="Test",
        input_hash=hashlib.sha256(b"Test").hexdigest(),
        status=ComplaintStatus.processing,
    )
    db_session.add(complaint)
    await db_session.flush()

    entry = await write_audit(
        db_session, complaint.id, "approval_approved",
        {"reason": "Verified"}, actor="Ali Hassan"
    )
    await db_session.commit()
    assert entry.actor == "Ali Hassan"


@pytest.mark.asyncio
async def test_write_audit_no_detail(db_session):
    from app.models.models import Complaint, ComplaintStatus
    import hashlib

    complaint = Complaint(
        raw_text="Test",
        input_hash=hashlib.sha256(b"Test").hexdigest(),
        status=ComplaintStatus.processing,
    )
    db_session.add(complaint)
    await db_session.flush()

    entry = await write_audit(db_session, complaint.id, "auto_resolved")
    await db_session.commit()
    assert entry.detail is None
