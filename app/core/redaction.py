"""PII redaction module.

Scans complaint text for Pakistani-specific PII and replaces each match
with a numbered placeholder (e.g. [CNIC_1], [PHONE_1]).

The reverse mapping is returned in RedactionResult and kept only in memory —
it is never persisted or sent to the LLM.
"""

import re
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Regex patterns  (order matters: more-specific patterns first)
# ---------------------------------------------------------------------------

_PATTERNS: list[tuple[str, str]] = [
    # Pakistani CNIC: 35202-1234567-1
    ("CNIC",    r"\b\d{5}-\d{7}-\d\b"),

    # Pakistani IBAN: PK + 2 check digits + 4 bank code + 16 digits
    ("IBAN",    r"\bPK\d{2}[A-Z]{4}\d{16}\b"),

    # Card numbers: 13–19 digits, optionally space/dash separated in groups of 4
    ("CARD",    r"\b(?:\d{4}[\s\-]){3}\d{4}\b|\b\d{13,19}\b"),

    # Pakistani mobile: 03xx-xxxxxxx | 03xxxxxxxxx | +923xxxxxxxxx
    ("PHONE",   r"(?:\+92|0)3\d{2}[\s\-]?\d{7}\b"),

    # Email
    ("EMAIL",   r"\b[\w.+-]+@[\w-]+\.[a-zA-Z]{2,}\b"),

    # Generic account number: standalone 8–16 digit string not already replaced
    ("ACCOUNT", r"\b\d{8,16}\b"),
]

_COMPILED: list[tuple[str, re.Pattern]] = [
    (label, re.compile(pattern, re.IGNORECASE))
    for label, pattern in _PATTERNS
]


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class RedactionResult:
    redacted_text: str
    mapping: dict[str, str] = field(default_factory=dict)   # placeholder → original
    redaction_count: int = 0


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def redact(text: str) -> RedactionResult:
    """Replace PII in *text* with placeholders and return a RedactionResult.

    Args:
        text: Raw complaint text that may contain PII.

    Returns:
        RedactionResult with redacted_text, the reverse mapping, and a count.
    """
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    result = text

    for label, pattern in _COMPILED:
        def _replace(m: re.Match, _label: str = label) -> str:
            original = m.group(0)
            # Check if this exact original was already mapped to avoid duplicates
            for placeholder, value in mapping.items():
                if value == original:
                    return placeholder
            counters[_label] = counters.get(_label, 0) + 1
            placeholder = f"[{_label}_{counters[_label]}]"
            mapping[placeholder] = original
            return placeholder

        result = pattern.sub(_replace, result)

    return RedactionResult(
        redacted_text=result,
        mapping=mapping,
        redaction_count=len(mapping),
    )


def restore(redacted_text: str, mapping: dict[str, str]) -> str:
    """Reverse a redaction using the in-memory mapping.

    Args:
        redacted_text: Text containing placeholders.
        mapping: The mapping returned by :func:`redact`.

    Returns:
        Original text with placeholders replaced by real values.
    """
    result = redacted_text
    for placeholder, original in mapping.items():
        result = result.replace(placeholder, original)
    return result
