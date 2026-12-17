"""Seeded mock database for customers and transactions.

All data is synthetic. This module is the single source of truth for
mock tool responses — no real banking data is ever used.
"""

from typing import Optional
from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Mock data models
# ---------------------------------------------------------------------------

class MockCustomer(BaseModel):
    customer_id: str
    name: str
    account_number: str
    account_type: str        # savings | current
    balance_pkr: float
    status: str              # active | blocked | suspended


class MockTransaction(BaseModel):
    transaction_id: str
    customer_id: str
    date: str                # ISO 8601
    amount_pkr: float
    type: str                # debit | credit
    channel: str             # atm | online | pos | transfer
    status: str              # success | failed | reversed | pending
    description: str


# ---------------------------------------------------------------------------
# Seeded customers
# ---------------------------------------------------------------------------

CUSTOMERS: dict[str, MockCustomer] = {
    c.customer_id: c for c in [
        MockCustomer(
            customer_id="CUST001",
            name="Ahmed Raza",
            account_number="[ACCOUNT_MOCK_1]",
            account_type="savings",
            balance_pkr=45_200.0,
            status="active",
        ),
        MockCustomer(
            customer_id="CUST002",
            name="Fatima Khan",
            account_number="[ACCOUNT_MOCK_2]",
            account_type="current",
            balance_pkr=120_500.0,
            status="active",
        ),
        MockCustomer(
            customer_id="CUST003",
            name="Bilal Hussain",
            account_number="[ACCOUNT_MOCK_3]",
            account_type="savings",
            balance_pkr=8_750.0,
            status="blocked",
        ),
        MockCustomer(
            customer_id="CUST004",
            name="Sana Malik",
            account_number="[ACCOUNT_MOCK_4]",
            account_type="current",
            balance_pkr=0.0,
            status="suspended",
        ),
    ]
}


# ---------------------------------------------------------------------------
# Seeded transactions
# ---------------------------------------------------------------------------

TRANSACTIONS: list[MockTransaction] = [
    MockTransaction(
        transaction_id="TXN001",
        customer_id="CUST001",
        date="2024-01-15",
        amount_pkr=15_000.0,
        type="debit",
        channel="atm",
        status="failed",
        description="ATM withdrawal failed — insufficient funds at terminal",
    ),
    MockTransaction(
        transaction_id="TXN002",
        customer_id="CUST001",
        date="2024-01-14",
        amount_pkr=5_000.0,
        type="debit",
        channel="online",
        status="success",
        description="Online bill payment — KESC",
    ),
    MockTransaction(
        transaction_id="TXN003",
        customer_id="CUST002",
        date="2024-01-16",
        amount_pkr=250_000.0,
        type="debit",
        channel="transfer",
        status="success",
        description="Interbank transfer",
    ),
    MockTransaction(
        transaction_id="TXN004",
        customer_id="CUST002",
        date="2024-01-16",
        amount_pkr=3_500.0,
        type="debit",
        channel="pos",
        status="success",
        description="POS purchase — Carrefour",
    ),
    MockTransaction(
        transaction_id="TXN005",
        customer_id="CUST003",
        date="2024-01-10",
        amount_pkr=50_000.0,
        type="debit",
        channel="online",
        status="reversed",
        description="Suspicious online transfer — reversed by fraud team",
    ),
    MockTransaction(
        transaction_id="TXN006",
        customer_id="CUST003",
        date="2024-01-12",
        amount_pkr=2_000.0,
        type="debit",
        channel="atm",
        status="failed",
        description="ATM withdrawal — card blocked",
    ),
    MockTransaction(
        transaction_id="TXN007",
        customer_id="CUST004",
        date="2024-01-08",
        amount_pkr=180_000.0,
        type="debit",
        channel="transfer",
        status="failed",
        description="Large transfer blocked — account suspended",
    ),
]


# ---------------------------------------------------------------------------
# Seeded tickets (for reference; create_ticket appends here)
# ---------------------------------------------------------------------------

TICKETS: list[dict] = []
_ticket_counter = 0


# ---------------------------------------------------------------------------
# Mock tool functions
# ---------------------------------------------------------------------------

def lookup_customer(customer_id: str) -> dict:
    """Return customer profile for *customer_id*, or an error dict if not found."""
    customer = CUSTOMERS.get(customer_id)
    if not customer:
        return {"error": f"Customer '{customer_id}' not found."}
    return customer.model_dump()


def get_recent_transactions(customer_id: str, limit: int = 5) -> dict:
    """Return the *limit* most recent transactions for *customer_id*."""
    if customer_id not in CUSTOMERS:
        return {"error": f"Customer '{customer_id}' not found."}
    txns = [
        t.model_dump()
        for t in TRANSACTIONS
        if t.customer_id == customer_id
    ]
    txns.sort(key=lambda x: x["date"], reverse=True)
    return {"transactions": txns[:limit]}


def create_ticket(
    category: str,
    urgency: str,
    summary: str,
    team: str,
    complaint_id: Optional[str] = None,
) -> dict:
    """Create a support ticket and return its ID.

    This is the ONLY write tool. No money-moving actions are permitted.
    """
    global _ticket_counter
    _ticket_counter += 1
    ticket = {
        "ticket_id": f"TKT{_ticket_counter:04d}",
        "complaint_id": complaint_id,
        "category": category,
        "urgency": urgency,
        "summary": summary,
        "team": team,
        "status": "open",
    }
    TICKETS.append(ticket)
    return ticket
