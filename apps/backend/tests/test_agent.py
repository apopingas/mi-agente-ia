import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import RateLimitError

from agent.client import FreeLLMAPIClient
from config import Settings
from main import app, get_llm_client
from tools.registry import create_default_registry


class FakeStream:
    def __init__(self, chunks: list[Any]):
        self._chunks = chunks
        self._idx = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._idx >= len(self._chunks):
            raise StopAsyncIteration
        val = self._chunks[self._idx]
        self._idx += 1
        return val


def make_chunk(content: str | None = None, tool_calls: list[Any] | None = None):
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=content, tool_calls=tool_calls))]
    )


def make_tc(index: int, tc_id: str | None = None, name: str | None = None, arguments: str | None = None):
    return SimpleNamespace(
        index=index,
        id=tc_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def parse_sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.strip().split("\n\n"):
        if not block.strip():
            continue
        lines = block.strip().splitlines()
        ev = lines[0].replace("event: ", "")
        data = json.loads(lines[1].replace("data: ", ""))
        events.append((ev, data))
    return events


def test_health_endpoint():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["phase"] == 1


@pytest.mark.asyncio
async def test_tool_registry_calculate_and_ping():
    registry = create_default_registry()
    ping_res = json.loads(await registry.execute("ping_tool", '{"message": "hola"}'))
    assert ping_res["ok"] is True
    assert ping_res["echo"] == "hola"

    calc_res = json.loads(await registry.execute("calculate", '{"expression": "(25 * 4) + 10"}'))
    assert calc_res["ok"] is True
    assert calc_res["result"] == 110

    bad_calc = json.loads(await registry.execute("calculate", '{"expression": "__import__(\'os\').system(\'ls\')"}'))
    assert bad_calc["ok"] is False


@pytest.mark.asyncio
async def test_model_fallback_on_rate_limit():
    settings = Settings(
        FREELLMAPI_BASE_URL="http://localhost:3001/v1",
        FREELLMAPI_API_KEY="test-key",
        MODEL_FALLBACK_LIST="model-a,model-b",
    )

    mock_openai = SimpleNamespace()
    mock_openai.models = SimpleNamespace(
        list=AsyncMock(return_value=SimpleNamespace(data=[SimpleNamespace(id="model-a"), SimpleNamespace(id="model-b")]))
    )

    call_models: list[str] = []

    async def fake_create(**kwargs):
        call_models.append(kwargs["model"])
        if kwargs["model"] == "model-a":
            req = httpx.Request("POST", "http://localhost:3001/v1/chat/completions")
            resp = httpx.Response(429, request=req)
            raise RateLimitError("rate limit", response=resp, body=None)
        return FakeStream([make_chunk(content="ok")])

    mock_openai.chat = SimpleNamespace(completions=SimpleNamespace(create=fake_create))

    llm = FreeLLMAPIClient(settings=settings, openai_client=mock_openai)
    selected_model, _stream = await llm.stream_chat_completion(
        messages=[{"role": "user", "content": "hola"}],
        tools=[],
    )
    assert call_models == ["model-a", "model-b"]
    assert selected_model == "model-b"


def test_chat_sse_executes_tool_and_streams_final_response():
    settings = Settings(
        FREELLMAPI_BASE_URL="http://localhost:3001/v1",
        FREELLMAPI_API_KEY="test-key",
        MODEL_FALLBACK_LIST="qwen-test",
    )

    turn = {"count": 0}
    mock_openai = SimpleNamespace()
    mock_openai.models = SimpleNamespace(
        list=AsyncMock(return_value=SimpleNamespace(data=[SimpleNamespace(id="qwen-test")]))
    )

    async def fake_create(**kwargs):
        turn["count"] += 1
        if turn["count"] == 1:
            return FakeStream(
                [
                    make_chunk(tool_calls=[make_tc(0, tc_id="tc_1", name="calculate", arguments='{"express')]),
                    make_chunk(tool_calls=[make_tc(0, arguments='ion": "25 * 4 + 10"}')]),
                ]
            )
        tool_messages = [m for m in kwargs["messages"] if m.get("role") == "tool"]
        assert len(tool_messages) == 1
        assert "110" in tool_messages[0]["content"]
        return FakeStream([make_chunk(content="El resultado "), make_chunk(content="es 110.")])

    mock_openai.chat = SimpleNamespace(completions=SimpleNamespace(create=fake_create))
    app.dependency_overrides[get_llm_client] = lambda: FreeLLMAPIClient(settings=settings, openai_client=mock_openai)

    try:
        client = TestClient(app)
        resp = client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "¿Cuánto es 25 * 4 + 10?"}]},
        )
        assert resp.status_code == 200
        events = parse_sse_events(resp.text)
        event_names = [ev for ev, _ in events]

        assert "tool_call" in event_names
        assert "tool_result" in event_names
        assert "token" in event_names
        assert event_names[-1] == "done"

        tokens = "".join(data["content"] for ev, data in events if ev == "token")
        assert tokens == "El resultado es 110."

        done_data = events[-1][1]
        assert done_data["iterations"] == 2
        assert done_data["model"] == "qwen-test"
    finally:
        app.dependency_overrides.clear()
