"""Tests for approval rules."""

import pytest
from app.services.approval_rules import needs_human_approval


def test_card_fraud_requires_human():
    ok, reason = needs_human_approval("card_fraud", "low", 100.0, False)
    assert ok is True
    assert "card_fraud" in reason


def test_critical_urgency_requires_human():
    ok, reason = needs_human_approval("service_issue", "critical", 100.0, False)
    assert ok is True
    assert "critical" in reason


def test_high_amount_requires_human():
    ok, reason = needs_human_approval("failed_transaction", "medium", 999_999.0, False)
    assert ok is True
    assert "exceeds_threshold" in reason


def test_injection_requires_human():
    ok, reason = needs_human_approval("other", "low", None, True)
    assert ok is True
    assert "injection" in reason


def test_low_risk_auto_resolves():
    ok, reason = needs_human_approval("service_issue", "low", 500.0, False)
    assert ok is False
    assert reason == "auto_resolvable"


def test_medium_amount_below_threshold_auto_resolves():
    ok, reason = needs_human_approval("failed_transaction", "medium", 4_999.0, False)
    assert ok is False


def test_amount_exactly_at_threshold_auto_resolves():
    # threshold is 5000 — equal is NOT above, so auto-resolve
    ok, _ = needs_human_approval("failed_transaction", "medium", 5_000.0, False)
    assert ok is False


def test_amount_above_threshold_requires_human():
    ok, _ = needs_human_approval("failed_transaction", "medium", 5_001.0, False)
    assert ok is True


def test_none_amount_auto_resolves():
    ok, _ = needs_human_approval("loan_query", "low", None, False)
    assert ok is False
