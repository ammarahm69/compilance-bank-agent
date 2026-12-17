"""Abstract LLM client interface and concrete implementations.

Provider is selected via config: LLM_PROVIDER=openrouter|azure_openai.
Business logic only ever calls LLMClient.chat() — no provider details leak out.
"""

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any, Optional, Type

from openai import AsyncOpenAI, AsyncAzureOpenAI, APIError, RateLimitError
from pydantic import BaseModel
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)

from app.core.config import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Message type alias
# ---------------------------------------------------------------------------

Message = dict[str, Any]   # {"role": "user"|"system"|"assistant", "content": str}


# ---------------------------------------------------------------------------
# Token usage tracker (per-call, logged; budget enforced in Phase 6)
# ---------------------------------------------------------------------------

class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


# ---------------------------------------------------------------------------
# LLM response wrapper
# ---------------------------------------------------------------------------

class LLMResponse(BaseModel):
    content: str                          # raw text content
    usage: TokenUsage = TokenUsage()
    tool_calls: list[dict] = []           # populated when model calls a tool
    latency_ms: int = 0


# ---------------------------------------------------------------------------
# Abstract interface
# ---------------------------------------------------------------------------

class LLMClient(ABC):
    """Provider-agnostic LLM interface. All business logic depends only on this."""

    @abstractmethod
    async def chat(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        response_schema: Optional[Type[BaseModel]] = None,
    ) -> LLMResponse:
        """Send a chat request and return a structured response.

        Args:
            messages: Conversation history in OpenAI message format.
            tools: Optional list of tool definitions (OpenAI function-calling format).
            response_schema: If provided, request JSON output and validate against schema.

        Returns:
            LLMResponse with content, usage stats, and any tool calls.
        """


# ---------------------------------------------------------------------------
# OpenRouter implementation
# ---------------------------------------------------------------------------

class OpenRouterClient(LLMClient):
    """OpenRouter via the OpenAI-compatible SDK.

    OpenRouter requires:
      - base_url = https://openrouter.ai/api/v1
      - HTTP-Referer header  (site_url)
      - X-Title header       (site_name)
    """

    def __init__(self) -> None:
        self._client = AsyncOpenAI(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            timeout=settings.llm_timeout_seconds,
            default_headers={
                "HTTP-Referer": settings.openrouter_site_url,
                "X-Title": settings.openrouter_site_name,
            },
        )
        self._model = settings.openrouter_model

    @retry(
        retry=retry_if_exception_type((RateLimitError, APIError)),
        stop=stop_after_attempt(settings.llm_max_retries + 1),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def chat(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        response_schema: Optional[Type[BaseModel]] = None,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
        }

        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        if response_schema:
            # Request strict JSON matching the schema
            kwargs["response_format"] = {"type": "json_object"}
            # Inject schema description into the last user message
            schema_hint = (
                f"\n\nRespond ONLY with valid JSON matching this schema:\n"
                f"{json.dumps(response_schema.model_json_schema(), indent=2)}"
            )
            messages = list(messages)
            messages[-1] = {
                **messages[-1],
                "content": messages[-1]["content"] + schema_hint,
            }
            kwargs["messages"] = messages

        t0 = time.monotonic()
        response = await self._client.chat.completions.create(**kwargs)
        latency_ms = int((time.monotonic() - t0) * 1000)

        choice = response.choices[0]
        usage = TokenUsage(
            prompt_tokens=response.usage.prompt_tokens if response.usage else 0,
            completion_tokens=response.usage.completion_tokens if response.usage else 0,
            total_tokens=response.usage.total_tokens if response.usage else 0,
        )

        # Log token usage per call
        logger.info(
            "llm_call",
            extra={
                "model": self._model,
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
                "latency_ms": latency_ms,
            },
        )

        # Collect tool calls if present
        tool_calls = []
        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                tool_calls.append({
                    "id": tc.id,
                    "name": tc.function.name,
                    "arguments": json.loads(tc.function.arguments),
                })

        return LLMResponse(
            content=choice.message.content or "",
            usage=usage,
            tool_calls=tool_calls,
            latency_ms=latency_ms,
        )


# ---------------------------------------------------------------------------
# Azure OpenAI stub
# ---------------------------------------------------------------------------

class AzureOpenAIClient(LLMClient):
    """Azure OpenAI — configure via AZURE_OPENAI_* env vars.

    TODO (Phase 3 extension): identical retry/logging logic as OpenRouterClient.
    Swap LLM_PROVIDER=azure_openai in .env to activate.
    """

    def __init__(self) -> None:
        self._client = AsyncAzureOpenAI(
            api_key=settings.azure_openai_api_key,
            azure_endpoint=settings.azure_openai_endpoint,
            api_version=settings.azure_openai_api_version,
        )
        self._deployment = settings.azure_openai_deployment

    async def chat(
        self,
        messages: list[Message],
        tools: Optional[list[dict]] = None,
        response_schema: Optional[Type[BaseModel]] = None,
    ) -> LLMResponse:
        raise NotImplementedError(
            "AzureOpenAIClient is a stub. "
            "Set LLM_PROVIDER=openrouter or implement this method."
        )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def get_llm_client() -> LLMClient:
    """Return the configured LLM client. Called once at startup or per-request."""
    if settings.llm_provider == "azure_openai":
        return AzureOpenAIClient()
    return OpenRouterClient()
