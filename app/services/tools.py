"""Tool definitions (OpenAI function-calling format) and a safe executor.

The executor is the ONLY place that dispatches tool calls. It enforces:
- Only whitelisted tools can be called.
- create_ticket is the only write operation — no money-moving tools exist.
"""

import logging
from typing import Any, Optional

from app.services.mock_db import lookup_customer, get_recent_transactions, create_ticket

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tool schemas (sent to the LLM as the `tools` parameter)
# ---------------------------------------------------------------------------

TOOL_DEFINITIONS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "lookup_customer",
            "description": "Retrieve customer profile (name, account type, balance, status).",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The customer ID, e.g. CUST001.",
                    }
                },
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_transactions",
            "description": "Retrieve the most recent transactions for a customer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The customer ID.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max number of transactions to return (default 5).",
                        "default": 5,
                    },
                },
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": (
                "Create a support ticket for this complaint. "
                "This is the only write action available."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": [
                            "card_fraud", "failed_transaction", "loan_query",
                            "account_access", "service_issue", "other",
                        ],
                    },
                    "urgency": {
                        "type": "string",
                        "enum": ["low", "medium", "high", "critical"],
                    },
                    "summary": {
                        "type": "string",
                        "description": "One-sentence summary of the issue, no PII.",
                    },
                    "team": {
                        "type": "string",
                        "enum": ["fraud", "payments", "lending", "support"],
                    },
                },
                "required": ["category", "urgency", "summary", "team"],
            },
        },
    },
]

# Whitelist: only these tool names may be executed
_ALLOWED_TOOLS: set[str] = {"lookup_customer", "get_recent_transactions", "create_ticket"}


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------

def execute_tool(name: str, arguments: dict[str, Any], complaint_id: Optional[str] = None) -> Any:
    """Dispatch a single tool call safely.

    Args:
        name: Tool name as returned by the LLM.
        arguments: Parsed argument dict from the LLM tool call.
        complaint_id: Attached to create_ticket calls for traceability.

    Returns:
        Tool result (dict).

    Raises:
        ValueError: If the tool name is not whitelisted.
    """
    if name not in _ALLOWED_TOOLS:
        raise ValueError(f"Tool '{name}' is not allowed.")

    logger.info("tool_call", extra={"tool": name, "args": arguments})

    if name == "lookup_customer":
        return lookup_customer(**arguments)

    if name == "get_recent_transactions":
        return get_recent_transactions(**arguments)

    if name == "create_ticket":
        return create_ticket(**arguments, complaint_id=complaint_id)

    raise ValueError(f"Unhandled tool: {name}")  # unreachable but satisfies type checker
