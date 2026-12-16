import logging
from typing import Any, AsyncIterator
from openai import AsyncOpenAI, APIError, APIConnectionError, RateLimitError, APITimeoutError

from config import Settings

logger = logging.getLogger(__name__)

GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class FreeLLMAPIClient:
    """Cliente OpenAI-compatible para FreeLLMAPI con verificación de /v1/models y fallback."""

    def __init__(self, settings: Settings, openai_client: AsyncOpenAI | None = None):
        self.settings = settings
        self.client = openai_client or AsyncOpenAI(
            base_url=settings.freellmapi_base_url,
            api_key=settings.freellmapi_api_key,
            timeout=60.0,
        )
        self.gemini_client: AsyncOpenAI | None = (
            AsyncOpenAI(
                base_url=GEMINI_OPENAI_BASE_URL,
                api_key=settings.gemini_api_key,
                timeout=60.0,
            )
            if settings.gemini_api_key
            else None
        )

    async def list_available_models(self) -> list[str]:
        """Consulta GET /v1/models en FreeLLMAPI para verificar modelos disponibles."""
        try:
            response = await self.client.models.list()
            return [m.id for m in response.data]
        except Exception as exc:
            logger.warning("No se pudo consultar /v1/models en FreeLLMAPI: %s", exc)
            return []

    async def resolve_model_candidates(self, requested_model: str | None = None) -> list[str]:
        """Ordena los modelos candidatos priorizando el solicitado y filtrando por disponibilidad si /v1/models responde."""
        fallback = list(self.settings.fallback_models)
        if requested_model and requested_model not in fallback:
            candidates = [requested_model, *fallback]
        elif requested_model:
            candidates = [requested_model, *[m for m in fallback if m != requested_model]]
        else:
            candidates = fallback

        available = await self.list_available_models()
        if not available:
            return candidates

        available_set = set(available)
        filtered = [m for m in candidates if m in available_set or m == "auto"]
        return filtered or candidates

    async def stream_chat_completion(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        requested_model: str | None = None,
    ) -> tuple[str, AsyncIterator[Any]]:
        """
        Intenta abrir un stream de chat/completions recorriendo la cadena de fallback.
        Retorna (modelo_seleccionado, async_iterator_de_chunks).
        """
        candidates = await self.resolve_model_candidates(requested_model)
        last_error: Exception | None = None

        for model in candidates:
            try:
                stream = await self.client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=tools or None,
                    tool_choice="auto" if tools else None,
                    stream=True,
                )
                return model, stream
            except (RateLimitError, APIConnectionError, APITimeoutError, APIError) as exc:
                logger.warning("Modelo %s falló (%s), intentando siguiente respaldo...", model, exc)
                last_error = exc
                continue

        if self.gemini_client is not None:
            try:
                stream = await self.gemini_client.chat.completions.create(
                    model=self.settings.gemini_model,
                    messages=messages,
                    tools=tools or None,
                    tool_choice="auto" if tools else None,
                    stream=True,
                )
                return self.settings.gemini_model, stream
            except Exception as exc:
                logger.warning("Respaldo externo Gemini (%s) también falló: %s", self.settings.gemini_model, exc)
                last_error = exc

        raise RuntimeError(f"Todos los modelos de respaldo fallaron. Último error: {last_error}")
