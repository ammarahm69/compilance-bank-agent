"""Integration tests for POST /complaints and GET /complaints/{id}."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock

from app.core.llm_client import get_llm_client, LLMResponse, TokenUsage
from app.main import app

_VALID_LLM_RESPONSE = json.dumps({
    "category": "failed_transaction",
    "urgency": "medium",
    "sentiment": "frustrated",
    "amount": 5000.0,
    "complaint_date": None,
    "summary": "Customer reports a failed ATM transaction.",
})


def _mock_llm():
    llm = MagicMock()
    llm.chat = AsyncMock(return_value=LLMResponse(
        content=_VALID_LLM_RESPONSE,
        usage=TokenUsage(prompt_tokens=80, completion_tokens=40, total_tokens=120),
    ))
    return llm


@pytest.fixture(autouse=True)
def override_llm():
    mock = _mock_llm()
    app.dependency_overrides[get_llm_client] = lambda: mock
    yield mock
    app.dependency_overrides.pop(get_llm_client, None)


@pytest.mark.asyncio
async def test_submit_complaint_success(client):
    response = await client.post("/complaints", json={
        "text": "My ATM transaction of Rs 5000 failed but money was deducted.",
        "customer_id": "CUST001",
    })
    assert response.status_code == 201
    data = response.json()
    assert data["category"] == "failed_transaction"
    assert data["urgency"] == "medium"
    assert data["sentiment"] == "frustrated"
    assert data["amount"] == 5000.0
    assert data["injection_flagged"] is False
    assert "id" in data


@pytest.mark.asyncio
async def test_submit_complaint_pii_not_in_response(client):
    """Raw PII in the complaint text must not appear in the API response fields."""
    response = await client.post("/complaints", json={
        "text": "My CNIC is 35202-1234567-1 and my card 4111 1111 1111 1111 was charged.",
    })
    assert response.status_code == 201
    data = response.json()
    # Summary and other LLM fields come from redacted text — no raw PII
    assert "35202-1234567-1" not in str(data)
    assert "4111 1111 1111 1111" not in str(data)


@pytest.mark.asyncio
async def test_submit_complaint_text_too_short(client):
    response = await client.post("/complaints", json={"text": "short"})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_complaint_found(client):
    post = await client.post("/complaints", json={
        "text": "My ATM transaction of Rs 5000 failed but money was deducted.",
    })
    complaint_id = post.json()["id"]
    get = await client.get(f"/complaints/{complaint_id}")
    assert get.status_code == 200
    assert get.json()["id"] == complaint_id


@pytest.mark.asyncio
async def test_get_complaint_not_found(client):
    response = await client.get("/complaints/nonexistent-id")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_submit_llm_failure_routes_to_human(client):
    """When LLM fails validation twice, complaint should require human review."""
    from app.core.llm_client import get_llm_client
    bad_llm = MagicMock()
    bad_llm.chat = AsyncMock(return_value=LLMResponse(content="not json"))
    app.dependency_overrides[get_llm_client] = lambda: bad_llm

    response = await client.post("/complaints", json={
        "text": "Something went wrong with my account please help me out.",
    })
    assert response.status_code == 201
    data = response.json()
    assert data["requires_human"] is True
    assert data["status"] == "awaiting_approval"
