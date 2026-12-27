"""xAI / Grok provider using xAI's OpenAI-compatible REST & SSE API (https://api.x.ai/v1).

Real implementation (no stubs):
- Supports generate(), stream(), stream_events(), and generate_with_tools().
- Extracts exact prompt/completion/cached/reasoning token usage.
- Classifies HTTP 401/403/429/5xx cleanly via LLMProviderError so the shared
  circuit breaker & multi-provider failover work seamlessly across all 4 providers.
- Never logs or exposes XAI_API_KEY.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from backend.app.ai.llm.base import LLMProvider
from backend.app.ai.llm.exceptions import LLMProviderError
from backend.app.ai.llm.schemas import (
    LLMGeneration,
    LLMMessage,
    LLMStreamChunk,
    LLMToolResponse,
    LLMUsage,
    ToolDefinition,
)
from backend.app.ai.tools.contracts import ToolCall


def _normalize_xai_usage(payload: dict[str, Any], fallback_model: str, *, tool_calls: int = 0) -> LLMUsage:
    raw_usage = payload.get("usage")
    usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
    input_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    in_details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
    out_details = usage.get("completion_tokens_details") or usage.get("output_tokens_details") or {}
    cached_in = int(in_details.get("cached_tokens") or 0) if isinstance(in_details, dict) else 0
    reasoning = int(out_details.get("reasoning_tokens") or 0) if isinstance(out_details, dict) else 0
    return LLMUsage(
        provider="xai",
        model=str(payload.get("model") or fallback_model),
        input_tokens=input_tokens,
        cached_input_tokens=min(cached_in, input_tokens),
        output_tokens=output_tokens,
        reasoning_tokens=reasoning,
        tool_calls=max(tool_calls, 0),
        provider_request_id=payload.get("id"),
    )


def _raise_for_xai_status(resp: httpx.Response, model: str) -> None:
    if resp.status_code < 400:
        return
    status = resp.status_code
    if status == 402:
        raise LLMProviderError(
            f"xAI billing/credit quota exhausted (402 payment required / spending-limit) for model {model}"
        )
    if status in (401, 403):
        raise LLMProviderError(f"xAI authentication error ({status}) for model {model}")
    if status == 429:
        raise LLMProviderError(f"xAI rate limit / quota exceeded (429) for model {model}")
    raise LLMProviderError(f"xAI provider HTTP {status} for model {model}")


def _to_xai_messages(system_instruction: str, messages: list[LLMMessage]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if system_instruction:
        out.append({"role": "system", "content": system_instruction})
    for msg in messages:
        entry: dict[str, Any] = {"role": msg.role, "content": msg.content or ""}
        if msg.tool_calls:
            entry["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": json.dumps(tc.arguments or {})},
                }
                for tc in msg.tool_calls
            ]
        if msg.tool_call_id:
            entry["tool_call_id"] = msg.tool_call_id
        out.append(entry)
    return out


class XAIProvider(LLMProvider):
    """Real xAI / Grok provider targeting https://api.x.ai/v1/chat/completions."""

    name = "xai"
    supports_tool_calling = True

    def __init__(
        self,
        api_key: str | None,
        model: str = "grok-4.3",
        temperature: float = 0.2,
        max_tokens: int = 800,
        timeout_seconds: float = 60.0,
        base_url: str = "https://api.x.ai/v1",
    ) -> None:
        self._api_key = (api_key or "").strip()
        self._model = model
        self.model_id = model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._timeout_seconds = timeout_seconds
        self._base_url = (base_url or "https://api.x.ai/v1").rstrip("/")

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise LLMProviderError("XAI_API_KEY is not configured")
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def generate(self, *, system_instruction: str, prompt: str) -> LLMGeneration:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                resp = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"xAI network error: {type(exc).__name__}") from exc
        _raise_for_xai_status(resp, self._model)
        data = resp.json()
        choices = data.get("choices") or []
        content = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
        usage = _normalize_xai_usage(data, self._model)
        return LLMGeneration(
            content=str(content),
            provider="xai",
            model=usage.model,
            token_usage=usage.as_token_usage(),
            usage=usage,
        )

    async def stream(self, *, system_instruction: str, prompt: str) -> AsyncIterator[str]:
        async for chunk in self.stream_events(system_instruction=system_instruction, prompt=prompt):
            if chunk.content:
                yield chunk.content

    async def stream_events(
        self,
        *,
        system_instruction: str,
        prompt: str,
    ) -> AsyncIterator[LLMStreamChunk]:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        final_usage: LLMUsage | None = None
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                ) as resp:
                    if resp.status_code >= 400:
                        await resp.aread()
                        _raise_for_xai_status(resp, self._model)
                    async for raw_line in resp.aiter_lines():
                        line = raw_line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        body = line[5:].strip()
                        if body == "[DONE]":
                            break
                        try:
                            event = json.loads(body)
                        except ValueError:
                            continue
                        if isinstance(event.get("usage"), dict):
                            final_usage = _normalize_xai_usage(event, self._model)
                        choices = event.get("choices") or []
                        if choices:
                            delta = (choices[0].get("delta") or {}).get("content")
                            if isinstance(delta, str) and delta:
                                yield LLMStreamChunk(content=delta)
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"xAI stream error: {type(exc).__name__}") from exc
        if final_usage is not None:
            yield LLMStreamChunk(usage=final_usage)

    async def generate_with_tools(
        self,
        *,
        system_instruction: str,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMToolResponse:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": _to_xai_messages(system_instruction, messages),
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters_schema,
                    },
                }
                for t in tools
            ]
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                resp = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"xAI tool-calling error: {type(exc).__name__}") from exc
        _raise_for_xai_status(resp, self._model)
        data = resp.json()
        choices = data.get("choices") or []
        msg = (choices[0].get("message") or {}) if choices else {}
        content = msg.get("content") or ""
        calls: list[ToolCall] = []
        for raw_tc in msg.get("tool_calls") or []:
            fn = raw_tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except (TypeError, ValueError):
                parsed = {}
            calls.append(
                ToolCall(
                    id=str(raw_tc.get("id") or ""),
                    name=str(fn.get("name") or ""),
                    arguments=parsed,
                )
            )
        usage = _normalize_xai_usage(data, self._model, tool_calls=len(calls))
        return LLMToolResponse(
            content=str(content),
            tool_calls=tuple(calls),
            provider="xai",
            model=usage.model,
            token_usage=usage.as_token_usage(),
            usage=usage,
        )
