"""Immutable audit log service.

Every pipeline step writes one entry. The AuditLog table has no UPDATE path —
entries are insert-only. This module is the single place that writes audit rows.
"""

import json
import logging
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import AuditLog

logger = logging.getLogger(__name__)


async def write_audit(
    db: AsyncSession,
    complaint_id: str,
    event_type: str,
    detail: Optional[dict[str, Any]] = None,
    actor: str = "system",
) -> AuditLog:
    """Append one immutable audit log entry.

    Args:
        db: Active async DB session.
        complaint_id: FK to the complaint being audited.
        event_type: Short snake_case label, e.g. 'complaint_received'.
        detail: Arbitrary JSON-serialisable dict with event context.
        actor: Who triggered the event ('system', reviewer name, etc.).

    Returns:
        The persisted AuditLog row.
    """
    entry = AuditLog(
        complaint_id=complaint_id,
        event_type=event_type,
        actor=actor,
        detail=json.dumps(detail, default=str) if detail else None,
    )
    db.add(entry)
    # Flush so the row gets an id but we stay in the caller's transaction
    await db.flush()
    logger.info("audit", extra={"complaint_id": complaint_id, "event": event_type, "actor": actor})
    return entry
