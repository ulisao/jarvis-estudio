from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from anthropic.types import Message, TextBlock, Usage
from anthropic.types.messages import MessageBatch, MessageBatchIndividualResponse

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

    def stream(self, **kwargs: Any) -> FakeStream:
        return FakeStream(self.create(**kwargs))


class FakeStream:
    """Doble de `messages.stream(...)`: context manager con `get_final_message()`."""

    def __init__(self, message: Message) -> None:
        self.message = message

    def __enter__(self) -> "FakeStream":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def get_final_message(self) -> Message:
        return self.message


def default_batch_answer(custom_id: str, params: dict[str, Any]) -> str:
    """Respuesta del modelo en el fake: sin web 85/landing, con web 20/ninguno."""
    lead = json.loads(params["messages"][0]["content"])
    if lead["web_check"].get("exists") is False:
        return json.dumps({"score": 85, "motivo": "Sin web", "servicio_sugerido": "landing"})
    return json.dumps({"score": 20, "motivo": "Tiene web", "servicio_sugerido": "ninguno"})


class FakeBatches:
    """Doble de `client.messages.batches` con objetos reales del SDK.

    `retrieve` devuelve `in_progress` las primeras `pending_polls` veces y después
    `ended`; `results` responde cada request con `answer(custom_id, params)`."""

    def __init__(self, pending_polls: int = 1, answer: Callable[[str, dict], str] = default_batch_answer) -> None:
        self.pending_polls = pending_polls
        self.answer = answer
        self.created: dict[str, list[dict[str, Any]]] = {}
        self.polls: dict[str, int] = {}

    def _batch(self, batch_id: str, status: str) -> MessageBatch:
        n = len(self.created[batch_id])
        ended = status == "ended"
        return MessageBatch.model_validate(
            {
                "id": batch_id,
                "type": "message_batch",
                "processing_status": status,
                "request_counts": {
                    "processing": 0 if ended else n,
                    "succeeded": n if ended else 0,
                    "errored": 0,
                    "canceled": 0,
                    "expired": 0,
                },
                "created_at": "2026-09-27T07:00:00Z",
                "expires_at": "2026-09-28T07:00:00Z",
                "ended_at": "2026-09-27T07:10:00Z" if ended else None,
                "archived_at": None,
                "cancel_initiated_at": None,
                "results_url": f"https://api.anthropic.com/v1/messages/batches/{batch_id}/results" if ended else None,
            }
        )

    def create(self, *, requests: list[dict[str, Any]]) -> MessageBatch:
        batch_id = f"msgbatch_fake{len(self.created) + 1}"
        self.created[batch_id] = list(requests)
        self.polls[batch_id] = 0
        return self._batch(batch_id, "in_progress")

    def retrieve(self, batch_id: str) -> MessageBatch:
        self.polls[batch_id] += 1
        done = self.polls[batch_id] > self.pending_polls
        return self._batch(batch_id, "ended" if done else "in_progress")

    def results(self, batch_id: str) -> list[MessageBatchIndividualResponse]:
        out = []
        for req in self.created[batch_id]:
            msg = make_message(self.answer(req["custom_id"], req["params"]), model=req["params"]["model"])
            out.append(
                MessageBatchIndividualResponse.model_validate(
                    {"custom_id": req["custom_id"], "result": {"type": "succeeded", "message": msg.model_dump()}}
                )
            )
        return out


class FakeSDK:
    """Doble mínimo de `anthropic.Anthropic`: registra kwargs de `messages.create`
    y tiene `messages.batches` (`FakeBatches`)."""

    def __init__(self, *messages: Message, error: Exception | None = None) -> None:
        self.queue = list(messages)
        self.error = error
        self.calls: list[dict[str, Any]] = []
        self.messages = FakeMessages(self)
        self.messages.batches = FakeBatches()


@pytest.fixture
def sdk() -> FakeSDK:
    return FakeSDK()


@pytest.fixture
def llm(sdk, db) -> AnthropicLLMClient:
    return AnthropicLLMClient(client=sdk)
