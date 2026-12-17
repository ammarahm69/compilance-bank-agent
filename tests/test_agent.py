"""Tests for the agentic tool-calling loop."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.llm_client import LLMResponse, TokenUsage
from app.services.agent import run_agent, AgentResult


def _usage():
    return TokenUsage(prompt_tokens=50, completion_tokens=30, total_tokens=80)


def _text_response(content: str) -> LLMResponse:
    return LLMResponse(content=content, usage=_usage(), tool_calls=[])


def _tool_response(tool_name: str, tool_id: str, args: dict) -> LLMResponse:
    return LLMResponse(
        content="",
        usage=_usage(),
        tool_calls=[{"id": tool_id, "name": tool_name, "arguments": args}],
    )


# ---------------------------------------------------------------------------
# Agent loop tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_agent_no_tools_needed():
    """LLM returns a reply immediately without calling any tools."""
    llm = MagicMock()
    llm.chat = AsyncMock(return_value=_text_response(
        "Thank you for contacting us. Your complaint has been registered."
    ))
    result = await run_agent(
        redacted_text="App is slow.",
        category="service_issue",
        urgency="low",
        summary="App performance issue.",
        routing_team="support",
        llm=llm,
    )
    assert isinstance(result, AgentResult)
    assert "complaint" in result.draft_reply.lower() or "thank" in result.draft_reply.lower()
    assert result.tool_calls_made == []


@pytest.mark.asyncio
async def test_agent_calls_lookup_then_replies():
    """LLM calls lookup_customer once, then returns a reply."""
    llm = MagicMock()
    llm.chat = AsyncMock(side_effect=[
        _tool_response("lookup_customer", "call_1", {"customer_id": "CUST001"}),
        _text_response("We have looked into your account and raised a ticket."),
    ])
    result = await run_agent(
        redacted_text="My account is blocked.",
        category="account_access",
        urgency="high",
        summary="Account blocked.",
        routing_team="support",
        llm=llm,
        customer_id="CUST001",
    )
    assert len(result.tool_calls_made) == 1
    assert result.tool_calls_made[0]["name"] == "lookup_customer"
    assert "ticket" in result.draft_reply.lower() or "account" in result.draft_reply.lower()


@pytest.mark.asyncio
async def test_agent_creates_ticket():
    """LLM calls create_ticket and the ticket is captured in AgentResult."""
    llm = MagicMock()
    llm.chat = AsyncMock(side_effect=[
        _tool_response("create_ticket", "call_1", {
            "category": "card_fraud",
            "urgency": "high",
            "summary": "Unauthorized card transaction.",
            "team": "fraud",
        }),
        _text_response("Your fraud complaint has been escalated to our fraud team."),
    ])
    result = await run_agent(
        redacted_text="Unauthorized transaction on my card.",
        category="card_fraud",
        urgency="high",
        summary="Unauthorized card transaction.",
        routing_team="fraud",
        llm=llm,
        complaint_id="cmp-test-001",
    )
    assert result.ticket.get("ticket_id", "").startswith("TKT")
    assert result.ticket["team"] == "fraud"


@pytest.mark.asyncio
async def test_agent_max_turns_fallback():
    """Agent always returns tool_calls — should hit MAX_TURNS and return fallback reply."""
    llm = MagicMock()
    llm.chat = AsyncMock(return_value=_tool_response(
        "lookup_customer", "call_x", {"customer_id": "CUST001"}
    ))
    result = await run_agent(
        redacted_text="Some complaint.",
        category="other",
        urgency="low",
        summary="Generic issue.",
        routing_team="support",
        llm=llm,
    )
    # Should return the fallback reply, not raise
    assert isinstance(result.draft_reply, str)
    assert len(result.draft_reply) > 0


@pytest.mark.asyncio
async def test_agent_blocked_tool_returns_error():
    """If LLM tries to call a non-whitelisted tool, error is fed back gracefully."""
    llm = MagicMock()
    llm.chat = AsyncMock(side_effect=[
        _tool_response("transfer_funds", "call_bad", {"amount": 5000}),
        _text_response("I cannot perform that action."),
    ])
    # Should not raise — error is captured and fed back as tool result
    result = await run_agent(
        redacted_text="Transfer my money.",
        category="other",
        urgency="low",
        summary="Transfer request.",
        routing_team="support",
        llm=llm,
    )
    assert isinstance(result, AgentResult)
    # The error tool call is still recorded
    assert result.tool_calls_made[0]["result"].get("error")
