"""Tests for mock_db tool functions and the tool executor."""

import pytest
from app.services.mock_db import lookup_customer, get_recent_transactions, create_ticket, TICKETS
from app.services.tools import execute_tool


# ---------------------------------------------------------------------------
# lookup_customer
# ---------------------------------------------------------------------------

def test_lookup_customer_found():
    result = lookup_customer("CUST001")
    assert result["customer_id"] == "CUST001"
    assert result["status"] == "active"
    assert "balance_pkr" in result


def test_lookup_customer_not_found():
    result = lookup_customer("CUST999")
    assert "error" in result


def test_lookup_customer_blocked():
    result = lookup_customer("CUST003")
    assert result["status"] == "blocked"


# ---------------------------------------------------------------------------
# get_recent_transactions
# ---------------------------------------------------------------------------

def test_get_recent_transactions_found():
    result = get_recent_transactions("CUST001")
    assert "transactions" in result
    assert len(result["transactions"]) >= 1


def test_get_recent_transactions_limit():
    result = get_recent_transactions("CUST001", limit=1)
    assert len(result["transactions"]) == 1


def test_get_recent_transactions_sorted_desc():
    result = get_recent_transactions("CUST001")
    dates = [t["date"] for t in result["transactions"]]
    assert dates == sorted(dates, reverse=True)


def test_get_recent_transactions_not_found():
    result = get_recent_transactions("CUST999")
    assert "error" in result


# ---------------------------------------------------------------------------
# create_ticket
# ---------------------------------------------------------------------------

def test_create_ticket():
    before = len(TICKETS)
    result = create_ticket(
        category="card_fraud",
        urgency="high",
        summary="Unauthorized transaction detected.",
        team="fraud",
        complaint_id="test-complaint-id",
    )
    assert result["ticket_id"].startswith("TKT")
    assert result["team"] == "fraud"
    assert result["status"] == "open"
    assert len(TICKETS) == before + 1


# ---------------------------------------------------------------------------
# execute_tool (whitelist enforcement)
# ---------------------------------------------------------------------------

def test_execute_tool_lookup():
    result = execute_tool("lookup_customer", {"customer_id": "CUST002"})
    assert result["customer_id"] == "CUST002"


def test_execute_tool_transactions():
    result = execute_tool("get_recent_transactions", {"customer_id": "CUST002", "limit": 2})
    assert "transactions" in result


def test_execute_tool_create_ticket():
    result = execute_tool(
        "create_ticket",
        {"category": "service_issue", "urgency": "low", "summary": "App not loading.", "team": "support"},
        complaint_id="cmp-001",
    )
    assert "ticket_id" in result


def test_execute_tool_blocked_name():
    with pytest.raises(ValueError, match="not allowed"):
        execute_tool("transfer_funds", {"amount": 1000})


def test_execute_tool_unknown_name():
    with pytest.raises(ValueError):
        execute_tool("delete_account", {"customer_id": "CUST001"})
