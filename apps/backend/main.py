from typing import Any, Literal
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agent.client import FreeLLMAPIClient
from agent.react_loop import run_react_loop
from config import Settings, get_settings
from tools.registry import ToolRegistry, create_default_registry

app = FastAPI(
    title="Mi Agente IA — Backend",
    description="Backend FastAPI con bucle ReAct / Tool Calling sobre FreeLLMAPI (Fase 1).",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = ""
    name: str | None = None
    tool_call_id: str | None = None


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1)
    model: str | None = None


def get_llm_client(settings: Settings = Depends(get_settings)) -> FreeLLMAPIClient:
    return FreeLLMAPIClient(settings=settings)


def get_tool_registry() -> ToolRegistry:
    return create_default_registry()


@app.get("/health")
async def health(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    return {
        "status": "ok",
        "phase": 1,
        "freellmapi_base_url": settings.freellmapi_base_url,
        "max_iterations": settings.max_iterations,
    }


@app.get("/models")
async def list_models(
    settings: Settings = Depends(get_settings),
    client: FreeLLMAPIClient = Depends(get_llm_client),
) -> dict[str, Any]:
    available = await client.list_available_models()
    return {
        "fallback_list": settings.fallback_models,
        "available_from_freellmapi": available,
    }


@app.post("/chat")
async def chat(
    payload: ChatRequest,
    settings: Settings = Depends(get_settings),
    client: FreeLLMAPIClient = Depends(get_llm_client),
    registry: ToolRegistry = Depends(get_tool_registry),
) -> StreamingResponse:
    messages = [m.model_dump(exclude_none=True) for m in payload.messages]

    event_stream = run_react_loop(
        client=client,
        registry=registry,
        messages=messages,
        model=payload.model,
        max_iterations=settings.max_iterations,
    )

    return StreamingResponse(
        event_stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
