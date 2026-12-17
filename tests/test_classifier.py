"""Tests for LLMClient abstraction and classifier service."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock

from app.core.llm_client import LLMResponse, TokenUsage
from app.services.classifier import classify_complaint
from app.schemas.schemas import ClassificationResult


def _make_llm(content: str) -> MagicMock:
    """Return a mock LLMClient whose chat() returns *content*."""
    llm = MagicMock()
    llm.chat = AsyncMock(return_value=LLMResponse(
        content=content,
        usage=TokenUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150),
    ))
    return llm


_VALID_RESPONSE = json.dumps({
    "category": "card_fraud",
    "urgency": "high",
    "sentiment": "angry",
    "amount": 15000.0,
    "complaint_date": "2024-01-15",
    "summary": "Customer reports unauthorized card transaction of PKR 15000.",
})

_VALID_NO_AMOUNT = json.dumps({
    "category": "account_access",
    "urgency": "medium",
    "sentiment": "frustrated",
    "amount": None,
    "complaint_date": None,
    "summary": "Customer cannot log into mobile banking app.",
})


# ---------------------------------------------------------------------------
# Classifier tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_classify_valid_response():
    llm = _make_llm(_VALID_RESPONSE)
    result = await classify_complaint("Some redacted complaint text.", llm)
    assert isinstance(result, ClassificationResult)
    assert result.category == "card_fraud"
    assert result.urgency == "high"
    assert result.sentiment == "angry"
    assert result.amount == 15000.0


@pytest.mark.asyncio
async def test_classify_no_amount():
    llm = _make_llm(_VALID_NO_AMOUNT)
    result = await classify_complaint("Cannot login to app.", llm)
    assert result.category == "account_access"
    assert result.amount is None
    assert result.complaint_date is None


@pytest.mark.asyncio
async def test_classify_retries_on_bad_json():
    """First call returns garbage, second call returns valid JSON — should succeed."""
    llm = MagicMock()
    llm.chat = AsyncMock(side_effect=[
        LLMResponse(content="not valid json at all"),
        LLMResponse(content=_VALID_RESPONSE),
    ])
    result = await classify_complaint("Some complaint.", llm)
    assert result.category == "card_fraud"
    assert llm.chat.call_count == 2


@pytest.mark.asyncio
async def test_classify_raises_after_two_failures():
    """Both attempts return invalid JSON — should raise ValueError."""
    llm = _make_llm("still not json")
    llm.chat = AsyncMock(return_value=LLMResponse(content="bad json"))
    with pytest.raises(ValueError, match="schema validation"):
        await classify_complaint("Some complaint.", llm)


@pytest.mark.asyncio
async def test_classify_invalid_enum_value():
    """LLM returns wrong enum value — should fail validation and raise."""
    bad = json.dumps({
        "category": "unknown_category",
        "urgency": "high",
        "sentiment": "angry",
        "amount": None,
        "complaint_date": None,
        "summary": "Test summary.",
    })
    llm = MagicMock()
    llm.chat = AsyncMock(return_value=LLMResponse(content=bad))
    with pytest.raises(ValueError):
        await classify_complaint("Some complaint.", llm)


@pytest.mark.asyncio
async def test_classify_all_categories():
    """Smoke-test each valid category value."""
    categories = [
        "card_fraud", "failed_transaction", "loan_query",
        "account_access", "service_issue", "other",
    ]
    for cat in categories:
        payload = json.dumps({
            "category": cat,
            "urgency": "low",
            "sentiment": "neutral",
            "amount": None,
            "complaint_date": None,
            "summary": f"Test complaint for {cat}.",
        })
        llm = _make_llm(payload)
        result = await classify_complaint("text", llm)
        assert result.category == cat


# ---------------------------------------------------------------------------
# Schema validation tests
# ---------------------------------------------------------------------------

def test_classification_result_valid():
    r = ClassificationResult(
        category="loan_query",
        urgency="low",
        sentiment="neutral",
        amount=50000.0,
        complaint_date="2024-03-01",
        summary="Customer enquires about loan repayment schedule.",
    )
    assert r.category == "loan_query"


def test_classification_result_invalid_sentiment():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ClassificationResult(
            category="other",
            urgency="low",
            sentiment="happy",   # not in allowed pattern
            summary="Test.",
        )


def test_classification_result_summary_too_long():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ClassificationResult(
            category="other",
            urgency="low",
            sentiment="neutral",
            summary="x" * 121,   # exceeds max_length=120
        )
