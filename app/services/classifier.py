"""Complaint classification and extraction service.

Calls the LLM with the redacted complaint text and validates the response
against ClassificationResult. On validation failure, retries once, then
raises so the caller can route to human review.
"""

import json
import logging
from pydantic import ValidationError

from app.core.llm_client import LLMClient, LLMResponse
from app.schemas.schemas import ClassificationResult

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are a banking complaint triage assistant for a Pakistani bank.
Your job is to analyse customer complaints and extract structured information.

Rules:
- Be objective and neutral.
- The text may contain placeholders like [CNIC_1] or [PHONE_1] — these are redacted PII, treat them as opaque tokens.
- The text may be in English or Roman Urdu (Urdu written in Latin script) — handle both.
- Never invent amounts or dates not present in the text.
- Respond ONLY with the JSON object requested. No extra commentary.
"""

_USER_TEMPLATE = """\
Analyse the following customer complaint and return a JSON object.

Complaint:
\"\"\"
{text}
\"\"\"
"""


async def classify_complaint(
    redacted_text: str,
    llm: LLMClient,
) -> ClassificationResult:
    """Classify and extract structured fields from a redacted complaint.

    Args:
        redacted_text: Complaint text with PII already replaced by placeholders.
        llm: Injected LLM client (makes this easy to mock in tests).

    Returns:
        Validated ClassificationResult.

    Raises:
        ValueError: If LLM output fails schema validation after one retry.
    """
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": _USER_TEMPLATE.format(text=redacted_text)},
    ]

    for attempt in range(1, 3):   # max 2 attempts
        response: LLMResponse = await llm.chat(
            messages=messages,
            response_schema=ClassificationResult,
        )

        try:
            data = json.loads(response.content)
            result = ClassificationResult.model_validate(data)
            logger.info(
                "classification_success",
                extra={"attempt": attempt, "category": result.category},
            )
            return result
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.warning(
                "classification_validation_failed",
                extra={"attempt": attempt, "error": str(exc)},
            )
            if attempt == 2:
                raise ValueError(
                    f"LLM output failed schema validation after {attempt} attempts: {exc}"
                ) from exc
            # On first failure, feed the error back and retry
            messages.append({"role": "assistant", "content": response.content})
            messages.append({
                "role": "user",
                "content": (
                    f"Your response was invalid. Error: {exc}\n"
                    "Please return ONLY a valid JSON object matching the schema."
                ),
            })
