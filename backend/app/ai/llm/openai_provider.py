from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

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


def _normalize_openai_usage(response, fallback_model: str, *, tool_calls: int = 0) -> LLMUsage:
    """Normalize usage from both OpenAI Responses API and Chat Completions API."""
    usage = getattr(response, "usage", None)
    # Responses API uses input_tokens / output_tokens; Chat Completions uses prompt_tokens / completion_tokens
    raw_in = getattr(usage, "input_tokens", None)
    raw_out = getattr(usage, "output_tokens", None)
    input_tokens = int(raw_in if raw_in is not None else (getattr(usage, "prompt_tokens", 0) or 0))
    output_tokens = int(raw_out if raw_out is not None else (getattr(usage, "completion_tokens", 0) or 0))
    input_details = getattr(usage, "input_tokens_details", None) or getattr(usage, "prompt_tokens_details", None)
    output_details = getattr(usage, "output_tokens_details", None) or getattr(usage, "completion_tokens_details", None)
    return LLMUsage(
        provider="openai",
        model=getattr(response, "model", None) or fallback_model,
        input_tokens=input_tokens,
        cached_input_tokens=min(
            int(getattr(input_details, "cached_tokens", 0) or 0),
            input_tokens,
        ),
        output_tokens=output_tokens,
        reasoning_tokens=int(getattr(output_details, "reasoning_tokens", 0) or 0),
        tool_calls=max(tool_calls, 0),
        provider_request_id=getattr(response, "id", None),
    )


def _openai_error_usage(exc: Exception, fallback_model: str) -> LLMUsage | None:
    response = getattr(exc, "response", None)
    source = response if getattr(response, "usage", None) is not None else exc
    if getattr(source, "usage", None) is None:
        return None
    return _normalize_openai_usage(source, fallback_model)


def _is_reasoning_chat_model(model: str | None) -> bool:
    """Return True for OpenAI reasoning models requiring max_completion_tokens + reasoning_effort."""
    low = (model or "").strip().lower()
    return any(tok in low for tok in ("gpt-6.2", "gpt-6-1-sol", "gpt-5", "-sol", "-astra", "o1", "o3", "o4", "reasoning"))


def _build_completion_params(
    model: str | None,
    *,
    temperature: float,
    max_tokens: int,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    """Build Chat Completions kwargs compatible with reasoning and legacy GPT-4o models."""
    if _is_reasoning_chat_model(model):
        low = (model or "").strip().lower()
        default_effort = "low" if "sol" in low else "medium"
        effort = (reasoning_effort or default_effort).strip().lower()
        if effort not in {"low", "medium", "high", "xhigh", "max"}:
            effort = default_effort
        return {
            "max_completion_tokens": max_tokens,
            "reasoning_effort": effort,
        }
    return {
        "temperature": temperature,
        "max_tokens": max_tokens,
    }


def _build_responses_params(
    model: str | None,
    *,
    temperature: float,
    max_tokens: int,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    """Build OpenAI Responses API kwargs compatible with gpt-4o* and reasoning models."""
    if _is_reasoning_chat_model(model):
        low = (model or "").strip().lower()
        default_effort = "low" if "sol" in low else "medium"
        effort = (reasoning_effort or default_effort).strip().lower()
        if effort not in {"low", "medium", "high", "xhigh", "max"}:
            effort = default_effort
        return {
            "max_output_tokens": max_tokens,
            "reasoning": {"effort": effort},
        }
    return {
        "temperature": temperature,
        "max_output_tokens": max_tokens,
    }


def _extract_responses_text(response: Any) -> str:
    """Extract concatenated assistant output text from an OpenAI Responses object."""
    output_text = getattr(response, "output_text", None)
    if isinstance(output_text, str) and output_text:
        return output_text
    chunks: list[str] = []
    for item in getattr(response, "output", None) or ():
        if getattr(item, "type", None) == "message":
            for part in getattr(item, "content", None) or ():
                text = getattr(part, "text", None)
                if isinstance(text, str):
                    chunks.append(text)
    return "".join(chunks)


def _extract_responses_tool_calls(response: Any) -> tuple[ToolCall, ...]:
    """Extract function_call items from an OpenAI Responses API output."""
    calls: list[ToolCall] = []
    for item in getattr(response, "output", None) or ():
        if getattr(item, "type", None) == "function_call":
            raw_args = getattr(item, "arguments", None) or "{}"
            try:
                parsed = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except (TypeError, ValueError):
                parsed = {}
            calls.append(
                ToolCall(
                    id=str(getattr(item, "call_id", None) or getattr(item, "id", "")),
                    name=str(getattr(item, "name", "")),
                    arguments=parsed,
                )
            )
    return tuple(calls)


class OpenAIProvider(LLMProvider):
    name = "openai"
    supports_tool_calling = True

    def __init__(
        self,
        api_key: str | None,
        model: str,
        temperature: float,
        max_tokens: int,
        request_timeout_seconds: float = 60.0,
        *,
        reasoning_effort: str | None = None,
        use_responses_api: bool = True,
    ) -> None:
        self._api_key, self._model = api_key, model
        self._temperature, self._max_tokens = temperature, max_tokens
        self._request_timeout_seconds = request_timeout_seconds
        self._reasoning_effort = reasoning_effort
        self._use_responses_api = use_responses_api

    def _client(self):
        if not self._api_key:
            raise LLMProviderError("Le fournisseur IA n'est pas configuré")
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise LLMProviderError("La dépendance OpenAI n'est pas installée") from exc
        return AsyncOpenAI(api_key=self._api_key, timeout=self._request_timeout_seconds, max_retries=0)

    def _supports_responses(self, client: Any) -> bool:
        return bool(self._use_responses_api and getattr(client, "responses", None) is not None)

    async def generate(self, *, system_instruction: str, prompt: str) -> LLMGeneration:
        try:
            client = self._client()
            if self._supports_responses(client):
                response = await client.responses.create(
                    model=self._model,
                    instructions=system_instruction,
                    input=prompt,
                    **_build_responses_params(
                        self._model,
                        temperature=self._temperature,
                        max_tokens=self._max_tokens,
                        reasoning_effort=self._reasoning_effort,
                    ),
                )
                usage = _normalize_openai_usage(response, self._model)
                return LLMGeneration(
                    _extract_responses_text(response),
                    self.name,
                    usage.model,
                    usage.as_token_usage(),
                    usage=usage,
                )

            req_kwargs: dict[str, Any] = {
                "model": self._model,
                "messages": [{"role": "system", "content": system_instruction}, {"role": "user", "content": prompt}],
                **_build_completion_params(
                    self._model,
                    temperature=self._temperature,
                    max_tokens=self._max_tokens,
                    reasoning_effort=self._reasoning_effort,
                ),
            }
            response = await client.chat.completions.create(**req_kwargs)
            usage = _normalize_openai_usage(response, self._model)
            return LLMGeneration(
                response.choices[0].message.content or "",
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
                usage=_openai_error_usage(exc, self._model),
            ) from exc

    async def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        schema_name: str,
        json_schema: dict[str, Any],
        strict: bool = True,
        max_output_tokens: int | None = None,
    ) -> tuple[dict[str, Any], LLMUsage]:
        """Generate a validated structured JSON object via OpenAI Responses API."""
        token_limit = max_output_tokens or max(self._max_tokens, 1600)
        try:
            client = self._client()
            if self._supports_responses(client):
                response = await client.responses.create(
                    model=self._model,
                    instructions=system_instruction,
                    input=prompt,
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": schema_name,
                            "schema": json_schema,
                            "strict": strict,
                        }
                    },
                    **_build_responses_params(
                        self._model,
                        temperature=self._temperature,
                        max_tokens=token_limit,
                        reasoning_effort=self._reasoning_effort,
                    ),
                )
                usage = _normalize_openai_usage(response, self._model)
                raw = _extract_responses_text(response).strip()
            else:
                response = await client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {"role": "system", "content": system_instruction},
                        {"role": "user", "content": prompt},
                    ],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {
                            "name": schema_name,
                            "schema": json_schema,
                            "strict": strict,
                        },
                    },
                    **_build_completion_params(
                        self._model,
                        temperature=self._temperature,
                        max_tokens=token_limit,
                        reasoning_effort=self._reasoning_effort,
                    ),
                )
                usage = _normalize_openai_usage(response, self._model)
                raw = (response.choices[0].message.content or "").strip()

            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError("Structured output must be a JSON object")
            return parsed, usage
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Le fournisseur IA est temporairement indisponible",
                usage=_openai_error_usage(exc, self._model),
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
            client = self._client()
            if self._supports_responses(client):
                stream = await client.responses.create(
                    model=self._model,
                    instructions=system_instruction,
                    input=prompt,
                    stream=True,
                    **_build_responses_params(
                        self._model,
                        temperature=self._temperature,
                        max_tokens=self._max_tokens,
                        reasoning_effort=self._reasoning_effort,
                    ),
                )
                async for event in stream:
                    etype = getattr(event, "type", "")
                    if etype == "response.output_text.delta":
                        delta = getattr(event, "delta", None)
                        if delta:
                            yield LLMStreamChunk(content=delta)
                    elif etype == "response.completed":
                        resp_obj = getattr(event, "response", None)
                        if getattr(resp_obj, "usage", None) is not None:
                            final_usage = _normalize_openai_usage(resp_obj, self._model)
                            yield LLMStreamChunk(usage=final_usage)
                return

            stream = await client.chat.completions.create(
                model=self._model,
                stream=True,
                stream_options={"include_usage": True},
                messages=[{"role": "system", "content": system_instruction}, {"role": "user", "content": prompt}],
                **_build_completion_params(
                    self._model,
                    temperature=self._temperature,
                    max_tokens=self._max_tokens,
                    reasoning_effort=self._reasoning_effort,
                ),
            )
            async for event in stream:
                content = event.choices[0].delta.content if event.choices else None
                if content:
                    yield LLMStreamChunk(content=content)
                if getattr(event, "usage", None) is not None:
                    final_usage = _normalize_openai_usage(event, self._model)
                    yield LLMStreamChunk(usage=final_usage)
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Le fournisseur IA est temporairement indisponible",
                usage=final_usage or _openai_error_usage(exc, self._model),
            ) from exc

    async def generate_with_tools(
        self,
        *,
        system_instruction: str,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMToolResponse:
        try:
            client = self._client()
            if self._supports_responses(client):
                input_items: list[dict[str, Any]] = []
                for message in messages:
                    if message.role == "tool":
                        input_items.append({
                            "type": "function_call_output",
                            "call_id": message.tool_call_id,
                            "output": message.content,
                        })
                    elif message.role == "assistant" and message.tool_calls:
                        if message.content:
                            input_items.append({"role": "assistant", "content": message.content})
                        for call in message.tool_calls:
                            input_items.append({
                                "type": "function_call",
                                "call_id": call.id,
                                "name": call.name,
                                "arguments": json.dumps(call.arguments),
                            })
                    else:
                        input_items.append({"role": message.role, "content": message.content})

                responses_tools = [
                    {
                        "type": "function",
                        "name": tool.name,
                        "description": tool.description or tool.name,
                        "parameters": {
                            "type": "object",
                            "properties": {},
                            **(tool.parameters_schema if isinstance(tool.parameters_schema, dict) else {}),
                        },
                        "strict": False,
                    }
                    for tool in tools
                ]
                req_kwargs: dict[str, Any] = {
                    "model": self._model,
                    "instructions": system_instruction,
                    "input": input_items,
                    **_build_responses_params(
                        self._model,
                        temperature=self._temperature,
                        max_tokens=self._max_tokens,
                        reasoning_effort=self._reasoning_effort,
                    ),
                }
                if responses_tools:
                    req_kwargs["tools"] = responses_tools
                response = await client.responses.create(**req_kwargs)
                tool_calls = _extract_responses_tool_calls(response)
                content = _extract_responses_text(response) or None
                usage = _normalize_openai_usage(response, self._model, tool_calls=len(tool_calls))
                return LLMToolResponse(
                    content=content,
                    tool_calls=tool_calls,
                    provider=self.name,
                    model=usage.model,
                    token_usage=usage.as_token_usage(),
                    usage=usage,
                )

            openai_messages: list[dict[str, Any]] = [{"role": "system", "content": system_instruction}]
            for message in messages:
                if message.role == "tool":
                    openai_messages.append(
                        {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
                    )
                elif message.role == "assistant" and message.tool_calls:
                    openai_messages.append({
                        "role": "assistant",
                        "content": message.content or None,
                        "tool_calls": [
                            {
                                "id": call.id,
                                "type": "function",
                                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                            }
                            for call in message.tool_calls
                        ],
                    })
                else:
                    openai_messages.append({"role": message.role, "content": message.content})

            openai_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters_schema,
                    },
                }
                for tool in tools
            ]

            req_kwargs = {
                "model": self._model,
                "messages": openai_messages,
                "tools": openai_tools or None,
                **_build_completion_params(
                    self._model,
                    temperature=self._temperature,
                    max_tokens=self._max_tokens,
                    reasoning_effort=self._reasoning_effort,
                ),
            }
            response = await client.chat.completions.create(**req_kwargs)
            choice = response.choices[0].message
            tool_calls = tuple(
                ToolCall(id=call.id, name=call.function.name, arguments=json.loads(call.function.arguments or "{}"))
                for call in (choice.tool_calls or [])
            )
            usage = _normalize_openai_usage(response, self._model, tool_calls=len(tool_calls))
            return LLMToolResponse(
                content=choice.content,
                tool_calls=tool_calls,
                provider=self.name,
                model=usage.model,
                token_usage=usage.as_token_usage(),
                usage=usage,
            )
        except LLMProviderError:
            raise
        except Exception as exc:
            raise LLMProviderError(
                "Le fournisseur IA est temporairement indisponible",
                usage=_openai_error_usage(exc, self._model),
            ) from exc
