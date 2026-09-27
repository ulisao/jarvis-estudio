from __future__ import annotations

from typing import Any

import pytest
from anthropic.types import Message, TextBlock, Usage

from apps.llm.client import AnthropicLLMClient


def make_message(
    text: str = "hola",
    *,
    model: str = "claude-haiku-4-5",
    input_tokens: int = 100,
    output_tokens: int = 20,
    cache_write: int | None = None,
    cache_read: int | None = None,
) -> Message:
    return Message(
        id="msg_test",
        type="message",
        role="assistant",
        model=model,
        content=[TextBlock(type="text", text=text)],
        stop_reason="end_turn",
        stop_sequence=None,
        usage=Usage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_creation_input_tokens=cache_write,
            cache_read_input_tokens=cache_read,
        ),
    )


class FakeMessages:
    def __init__(self, sdk: "FakeSDK") -> None:
        self.sdk = sdk

    def create(self, **kwargs: Any) -> Message:
        self.sdk.calls.append(kwargs)
        if self.sdk.error is not None:
            raise self.sdk.error
        if self.sdk.queue:
            return self.sdk.queue.pop(0)
        return make_message(model=kwargs["model"])


class FakeSDK:
    """Doble mínimo de `anthropic.Anthropic`: registra kwargs de `messages.create`."""

    def __init__(self, *messages: Message, error: Exception | None = None) -> None:
        self.queue = list(messages)
        self.error = error
        self.calls: list[dict[str, Any]] = []
        self.messages = FakeMessages(self)


@pytest.fixture
def sdk() -> FakeSDK:
    return FakeSDK()


@pytest.fixture
def llm(sdk, db) -> AnthropicLLMClient:
    return AnthropicLLMClient(client=sdk)
