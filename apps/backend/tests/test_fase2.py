import io
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from config import Settings
from main import app, get_llm_client, get_tool_registry
from tests.test_agent import FakeStream, make_chunk, make_tc, parse_sse_events
from tools.drive_tools import GoogleDriveBridge
from tools.e2b_tools import E2BSandboxManager
from tools.registry import create_default_registry


class FakeSandbox:
    def __init__(self):
        self.storage: dict[str, bytes | str] = {}
        self.commands_log: list[str] = []
        self.commands = SimpleNamespace(run=self._run_cmd)
        self.files = SimpleNamespace(
            read=self._read_file,
            write=self._write_file,
            list=self._list_files,
        )

    def _run_cmd(self, command: str):
        self.commands_log.append(command)
        return SimpleNamespace(exit_code=0, stdout=f"ran:{command}", stderr="")

    def _read_file(self, path: str, format: str = "text"):
        val = self.storage[path]
        if format == "bytes":
            return val.encode("utf-8") if isinstance(val, str) else val
        return val.decode("utf-8") if isinstance(val, bytes) else val

    def _write_file(self, path: str, content):
        self.storage[path] = content

    def _list_files(self, dir_path: str):
        return [
            SimpleNamespace(name=k.split("/")[-1], path=k, type="file")
            for k in self.storage
            if k.startswith(dir_path.rstrip("/")) or dir_path == "."
        ]


@pytest.mark.asyncio
async def test_e2b_tools_write_read_list_and_run_bash():
    settings = Settings(E2B_API_KEY="test-e2b")
    fake_sb = FakeSandbox()
    manager = E2BSandboxManager(settings=settings, sandbox=fake_sb)

    write_res = json.loads(await manager.write_file("/home/user/hello.py", "print('hola')"))
    assert write_res["ok"] is True

    read_res = json.loads(await manager.read_file("/home/user/hello.py"))
    assert read_res["ok"] is True
    assert read_res["content"] == "print('hola')"

    list_res = json.loads(await manager.list_files("/home/user"))
    assert list_res["ok"] is True
    assert any(e["name"] == "hello.py" for e in list_res["entries"])

    bash_res = json.loads(await manager.run_bash("python3 /home/user/hello.py"))
    assert bash_res["ok"] is True
    assert bash_res["exit_code"] == 0
    assert "ran:python3 /home/user/hello.py" in bash_res["stdout"]


@pytest.mark.asyncio
async def test_google_drive_download_and_upload_bridge():
    settings = Settings(GOOGLE_DRIVE_FOLDER_NAME="AgenteIA")
    fake_sb = FakeSandbox()
    manager = E2BSandboxManager(settings=settings, sandbox=fake_sb)

    mock_service = MagicMock()
    files_resource = mock_service.files.return_value

    # 1) _ensure_agent_folder -> encuentra AgenteIA
    # 2) drive_download -> encuentra reporte.txt
    # 3) _ensure_agent_folder -> encuentra AgenteIA
    # 4) drive_upload -> no existe salida.txt, crea archivo nuevo
    files_resource.list.return_value.execute.side_effect = [
        {"files": [{"id": "folder_1", "name": "AgenteIA"}]},
        {"files": [{"id": "file_1", "name": "reporte.txt"}]},
        {"files": [{"id": "folder_1", "name": "AgenteIA"}]},
        {"files": []},
    ]
    files_resource.create.return_value.execute.return_value = {"id": "file_2", "name": "salida.txt"}

    # Mock get_media para MediaIoBaseDownload
    mock_request = MagicMock()
    mock_request.execute.return_value = None
    files_resource.get_media.return_value = mock_request

    class FakeDownloader:
        def __init__(self, buf: io.BytesIO, _req):
            self._buf = buf

        def next_chunk(self):
            self._buf.write(b"contenido desde drive")
            return None, True

    import tools.drive_tools as dt_mod
    original_downloader = dt_mod.MediaIoBaseDownload
    dt_mod.MediaIoBaseDownload = FakeDownloader
    try:
        bridge = GoogleDriveBridge(settings=settings, sandbox_manager=manager, drive_service=mock_service)

        dl_res = json.loads(await bridge.drive_download("reporte.txt"))
        assert dl_res["ok"] is True
        assert dl_res["sandbox_path"] == "/home/user/reporte.txt"
        assert fake_sb.storage["/home/user/reporte.txt"] == b"contenido desde drive"

        fake_sb.storage["/home/user/salida.txt"] = "resultado procesado"
        up_res = json.loads(await bridge.drive_upload("/home/user/salida.txt"))
        assert up_res["ok"] is True
        assert up_res["action"] == "created"
        assert up_res["folder"] == "/AgenteIA"
    finally:
        dt_mod.MediaIoBaseDownload = original_downloader


def test_google_auth_status_and_login_endpoints():
    client = TestClient(app)
    status_resp = client.get("/auth/google/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["folder"] == "/AgenteIA"

    login_resp = client.get("/auth/google/login")
    assert login_resp.status_code == 400


def test_chat_sse_with_e2b_write_file_and_run_bash():
    settings = Settings(
        FREELLMAPI_BASE_URL="http://localhost:3001/v1",
        FREELLMAPI_API_KEY="test-key",
        MODEL_FALLBACK_LIST="qwen-test",
    )
    fake_sb = FakeSandbox()
    sb_manager = E2BSandboxManager(settings=settings, sandbox=fake_sb)
    drive_bridge = GoogleDriveBridge(settings=settings, sandbox_manager=sb_manager, drive_service=MagicMock())
    registry = create_default_registry(settings=settings, sandbox_manager=sb_manager, drive_bridge=drive_bridge)

    turn = {"count": 0}
    mock_openai = SimpleNamespace()
    mock_openai.models = SimpleNamespace(
        list=lambda: SimpleNamespace(data=[SimpleNamespace(id="qwen-test")])
    )

    async def list_models():
        return SimpleNamespace(data=[SimpleNamespace(id="qwen-test")])

    mock_openai.models.list = list_models

    async def fake_create(**kwargs):
        turn["count"] += 1
        if turn["count"] == 1:
            return FakeStream(
                [make_chunk(tool_calls=[make_tc(0, tc_id="tc_w", name="write_file", arguments='{"path": "/home/user/app.py", "content": "print(42)"}')])]
            )
        if turn["count"] == 2:
            return FakeStream(
                [make_chunk(tool_calls=[make_tc(0, tc_id="tc_b", name="run_bash", arguments='{"command": "python3 /home/user/app.py"}')])]
            )
        return FakeStream([make_chunk(content="Script ejecutado en E2B.")])

    mock_openai.chat = SimpleNamespace(completions=SimpleNamespace(create=fake_create))

    from agent.client import FreeLLMAPIClient
    app.dependency_overrides[get_llm_client] = lambda: FreeLLMAPIClient(settings=settings, openai_client=mock_openai)
    app.dependency_overrides[get_tool_registry] = lambda: registry

    try:
        client = TestClient(app)
        resp = client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "Crea y ejecuta app.py en E2B"}]},
        )
        assert resp.status_code == 200
        events = parse_sse_events(resp.text)
        tool_calls = [data["name"] for ev, data in events if ev == "tool_call"]
        assert tool_calls == ["write_file", "run_bash"]
        assert fake_sb.storage["/home/user/app.py"] == "print(42)"
        assert "python3 /home/user/app.py" in fake_sb.commands_log
        assert events[-1][0] == "done"
    finally:
        app.dependency_overrides.clear()
