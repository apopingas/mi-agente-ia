import asyncio
import json
import logging
from typing import Any

from config import Settings

logger = logging.getLogger(__name__)


class E2BSandboxManager:
    """Gestiona el ciclo de vida de un sandbox E2B y expone run_bash, read_file, write_file y list_files."""

    def __init__(self, settings: Settings, sandbox: Any | None = None):
        self.settings = settings
        self._sandbox = sandbox
        self._lock = asyncio.Lock()

    async def get_sandbox(self) -> Any:
        if self._sandbox is not None:
            return self._sandbox

        async with self._lock:
            if self._sandbox is not None:
                return self._sandbox

            if not self.settings.e2b_api_key:
                raise RuntimeError(
                    "E2B_API_KEY no está configurada. Define E2B_API_KEY en tu entorno o Secrets de Hugging Face."
                )

            from e2b_code_interpreter import Sandbox

            self._sandbox = await asyncio.to_thread(
                Sandbox.create,
                api_key=self.settings.e2b_api_key,
                timeout=self.settings.e2b_sandbox_timeout,
            )
            return self._sandbox

    async def close(self) -> None:
        if self._sandbox is not None:
            try:
                await asyncio.to_thread(self._sandbox.kill)
            except Exception as exc:
                logger.warning("Error al cerrar sandbox E2B: %s", exc)
            finally:
                self._sandbox = None

    async def run_bash(self, command: str) -> str:
        sb = await self.get_sandbox()
        result = await asyncio.to_thread(sb.commands.run, command)
        return json.dumps(
            {
                "ok": result.exit_code == 0,
                "exit_code": result.exit_code,
                "stdout": result.stdout,
                "stderr": result.stderr,
            },
            ensure_ascii=False,
        )

    async def read_file(self, path: str) -> str:
        sb = await self.get_sandbox()
        content = await asyncio.to_thread(sb.files.read, path)
        return json.dumps(
            {"ok": True, "path": path, "content": content},
            ensure_ascii=False,
        )

    async def write_file(self, path: str, content: str) -> str:
        sb = await self.get_sandbox()
        await asyncio.to_thread(sb.files.write, path, content)
        return json.dumps(
            {"ok": True, "path": path, "bytes_written": len(content.encode("utf-8"))},
            ensure_ascii=False,
        )

    async def list_files(self, dir: str = ".") -> str:
        sb = await self.get_sandbox()
        entries = await asyncio.to_thread(sb.files.list, dir)
        items = [
            {
                "name": getattr(e, "name", str(e)),
                "path": getattr(e, "path", ""),
                "type": str(getattr(e, "type", "")),
            }
            for e in entries
        ]
        return json.dumps({"ok": True, "dir": dir, "entries": items}, ensure_ascii=False)

    async def read_bytes(self, path: str) -> bytes:
        sb = await self.get_sandbox()
        data = await asyncio.to_thread(sb.files.read, path, format="bytes")
        if isinstance(data, bytearray):
            return bytes(data)
        if isinstance(data, str):
            return data.encode("utf-8")
        return data

    async def write_bytes(self, path: str, data: bytes) -> None:
        sb = await self.get_sandbox()
        await asyncio.to_thread(sb.files.write, path, data)
