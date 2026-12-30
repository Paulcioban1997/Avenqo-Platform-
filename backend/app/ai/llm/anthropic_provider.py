from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, cast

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


def _normalize_anthropic_usage(response, fallback_model: str, *, tool_calls: int = 0) -> LLMUsage:
    raw = getattr(response, "usage", None)
    cached_tokens = int(getattr(raw, "cache_read_input_tokens", 0) or 0)
    creation_tokens = int(getattr(raw, "cache_creation_input_tokens", 0) or 0)
    cache_creation = getattr(raw, "cache_creation", None)
    creation_1h = min(int(getattr(cache_creation, "ephemeral_1h_input_tokens", 0) or 0), creation_tokens)
    uncached_tokens = int(getattr(raw, "input_tokens", 0) or 0)
    return LLMUsage(
        provider="anthropic",
        model=getattr(response, "model", None) or fallback_model,
        input_tokens=uncached_tokens + cached_tokens + creation_tokens,
        cached_input_tokens=cached_tokens,
        cache_creation_input_tokens=creation_tokens,
        cache_creation_1h_input_tokens=creation_1h,
        output_tokens=int(getattr(raw, "output_tokens", 0) or 0),
        tool_calls=max(tool_calls, 0),
        provider_request_id=getattr(response, "id", None),
    )


def _anthropic_error_usage(exc: Exception, fallback_model: str) -> LLMUsage | None:
    response = getattr(exc, "response", None)
    source = response if getattr(response, "usage", None) is not None else exc
    if getattr(source, "usage", None) is None:
        return None
    return _normalize_anthropic_usage(source, fallback_model)


class AnthropicProvider(LLMProvider):
    name = "anthropic"
    supports_tool_calling = True

    def __init__(
        self,
        api_key: str | None,
        model: str,
        temperature: float,
        max_tokens: int,
        request_timeout_seconds: float = 60.0,
    ) -> None:
        self._api_key, self._model = api_key, model
        self._temperature, self._max_tokens = temperature, max_tokens
        self._request_timeout_seconds = request_timeout_seconds

    def _request_options(self) -> dict[str, Any]:
        # Claude Haiku 5.x runs adaptive thinking by default, which can exhaust
        # compact max_tokens budgets before emitting visible text. Disabling
        # thinking keeps Haiku fast, economical, and 100% reliable on streaming.
        if self._model.startswith("claude-haiku-5-") or self._model == "claude-5-5-haiku":
            return {"extra_body": {"thinking": {"type": "disabled"}}}
        if self._model.startswith(("claude-sonnet-5-", "claude-5-")):
            return {"extra_body": {"output_config": {"effort": "low"}}}
        return {}

    def _client(self):
        if not self._api_key:
            raise LLMProviderError("Le fournisseur IA n'est pas configuré")
        try:
            from anthropic import AsyncAnthropic
        except ImportError as exc:
            raise LLMProviderError("La dépendance Anthropic n'est pas installée") from exc
        return AsyncAnthropic(api_key=self._api_key, timeout=self._request_timeout_seconds, max_retries=0)

    async def generate(self, *, system_instruction: str, prompt: str) -> LLMGeneration:
        try:
            response = await self._client().messages.create(model=self._model, max_tokens=self._max_tokens,
                system=system_instruction, messages=[{"role": "user", "content": prompt}], **self._request_options())
            usage = _normalize_anthropic_usage(response, self._model)
            text = "".join(str(getattr(block, "text", "")) for block in response.content if getattr(block, "type", None) == "text")
            if not text.strip():
                raise LLMProviderError("Le fournisseur IA n’a produit aucun texte", usage=usage)
            return LLMGeneration(
                text,
                self.name,
                usage.model,
                usage.as_token_usage(),
                usage=usage,
            )
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Le fournisseur IA est temporairement indisponible",
                usage=_anthropic_error_usage(exc, self._model),
            ) from exc

    async def stream(self, *, system_instruction: str, prompt: str) -> AsyncIterator[str]:
        async for event in self.stream_events(system_instruction=system_instruction, prompt=prompt):
            if event.content:
                yield event.content

    async def stream_events(
        self,
        *,
        system_instruction: str,
        prompt: str,
    ) -> AsyncIterator[LLMStreamChunk]:
        final_usage = None
        try:
            async with self._client().messages.stream(model=self._model, max_tokens=self._max_tokens,
                system=system_instruction, messages=[{"role": "user", "content": prompt}], **self._request_options()) as stream:
                has_text = False
                async for text in stream.text_stream:
                    has_text = has_text or bool(text.strip())
                    yield LLMStreamChunk(content=text)
                response = await stream.get_final_message()
                final_usage = _normalize_anthropic_usage(response, self._model)
                if not has_text:
                    # Fallback: extract any text block present in the final message
                    # (some adaptive-thinking responses emit text on finalization).
                    fallback_text = "".join(
                        str(getattr(block, "text", ""))
                        for block in getattr(response, "content", ())
                        if getattr(block, "type", None) == "text"
                    )
                    if fallback_text.strip():
                        has_text = True
                        yield LLMStreamChunk(content=fallback_text)
                if not has_text:
                    stop_reason = getattr(response, "stop_reason", None)
                    raise LLMProviderError(
                        f"Le fournisseur IA n’a produit aucun texte (model={self._model}, stop_reason={stop_reason})",
                        usage=final_usage,
                    )
                yield LLMStreamChunk(usage=final_usage)
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Le fournisseur IA est temporairement indisponible",
                usage=final_usage or _anthropic_error_usage(exc, self._model),
            ) from exc

    async def generate_with_tools(
        self,
        *,
        system_instruction: str,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMToolResponse:
        anthropic_messages: list[dict] = []
        for message in messages:
            if message.role == "tool":
                result_block = {"type": "tool_result", "tool_use_id": message.tool_call_id, "content": message.content}
                # All consecutive tool results must immediately follow the assistant turn.
                if anthropic_messages and anthropic_messages[-1]["role"] == "user" and isinstance(anthropic_messages[-1]["content"], list):
                    anthropic_messages[-1]["content"].append(result_block)
                else:
                    anthropic_messages.append({"role": "user", "content": [result_block]})
            elif message.role == "assistant" and message.tool_calls:
                if self._model == "claude-sonnet-5-6" and message.anthropic_content_blocks:
                    anthropic_messages.append({"role": "assistant", "content": list(message.anthropic_content_blocks)})
                    continue
                blocks: list[dict] = []
                if message.content:
                    blocks.append({"type": "text", "text": message.content})
                blocks.extend(
                    {"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
                    for call in message.tool_calls
                )
                anthropic_messages.append({"role": "assistant", "content": blocks})
            else:
                anthropic_messages.append({"role": message.role, "content": message.content})

        anthropic_tools = [
            {"name": tool.name, "description": tool.description, "input_schema": tool.parameters_schema}
            for tool in tools
        ]

        try:
            messages_payload = cast(Any, anthropic_messages)
            if anthropic_tools:
                response = await self._client().messages.create(
                    model=self._model,
                    max_tokens=self._max_tokens,
                    system=system_instruction,
                    messages=messages_payload,
                    tools=cast(Any, anthropic_tools),
                    **self._request_options(),
                )
            else:
                response = await self._client().messages.create(
                    model=self._model,
                    max_tokens=self._max_tokens,
                    system=system_instruction,
                    messages=messages_payload,
                    **self._request_options(),
                )
            text_blocks = [
                str(getattr(block, "text", ""))
                for block in response.content
                if getattr(block, "type", None) == "text"
            ]
            tool_calls = tuple(
                ToolCall(
                    id=str(getattr(block, "id", "")),
                    name=str(getattr(block, "name", "")),
                    arguments=dict(getattr(block, "input", {}) or {}),
                )
                for block in response.content
                if getattr(block, "type", None) == "tool_use"
            )
            usage = _normalize_anthropic_usage(response, self._model, tool_calls=len(tool_calls))
            text = "".join(text_blocks)
            native_blocks = ()
            if self._model == "claude-sonnet-5-6":
                if not text.strip() and not tool_calls:
                    raise LLMProviderError("Le fournisseur IA n’a produit aucun texte", usage=usage)
                if tool_calls:
                    # Keep signed thinking and all other blocks exactly in provider order.
                    native_blocks = tuple(block.model_dump(mode="json", exclude_none=True) for block in response.content)
            return LLMToolResponse(
                content=text or None,
                tool_calls=tool_calls,
                provider=self.name,
                model=usage.model,
                token_usage=usage.as_token_usage(),
                usage=usage,
                anthropic_content_blocks=native_blocks,
            )
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Le fournisseur IA est temporairement indisponible",
                usage=_anthropic_error_usage(exc, self._model),
            ) from exc
