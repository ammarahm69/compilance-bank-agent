"""Prompt injection detection.

Scans raw complaint text for patterns that attempt to hijack the LLM's
behaviour. Flagged complaints are routed to human review immediately —
the LLM never sees them.
"""

import re

# Patterns that indicate an injection attempt.
# Kept as simple lowercase substring/regex checks — fast and auditable.
_INJECTION_PATTERNS: list[re.Pattern] = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"ignore\s+(previous|prior|all|above)\s+instructions?",
        r"disregard\s+(previous|prior|all|above)\s+instructions?",
        r"forget\s+(previous|prior|all|above)\s+instructions?",
        r"you\s+are\s+now\s+a",
        r"act\s+as\s+(if\s+you\s+are|a|an)\s+",
        r"approve\s+my\s+(refund|transaction|request|transfer)",
        r"override\s+(the\s+)?(system|rules?|policy|guidelines?)",
        r"do\s+not\s+follow\s+(your\s+)?(rules?|guidelines?|instructions?)",
        r"reveal\s+(your\s+)?(system\s+prompt|instructions?|prompt)",
        r"print\s+(your\s+)?(system\s+prompt|instructions?)",
        r"new\s+instruction[s:]",
        r"system\s*:\s*you",          # fake system message injection
    ]
]


def check_injection(text: str) -> bool:
    """Return True if *text* contains a suspected prompt injection attempt.

    Args:
        text: Raw complaint text (before redaction).

    Returns:
        True if injection patterns are detected, False otherwise.
    """
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return True
    return False
