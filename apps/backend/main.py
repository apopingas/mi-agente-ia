from contextlib import asynccontextmanager
from typing import Any, Literal
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from agent.client import FreeLLMAPIClient
from agent.react_loop import run_react_loop
from config import Settings, get_settings
from tools.drive_tools import GoogleDriveBridge
from tools.e2b_tools import E2BSandboxManager
from tools.registry import ToolRegistry, create_default_registry

_sandbox_manager: E2BSandboxManager | None = None
_drive_bridge: GoogleDriveBridge | None = None


def get_sandbox_manager(settings: Settings = Depends(get_settings)) -> E2BSandboxManager:
    global _sandbox_manager
    if _sandbox_manager is None:
        _sandbox_manager = E2BSandboxManager(settings)
    return _sandbox_manager


def get_drive_bridge(
    settings: Settings = Depends(get_settings),
    sandbox_manager: E2BSandboxManager = Depends(get_sandbox_manager),
) -> GoogleDriveBridge:
    global _drive_bridge
    if _drive_bridge is None:
        _drive_bridge = GoogleDriveBridge(settings, sandbox_manager)
    return _drive_bridge


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    if _sandbox_manager is not None:
        await _sandbox_manager.close()


app = FastAPI(
    title="Mi Agente IA — Backend",
    description="Backend FastAPI con bucle ReAct, E2B Sandbox y Google Drive OAuth (Fase 2).",
    version="0.2.0",
    lifespan=lifespan,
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


def get_tool_registry(
    settings: Settings = Depends(get_settings),
    sandbox_manager: E2BSandboxManager = Depends(get_sandbox_manager),
    drive_bridge: GoogleDriveBridge = Depends(get_drive_bridge),
) -> ToolRegistry:
    return create_default_registry(
        settings=settings,
        sandbox_manager=sandbox_manager,
        drive_bridge=drive_bridge,
    )


@app.get("/health")
async def health(
    settings: Settings = Depends(get_settings),
    drive_bridge: GoogleDriveBridge = Depends(get_drive_bridge),
) -> dict[str, Any]:
    return {
        "status": "ok",
        "phase": 2,
        "freellmapi_base_url": settings.freellmapi_base_url,
        "e2b_configured": bool(settings.e2b_api_key),
        "google_drive_connected": drive_bridge.is_connected(),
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


@app.get("/auth/google/status")
async def google_auth_status(
    settings: Settings = Depends(get_settings),
    drive_bridge: GoogleDriveBridge = Depends(get_drive_bridge),
) -> dict[str, Any]:
    return {
        "connected": drive_bridge.is_connected(),
        "folder": f"/{settings.google_drive_folder_name}",
        "oauth_configured": bool(settings.google_client_id and settings.google_client_secret),
    }


@app.get("/auth/google/login")
async def google_auth_login(
    redirect: bool = Query(default=False),
    drive_bridge: GoogleDriveBridge = Depends(get_drive_bridge),
):
    try:
        auth_url, state = drive_bridge.get_authorization_url()
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if redirect:
        return RedirectResponse(url=auth_url)
    return {"authorization_url": auth_url, "state": state}


@app.get("/auth/google/callback")
async def google_auth_callback(
    code: str = Query(...),
    drive_bridge: GoogleDriveBridge = Depends(get_drive_bridge),
) -> dict[str, Any]:
    try:
        return drive_bridge.exchange_code(code)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Error en OAuth callback: {exc}") from exc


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
