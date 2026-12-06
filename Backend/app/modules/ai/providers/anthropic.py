"""Anthropic Messages API structured output adapter via forced tool use."""

from __future__ import annotations

import json
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.errors import ExternalServiceError
from app.core.http_client import external_client
from app.modules.ai.providers.base import (
    LLMInvalidOutputError,
    LLMProviderNonRetryableError,
    LLMResult,
    Message,
)

T = TypeVar("T", bound=BaseModel)


class AnthropicProvider:
    """Adapter for Anthropic Messages API using forced tool_choice structured JSON."""

    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        base_url: str = "https://api.anthropic.com",
    ) -> None:
        self._api_key = api_key
        self.model_name = model_name
        self._base_url = base_url.rstrip("/")

    def generate_structured(
        self,
        *,
        system: str,
        messages: list[Message],
        schema: type[T],
        max_output_tokens: int,
        timeout_s: float,
    ) -> LLMResult[T]:
        if not self._api_key:
            raise LLMProviderNonRetryableError(
                "provider_not_configured", "LLM_API_KEY is missing for anthropic."
            )

        tool_name = "submit_analysis"
        payload = {
            "model": self.model_name,
            "system": system,
            "max_tokens": max_output_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "tools": [
                {
                    "name": tool_name,
                    "description": "Submit the structured JSON analysis.",
                    "input_schema": schema.model_json_schema(),
                }
            ],
            "tool_choice": {"type": "tool", "name": tool_name},
        }
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
        }

        try:
            with external_client(
                base_url=self._base_url, headers=headers, timeout_s=timeout_s
            ) as c:
                resp = c.post("/v1/messages", json=payload)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ExternalServiceError("Anthropic request timed out or failed.") from exc

        if resp.status_code == 429 or resp.status_code >= 500:
            raise ExternalServiceError(f"Anthropic returned HTTP {resp.status_code}.")
        if resp.status_code >= 400:
            raise LLMProviderNonRetryableError(
                "provider_error", f"Anthropic rejected request ({resp.status_code})."
            )

        try:
            body = resp.json()
            blocks = body.get("content", [])
            tool_block = next(
                (b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"),
                None,
            )
            if tool_block is None or "input" not in tool_block:
                raise ValueError("No tool_use block found in Anthropic response.")
            raw_input = tool_block["input"]
            raw_text = json.dumps(raw_input)
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMInvalidOutputError("Unexpected Anthropic response payload.") from exc

        usage = body.get("usage") if isinstance(body, dict) else {}
        in_tokens = int(usage.get("input_tokens") or 0) if isinstance(usage, dict) else 0
        out_tokens = int(usage.get("output_tokens") or 0) if isinstance(usage, dict) else 0

        try:
            parsed = schema.model_validate(raw_input)
        except ValidationError as exc:
            raise LLMInvalidOutputError(str(exc), raw_text=raw_text) from exc

        return LLMResult(
            parsed=parsed,
            raw_text=raw_text,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
        )
