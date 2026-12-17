"""Routing: map complaint category → team."""

from app.models.models import ComplaintCategory, RoutingTeam

_ROUTING_MAP: dict[str, str] = {
    ComplaintCategory.card_fraud: RoutingTeam.fraud,
    ComplaintCategory.failed_transaction: RoutingTeam.payments,
    ComplaintCategory.loan_query: RoutingTeam.lending,
    ComplaintCategory.account_access: RoutingTeam.support,
    ComplaintCategory.service_issue: RoutingTeam.support,
    ComplaintCategory.other: RoutingTeam.support,
}


def route_complaint(category: str) -> str:
    """Return the routing team for a given complaint category."""
    return _ROUTING_MAP.get(category, RoutingTeam.support)
