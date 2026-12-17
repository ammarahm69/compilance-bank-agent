"""Approval rules: decide whether a complaint needs human review or can be auto-resolved.

Rules (any one triggers human review):
  1. Category is card_fraud.
  2. Urgency is critical.
  3. Amount exceeds AUTO_RESOLVE_MAX_AMOUNT (configurable).
  4. Injection was flagged.
  5. Classification failed (requires_human already set upstream).
"""

from typing import Optional
from app.core.config import settings
from app.models.models import ComplaintCategory, UrgencyLevel


def needs_human_approval(
    category: Optional[str],
    urgency: Optional[str],
    amount: Optional[float],
    injection_flagged: bool,
) -> tuple[bool, str]:
    """Evaluate approval rules and return (requires_human, reason).

    Args:
        category: Classified complaint category.
        urgency: Classified urgency level.
        amount: Monetary amount extracted from complaint (PKR).
        injection_flagged: Whether injection was detected.

    Returns:
        Tuple of (requires_human: bool, reason: str).
    """
    if injection_flagged:
        return True, "prompt_injection_detected"

    if category == ComplaintCategory.card_fraud:
        return True, "category_is_card_fraud"

    if urgency == UrgencyLevel.critical:
        return True, "urgency_is_critical"

    if amount is not None and amount > settings.auto_resolve_max_amount:
        return True, f"amount_{amount}_exceeds_threshold_{settings.auto_resolve_max_amount}"

    return False, "auto_resolvable"
