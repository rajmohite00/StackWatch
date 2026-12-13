"""OpenAI-compatible Chat Completions structured JSON provider adapter."""

from __future__ import annotations

import json
from typing import Any, TypeVar

import httpx
import structlog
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
logger = structlog.get_logger(__name__)


def _enforce_strict_schema(node: Any) -> Any:
    if isinstance(node, dict):
        out = {k: _enforce_strict_schema(v) for k, v in node.items()}
        if out.get("type") == "object" or "properties" in out:
            out["additionalProperties"] = False
            props = out.get("properties")
            if isinstance(props, dict):
                out["required"] = list(props.keys())
        return out
    if isinstance(node, list):
        return [_enforce_strict_schema(item) for item in node]
    return node


class OpenAICompatibleProvider:
    """Adapter for OpenAI and OpenAI-compatible gateways using strict json_schema."""

    name = "openai_compatible"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        base_url: str = "https://api.openai.com/v1",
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
                "provider_not_configured", "LLM_API_KEY is missing for openai_compatible."
            )

        json_schema = _enforce_strict_schema(schema.model_json_schema())
        use_json_object = "groq.com" in self._base_url.lower()
        sys_prompt = system
        if use_json_object:
            sys_prompt = (
                f"{system}\n\nReturn ONLY valid JSON matching this JSON schema:\n"
                f"{json.dumps(json_schema)}"
            )
            response_format: dict[str, Any] = {"type": "json_object"}
        else:
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": json_schema,
                },
            }

        payload = {
            "model": self.model_name,
            "messages": [{"role": "system", "content": sys_prompt}]
            + [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": max_output_tokens,
            "temperature": 0.1,
            "response_format": response_format,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}

        try:
            with external_client(
                base_url=self._base_url, headers=headers, timeout_s=timeout_s
            ) as c:
                resp = c.post("/chat/completions", json=payload)
                if (
                    resp.status_code == 404
                    and "model_not_found" in resp.text
                    and "groq.com" in self._base_url.lower()
                ):
                    models_resp = c.get("/models")
                    if models_resp.status_code == 200:
                        available = [
                            str(m.get("id", ""))
                            for m in (models_resp.json().get("data") or [])
                            if isinstance(m, dict)
                            and not any(
                                skip in str(m.get("id", "")).lower()
                                for skip in (
                                    "whisper",
                                    "guard",
                                    "tts",
                                    "playai",
                                    "distil",
                                    "orpheus",
                                    "safeguard",
                                )
                            )
                        ]
                        preferred = [
                            m
                            for m in available
                            if any(
                                p in m.lower()
                                for p in ("llama-3.1-8b", "llama-3.3", "gpt-oss", "qwen")
                            )
                        ]
                        if preferred or available:
                            payload["model"] = (preferred or available)[0]
                            resp = c.post("/chat/completions", json=payload)
                if resp.status_code in (400, 413) and any(
                    k in resp.text for k in ("context_length_exceeded", "too large")
                ):
                    for msg in payload["messages"]:
                        if msg.get("role") == "user" and len(str(msg.get("content", ""))) > 16000:
                            text = str(msg["content"])
                            msg["content"] = text[:12000] + "\n...\n" + text[-4000:]
                    payload["max_tokens"] = min(int(payload.get("max_tokens", 2000)), 2000)
                    resp = c.post("/chat/completions", json=payload)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ExternalServiceError("LLM provider request timed out or failed.") from exc

        if resp.status_code == 429 or resp.status_code >= 500:
            raise ExternalServiceError(f"LLM provider returned HTTP {resp.status_code}.")
        if resp.status_code >= 400:
            logger.warning(
                "ai.provider_rejected",
                status=resp.status_code,
                model=self.model_name,
                base_url=self._base_url,
                body=resp.text[:500],
            )
            raise LLMProviderNonRetryableError(
                "provider_error",
                f"LLM provider rejected request ({resp.status_code}): {resp.text[:200]}",
            )

        try:
            body = resp.json()
            raw_content = str(body["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMInvalidOutputError("Unexpected OpenAI-compatible response shape.") from exc

        usage = body.get("usage") if isinstance(body, dict) else {}
        in_tokens = int(usage.get("prompt_tokens") or 0) if isinstance(usage, dict) else 0
        out_tokens = int(usage.get("completion_tokens") or 0) if isinstance(usage, dict) else 0

        try:
            parsed_json = json.loads(raw_content)
            parsed = schema.model_validate(parsed_json)
        except (ValueError, ValidationError) as exc:
            raise LLMInvalidOutputError(str(exc), raw_text=raw_content) from exc

        return LLMResult(
            parsed=parsed,
            raw_text=raw_content,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
        )
