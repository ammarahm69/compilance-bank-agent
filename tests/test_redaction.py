"""Unit tests for the PII redaction module.

Covers: each PII type individually, mixed PII in one string,
duplicate values, Roman Urdu text, and the restore() function.
"""

import pytest
from app.core.redaction import redact, restore


# ---------------------------------------------------------------------------
# Individual PII types
# ---------------------------------------------------------------------------

def test_cnic_standard():
    r = redact("My CNIC is 35202-1234567-1 please verify.")
    assert "35202-1234567-1" not in r.redacted_text
    assert "[CNIC_1]" in r.redacted_text
    assert r.mapping["[CNIC_1]"] == "35202-1234567-1"


def test_cnic_no_false_positive():
    r = redact("Reference number 12345 is fine.")
    assert r.redaction_count == 0


def test_iban():
    r = redact("Transfer to PK36SCBL0000001123456702 immediately.")
    assert "PK36SCBL0000001123456702" not in r.redacted_text
    assert "[IBAN_1]" in r.redacted_text


def test_card_spaced():
    r = redact("Card: 4111 1111 1111 1111 was used.")
    assert "4111 1111 1111 1111" not in r.redacted_text
    assert "[CARD_1]" in r.redacted_text


def test_card_dashed():
    r = redact("Card 4111-1111-1111-1111 declined.")
    assert "4111-1111-1111-1111" not in r.redacted_text


def test_phone_local():
    r = redact("Call me at 0300-1234567 anytime.")
    assert "0300-1234567" not in r.redacted_text
    assert "[PHONE_1]" in r.redacted_text


def test_phone_international():
    r = redact("Whatsapp: +923001234567")
    assert "+923001234567" not in r.redacted_text
    assert "[PHONE_1]" in r.redacted_text


def test_phone_no_separator():
    r = redact("My number is 03451234567.")
    assert "03451234567" not in r.redacted_text


def test_email():
    r = redact("Email me at user.name+tag@example.com for help.")
    assert "user.name+tag@example.com" not in r.redacted_text
    assert "[EMAIL_1]" in r.redacted_text


def test_account_number():
    r = redact("Account 1234567890 was debited.")
    assert "1234567890" not in r.redacted_text
    assert "[ACCOUNT_1]" in r.redacted_text


# ---------------------------------------------------------------------------
# Mixed PII
# ---------------------------------------------------------------------------

def test_multiple_pii_types():
    text = (
        "CNIC 35202-1234567-1, phone 0300-1234567, "
        "email test@bank.com, IBAN PK36SCBL0000001123456702."
    )
    r = redact(text)
    assert "35202-1234567-1" not in r.redacted_text
    assert "0300-1234567" not in r.redacted_text
    assert "test@bank.com" not in r.redacted_text
    assert "PK36SCBL0000001123456702" not in r.redacted_text
    assert r.redaction_count == 4


def test_multiple_phones():
    r = redact("Call 0300-1234567 or 0321-7654321.")
    assert "[PHONE_1]" in r.redacted_text
    assert "[PHONE_2]" in r.redacted_text
    assert r.redaction_count == 2


def test_duplicate_value_same_placeholder():
    """Same PII value appearing twice should reuse the same placeholder."""
    r = redact("CNIC 35202-1234567-1 and again 35202-1234567-1.")
    assert r.redacted_text.count("[CNIC_1]") == 2
    assert r.redaction_count == 1


# ---------------------------------------------------------------------------
# Roman Urdu / mixed language
# ---------------------------------------------------------------------------

def test_roman_urdu_with_pii():
    text = "Mera account 1234567890 se paise gaye, CNIC 35202-9876543-2 hai meri."
    r = redact(text)
    assert "1234567890" not in r.redacted_text
    assert "35202-9876543-2" not in r.redacted_text
    # Non-PII Roman Urdu words preserved
    assert "Mera" in r.redacted_text
    assert "paise" in r.redacted_text


def test_roman_urdu_no_pii():
    text = "Mujhe apna password reset karna hai, app kaam nahi kar rahi."
    r = redact(text)
    assert r.redaction_count == 0
    assert r.redacted_text == text


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------

def test_restore_roundtrip():
    original = "CNIC 35202-1234567-1, email foo@bar.com"
    r = redact(original)
    restored = restore(r.redacted_text, r.mapping)
    assert restored == original


def test_restore_empty_mapping():
    text = "No PII here."
    r = redact(text)
    assert restore(r.redacted_text, r.mapping) == text


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

def test_empty_string():
    r = redact("")
    assert r.redacted_text == ""
    assert r.redaction_count == 0


def test_only_whitespace():
    r = redact("   \n\t  ")
    assert r.redaction_count == 0


def test_pii_at_start_and_end():
    r = redact("35202-1234567-1 is my CNIC and email is foo@bar.com")
    assert r.redacted_text.startswith("[CNIC_1]")
    assert r.redacted_text.endswith("[EMAIL_1]")
