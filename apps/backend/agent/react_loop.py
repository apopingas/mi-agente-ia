import json
from typing import Any, AsyncIterator

from agent.client import FreeLLMAPIClient
from tools.registry import ToolRegistry

SYSTEM_PROMPT = (
    "Eres un asistente de IA agéntica multiplataforma. "
    "Cuando necesites verificar información o realizar cálculos, utiliza las herramientas disponibles "
    "antes de dar tu respuesta final. Responde de forma clara y concisa."
)


def format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def run_react_loop(
    client: FreeLLMAPIClient,
    registry: ToolRegistry,
    messages: list[dict[str, Any]],
    model: str | None = None,
    max_iterations: int = 10,
) -> AsyncIterator[str]:
    """
    Ejecuta el bucle agéntico ReAct / Tool Calling (máximo `max_iterations` por turno)
    y emite eventos Server-Sent Events (SSE).
    """
    conversation: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *[m for m in messages if m.get("role") != "system"],
    ]
    tool_schemas = registry.schemas
    used_model = model or "auto"

    for iteration in range(1, max_iterations + 1):
        try:
            used_model, stream = await client.stream_chat_completion(
                messages=conversation,
                tools=tool_schemas,
                requested_model=model,
            )
        except Exception as exc:
            yield format_sse("error", {"detail": str(exc), "iteration": iteration})
            return

        yield format_sse("meta", {"model": used_model, "iteration": iteration})

        assistant_text_parts: list[str] = []
        tool_calls_acc: dict[int, dict[str, Any]] = {}

        async for chunk in stream:
            if not getattr(chunk, "choices", None):
                continue
            delta = chunk.choices[0].delta

            content = getattr(delta, "content", None)
            if content:
                assistant_text_parts.append(content)
                yield format_sse("token", {"content": content})

            delta_tool_calls = getattr(delta, "tool_calls", None)
            if delta_tool_calls:
                for tc in delta_tool_calls:
                    idx = getattr(tc, "index", 0) or 0
                    entry = tool_calls_acc.setdefault(
                        idx,
                        {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                    )
                    if getattr(tc, "id", None):
                        entry["id"] = tc.id
                    fn = getattr(tc, "function", None)
                    if fn is not None:
                        if getattr(fn, "name", None):
                            entry["function"]["name"] += fn.name
                        if getattr(fn, "arguments", None):
                            entry["function"]["arguments"] += fn.arguments

        assistant_content = "".join(assistant_text_parts)
        ordered_tool_calls = [tool_calls_acc[idx] for idx in sorted(tool_calls_acc)]

        if not ordered_tool_calls:
            conversation.append({"role": "assistant", "content": assistant_content})
            yield format_sse("done", {"iterations": iteration, "model": used_model})
            return

        conversation.append(
            {
                "role": "assistant",
                "content": assistant_content or None,
                "tool_calls": ordered_tool_calls,
            }
        )

        for tc in ordered_tool_calls:
            tc_id = tc["id"] or f"call_{iteration}"
            fn_name = tc["function"]["name"]
            fn_args = tc["function"]["arguments"]

            yield format_sse(
                "tool_call",
                {"id": tc_id, "name": fn_name, "arguments": fn_args},
            )

            result = await registry.execute(fn_name, fn_args)

            yield format_sse(
                "tool_result",
                {"id": tc_id, "name": fn_name, "result": result},
            )

            conversation.append(
                {
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "name": fn_name,
                    "content": result,
                }
            )

    yield format_sse(
        "done",
        {
            "iterations": max_iterations,
            "model": used_model,
            "max_iterations_reached": True,
        },
    )
