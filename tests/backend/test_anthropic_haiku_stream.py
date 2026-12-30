"""Regression test: Claude Haiku 5.5 uses low effort & recovers final text blocks on stream_events."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

from backend.app.ai.llm.anthropic_provider import AnthropicProvider


def test_haiku_5_5_request_options_sets_low_effort():
    p = AnthropicProvider(api_key="test-key", model="claude-haiku-5-5", temperature=0.2, max_tokens=220)
    opts = p._request_options()
    assert opts == {"extra_body": {"output_config": {"effort": "low"}}}


def test_haiku_5_5_stream_fallback_extracts_final_message_text():
    class _EmptyTextStream:
        def __init__(self):
            self.text_stream = self._aiter()

        async def _aiter(self):
            if False:
                yield ""

        async def get_final_message(self):
            return SimpleNamespace(
                id="msg_1",
                model="claude-haiku-5-5",
                stop_reason="end_turn",
                content=[SimpleNamespace(type="text", text="Variation: -20%")],
                usage=SimpleNamespace(input_tokens=50, output_tokens=10, cache_read_input_tokens=0, cache_creation_input_tokens=0),
            )

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    p = AnthropicProvider(api_key="test-key", model="claude-haiku-5-5", temperature=0.2, max_tokens=220)
    fake_client = MagicMock()
    fake_client.messages.stream.return_value = _EmptyTextStream()
    p._client = lambda: fake_client  # type: ignore[method-assign]

    async def _run():
        chunks = [c async for c in p.stream_events(system_instruction="sys", prompt="hi")]
        return chunks

    chunks = asyncio.run(_run())
    assert any(c.content == "Variation: -20%" for c in chunks)
    assert any(c.usage is not None and c.usage.output_tokens == 10 for c in chunks)
