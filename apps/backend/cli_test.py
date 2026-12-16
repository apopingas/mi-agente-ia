"""Script de consola para validar Fase 1 (streaming SSE + tool calling)."""

import argparse
import asyncio
import json
from types import SimpleNamespace
from typing import Any

from agent.client import FreeLLMAPIClient
from agent.react_loop import run_react_loop
from config import get_settings
from tools.registry import create_default_registry


class _MockStream:
    def __init__(self, chunks: list[Any]):
        self._chunks = chunks
        self._idx = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._idx >= len(self._chunks):
            raise StopAsyncIteration
        item = self._chunks[self._idx]
        self._idx += 1
        return item


def _chunk(content: str | None = None, tool_calls: list[Any] | None = None):
    delta = SimpleNamespace(content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(delta=delta)
    return SimpleNamespace(choices=[choice])


def _tc_delta(index: int, tc_id: str | None = None, name: str | None = None, arguments: str | None = None):
    fn = SimpleNamespace(name=name, arguments=arguments)
    return SimpleNamespace(index=index, id=tc_id, function=fn)


class MockFreeLLMAPIClient(FreeLLMAPIClient):
    """Simula FreeLLMAPI respondiendo primero con un tool_call y luego con la respuesta final."""

    def __init__(self, settings):
        super().__init__(settings=settings, openai_client=object())  # type: ignore[arg-type]
        self._turn = 0

    async def stream_chat_completion(self, messages, tools, requested_model=None):
        self._turn += 1
        if self._turn == 1:
            chunks = [
                _chunk(tool_calls=[_tc_delta(0, tc_id="call_mock_1", name="ping_tool", arguments='{"message": "Hola Fase 1"}')]),
            ]
            return "mock/qwen-2.5-72b-instruct", _MockStream(chunks)

        tool_msg = next((m["content"] for m in reversed(messages) if m.get("role") == "tool"), "{}")
        chunks = [
            _chunk(content="Herramienta ejecutada con éxito. "),
            _chunk(content=f"Resultado recibido: {tool_msg}"),
        ]
        return "mock/qwen-2.5-72b-instruct", _MockStream(chunks)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Prueba de consola del agente (Fase 1)")
    parser.add_argument("prompt", nargs="?", default="Ejecuta ping_tool con el mensaje 'Hola Fase 1'")
    parser.add_argument("--model", default=None)
    parser.add_argument("--mock", action="store_true", help="Usa un cliente simulado sin requerir FreeLLMAPI activo")
    args = parser.parse_args()

    settings = get_settings()
    client = MockFreeLLMAPIClient(settings) if args.mock else FreeLLMAPIClient(settings)
    registry = create_default_registry()

    print(f">>> Usuario: {args.prompt}\n")
    async for raw_sse in run_react_loop(
        client=client,
        registry=registry,
        messages=[{"role": "user", "content": args.prompt}],
        model=args.model,
        max_iterations=settings.max_iterations,
    ):
        lines = raw_sse.strip().splitlines()
        event = lines[0].replace("event: ", "")
        data = json.loads(lines[1].replace("data: ", ""))

        if event == "meta":
            print(f"[modelo: {data['model']} | iteración: {data['iteration']}]")
        elif event == "token":
            print(data["content"], end="", flush=True)
        elif event == "tool_call":
            print(f"\n[tool_call] {data['name']}({data['arguments']})")
        elif event == "tool_result":
            print(f"[tool_result] {data['name']} -> {data['result']}\n")
        elif event == "error":
            print(f"\n[error] {data['detail']}")
        elif event == "done":
            print(f"\n\n[done] iteraciones={data['iterations']} modelo={data['model']}")


if __name__ == "__main__":
    asyncio.run(main())
