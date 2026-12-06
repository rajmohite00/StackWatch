"""LLM provider protocol, shared types, error classes, and provider factory."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel

from app.core.config import Settings

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class Message:
    """Single chat message passed to an LLM provider."""

    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class LLMResult[T: BaseModel]:
    """Validated structured response plus raw output and token usage."""

    parsed: T
    raw_text: str
    input_tokens: int
    output_tokens: int


class LLMInvalidOutputError(Exception):
    """Raised when provider output is malformed JSON or fails Pydantic validation."""

    def __init__(self, message: str, *, raw_text: str = "") -> None:
        super().__init__(message)
        self.raw_text = raw_text


class LLMProviderNonRetryableError(Exception):
    """Raised on permanent 4xx provider errors (not 429) that must not be retried."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class LLMProvider(Protocol):
    """Provider-independent interface for structured JSON generation."""

    name: str
    model_name: str

    def generate_structured(
        self,
        *,
        system: str,
        messages: list[Message],
        schema: type[T],
        max_output_tokens: int,
        timeout_s: float,
    ) -> LLMResult[T]: ...


def get_llm_provider(settings: Settings) -> LLMProvider:
    """Instantiate the configured LLM provider adapter."""
    from app.modules.ai.providers.anthropic import AnthropicProvider
    from app.modules.ai.providers.fake import FakeLLMProvider
    from app.modules.ai.providers.openai_compatible import OpenAICompatibleProvider

    provider_name = settings.llm_provider.strip().lower()
    if provider_name == "fake":
        return FakeLLMProvider(model_name=settings.llm_model.strip() or "stackwatch-fake-v1")
    if provider_name == "openai_compatible":
        return OpenAICompatibleProvider(
            api_key=settings.llm_api_key.get_secret_value(),
            model_name=settings.llm_model.strip() or "gpt-4o-mini",
            base_url=settings.llm_base_url.strip() or "https://api.openai.com/v1",
        )
    if provider_name == "anthropic":
        return AnthropicProvider(
            api_key=settings.llm_api_key.get_secret_value(),
            model_name=settings.llm_model.strip() or "claude-3-5-sonnet-latest",
            base_url=settings.llm_base_url.strip() or "https://api.anthropic.com",
        )
    raise LLMProviderNonRetryableError(
        "provider_not_configured",
        f"Unsupported LLM_PROVIDER '{settings.llm_provider}'.",
    )
