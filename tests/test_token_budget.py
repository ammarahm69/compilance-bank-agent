"""Tests for token budget tracker."""

import pytest
from app.core.token_budget import TokenBudget


def test_initial_state():
    b = TokenBudget(daily_limit=1000)
    assert b.remaining == 1000
    assert b.used == 0
    assert b.exceeded is False


def test_consume_reduces_remaining():
    b = TokenBudget(daily_limit=1000)
    b.consume(300)
    assert b.used == 300
    assert b.remaining == 700


def test_budget_exceeded():
    b = TokenBudget(daily_limit=100)
    b.consume(100)
    assert b.exceeded is True
    assert b.remaining == 0


def test_remaining_never_negative():
    b = TokenBudget(daily_limit=100)
    b.consume(200)   # over-consume
    assert b.remaining == 0


def test_multiple_consumes():
    b = TokenBudget(daily_limit=500)
    b.consume(100)
    b.consume(200)
    b.consume(150)
    assert b.used == 450
    assert b.remaining == 50


def test_reset_on_new_day(monkeypatch):
    from datetime import date
    import app.core.token_budget as tb_module

    b = TokenBudget(daily_limit=1000)
    b.consume(500)
    assert b.used == 500

    # Simulate a new day
    future_date = date(2099, 1, 1)
    from datetime import datetime, timezone

    class FakeDatetime:
        @staticmethod
        def now(tz=None):
            return datetime(2099, 1, 1, tzinfo=timezone.utc)

    monkeypatch.setattr(tb_module, "datetime", FakeDatetime)
    # Force reset check
    assert b.remaining == 1000   # reset happened
