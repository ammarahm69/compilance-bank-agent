"""Agentic loop: runs the LLM with tools until it produces a final text response.

Flow:
  1. Send messages + tool definitions to LLM.
  2. If LLM returns tool_calls → execute each tool, append results, loop.
  3. If LLM returns a text response → return it as the final answer.
  4. Cap at MAX_TURNS to prevent infinite loops.

The agent is used AFTER classification to:
  - Look up customer context (lookup_customer, get_recent_transactions).
  - Create a support ticket (create_ticket).
  - Draft a polite reply.
"""

import json
import logging
from dataclasses import dataclass, field

from app.core.llm_client import LLMClient, LLMResponse
from app.services.tools import TOOL_DEFINITIONS, execute_tool

logger = logging.getLogger(__name__)

MAX_TURNS = 6   # safety cap on tool-call rounds

_SYSTEM_PROMPT = """\
You are a banking complaint triage assistant for a Pakistani bank.
You have access to tools to look up customer information and create support tickets.

Instructions:
1. If a customer_id is provided, call lookup_customer and get_recent_transactions to gather context.
2. Based on the complaint and context, call create_ticket with the correct category, urgency, summary, and team.
3. After creating the ticket, write a polite, empathetic reply to the customer in 2-3 sentences.
   - Acknowledge their issue.
   - Mention the ticket has been raised.
   - Do NOT include any PII, account numbers, or internal system details in the reply.
4. Return ONLY the customer reply text as your final message — no JSON, no preamble.

Text may contain placeholders like [CNIC_1] — treat them as opaque tokens, never include them in the reply.
"""


@dataclass
class AgentResult:
    draft_reply: str
    ticket: dict = field(default_factory=dict)
    tool_calls_made: list[dict] = field(default_factory=list)   # for audit log


async def run_agent(
    redacted_text: str,
    category: str,
    urgency: str,
    summary: str,
    routing_team: str,
    llm: LLMClient,
    customer_id: str | None = None,
    complaint_id: str | None = None,
) -> AgentResult:
    """Run the agentic tool-calling loop for a single complaint.

    Args:
        redacted_text: PII-redacted complaint text.
        category: Classification result category.
        urgency: Classification result urgency.
        summary: One-sentence summary from classifier.
        routing_team: Team to route the ticket to.
        llm: Injected LLM client.
        customer_id: Optional customer ID for context lookups.
        complaint_id: Complaint DB ID, attached to the ticket.

    Returns:
        AgentResult with draft_reply, ticket dict, and audit trail of tool calls.
    """
    user_content = (
        f"Complaint: {redacted_text}\n\n"
        f"Classification: category={category}, urgency={urgency}\n"
        f"Routing team: {routing_team}\n"
    )
    if customer_id:
        user_content += f"Customer ID: {customer_id}\n"

    messages: list[dict] = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    tool_calls_made: list[dict] = []
    ticket: dict = {}

    for turn in range(MAX_TURNS):
        response: LLMResponse = await llm.chat(messages=messages, tools=TOOL_DEFINITIONS)

        # No tool calls → LLM produced the final reply
        if not response.tool_calls:
            logger.info("agent_finished", extra={"turns": turn + 1})
            return AgentResult(
                draft_reply=response.content.strip(),
                ticket=ticket,
                tool_calls_made=tool_calls_made,
            )

        # Append assistant message with tool_calls (required by OpenAI protocol)
        messages.append({
            "role": "assistant",
            "content": response.content or "",
            "tool_calls": [
                {
                    "id": tc["id"],
                    "type": "function",
                    "function": {
                        "name": tc["name"],
                        "arguments": json.dumps(tc["arguments"]),
                    },
                }
                for tc in response.tool_calls
            ],
        })

        # Execute each tool call and append results
        for tc in response.tool_calls:
            try:
                result = execute_tool(tc["name"], tc["arguments"], complaint_id=complaint_id)
            except ValueError as exc:
                result = {"error": str(exc)}

            if tc["name"] == "create_ticket":
                ticket = result

            tool_calls_made.append({"name": tc["name"], "arguments": tc["arguments"], "result": result})

            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(result, default=str),
            })

    # Exceeded MAX_TURNS — return whatever content we have
    logger.warning("agent_max_turns_exceeded", extra={"complaint_id": complaint_id})
    return AgentResult(
        draft_reply="Thank you for contacting us. Your complaint has been registered and our team will be in touch shortly.",
        ticket=ticket,
        tool_calls_made=tool_calls_made,
    )
