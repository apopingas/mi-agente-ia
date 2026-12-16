import asyncio
import io
import json
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

from config import Settings
from tools.e2b_tools import E2BSandboxManager

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.file"]


class GoogleDriveBridge:
    """Puente OAuth 2.0 entre Google Drive (/AgenteIA) y el sandbox E2B."""

    def __init__(
        self,
        settings: Settings,
        sandbox_manager: E2BSandboxManager,
        drive_service: Any | None = None,
    ):
        self.settings = settings
        self.sandbox_manager = sandbox_manager
        self._drive_service = drive_service

    def _client_config(self) -> dict[str, Any]:
        if not self.settings.google_client_id or not self.settings.google_client_secret:
            raise RuntimeError(
                "Faltan GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET para conectar Google Drive OAuth 2.0."
            )
        return {
            "web": {
                "client_id": self.settings.google_client_id,
                "client_secret": self.settings.google_client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [self.settings.google_redirect_uri],
            }
        }

    def get_authorization_url(self) -> tuple[str, str]:
        flow = Flow.from_client_config(
            self._client_config(),
            scopes=DRIVE_SCOPES,
            redirect_uri=self.settings.google_redirect_uri,
        )
        auth_url, state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
        )
        return auth_url, state

    def exchange_code(self, code: str) -> dict[str, Any]:
        flow = Flow.from_client_config(
            self._client_config(),
            scopes=DRIVE_SCOPES,
            redirect_uri=self.settings.google_redirect_uri,
        )
        flow.fetch_token(code=code)
        creds = flow.credentials
        token_path = Path(self.settings.google_token_path)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
        self._drive_service = None
        return {"connected": True, "token_path": str(token_path)}

    def _load_credentials(self) -> Credentials | None:
        token_path = Path(self.settings.google_token_path)
        creds: Credentials | None = None

        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), DRIVE_SCOPES)
        elif (
            self.settings.google_refresh_token
            and self.settings.google_client_id
            and self.settings.google_client_secret
        ):
            creds = Credentials(
                token=None,
                refresh_token=self.settings.google_refresh_token,
                token_uri="https://oauth2.googleapis.com/token",
                client_id=self.settings.google_client_id,
                client_secret=self.settings.google_client_secret,
                scopes=DRIVE_SCOPES,
            )

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            if token_path.parent.exists():
                token_path.write_text(creds.to_json(), encoding="utf-8")

        return creds

    def is_connected(self) -> bool:
        if self._drive_service is not None:
            return True
        creds = self._load_credentials()
        return creds is not None and (creds.valid or bool(creds.refresh_token))

    def _get_service(self) -> Any:
        if self._drive_service is not None:
            return self._drive_service
        creds = self._load_credentials()
        if creds is None:
            raise RuntimeError(
                "Google Drive no está autenticado. Inicia sesión en /auth/google/login o configura GOOGLE_REFRESH_TOKEN."
            )
        self._drive_service = build("drive", "v3", credentials=creds, cache_discovery=False)
        return self._drive_service

    def _ensure_agent_folder(self, service: Any) -> str:
        folder_name = self.settings.google_drive_folder_name
        query = (
            f"name = '{folder_name}' and "
            "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        )
        res = service.files().list(q=query, spaces="drive", fields="files(id, name)", pageSize=1).execute()
        files = res.get("files", [])
        if files:
            return files[0]["id"]

        created = (
            service.files()
            .create(
                body={"name": folder_name, "mimeType": "application/vnd.google-apps.folder"},
                fields="id",
            )
            .execute()
        )
        return created["id"]

    async def drive_download(self, filename: str) -> str:
        def _download_sync() -> tuple[str, bytes]:
            service = self._get_service()
            folder_id = self._ensure_agent_folder(service)
            query = f"name = '{filename}' and '{folder_id}' in parents and trashed = false"
            res = service.files().list(q=query, spaces="drive", fields="files(id, name)", pageSize=1).execute()
            files = res.get("files", [])
            if not files:
                raise FileNotFoundError(
                    f"No se encontró '{filename}' en la carpeta /{self.settings.google_drive_folder_name} de Google Drive."
                )

            file_id = files[0]["id"]
            request = service.files().get_media(fileId=file_id)
            buf = io.BytesIO()
            downloader = MediaIoBaseDownload(buf, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()
            return file_id, buf.getvalue()

        file_id, content_bytes = await asyncio.to_thread(_download_sync)
        sandbox_path = f"/home/user/{Path(filename).name}"
        await self.sandbox_manager.write_bytes(sandbox_path, content_bytes)
        return json.dumps(
            {
                "ok": True,
                "drive_file_id": file_id,
                "filename": filename,
                "sandbox_path": sandbox_path,
                "bytes": len(content_bytes),
            },
            ensure_ascii=False,
        )

    async def drive_upload(self, local_path: str) -> str:
        content_bytes = await self.sandbox_manager.read_bytes(local_path)
        filename = Path(local_path).name

        def _upload_sync() -> dict[str, Any]:
            service = self._get_service()
            folder_id = self._ensure_agent_folder(service)
            query = f"name = '{filename}' and '{folder_id}' in parents and trashed = false"
            res = service.files().list(q=query, spaces="drive", fields="files(id, name)", pageSize=1).execute()
            files = res.get("files", [])

            media = MediaIoBaseUpload(io.BytesIO(content_bytes), mimetype="application/octet-stream", resumable=False)
            if files:
                file_id = files[0]["id"]
                updated = service.files().update(fileId=file_id, media_body=media, fields="id, name").execute()
                return {"id": updated["id"], "name": updated["name"], "action": "updated"}

            created = (
                service.files()
                .create(
                    body={"name": filename, "parents": [folder_id]},
                    media_body=media,
                    fields="id, name",
                )
                .execute()
            )
            return {"id": created["id"], "name": created["name"], "action": "created"}

        result = await asyncio.to_thread(_upload_sync)
        return json.dumps(
            {
                "ok": True,
                "folder": f"/{self.settings.google_drive_folder_name}",
                "local_path": local_path,
                "bytes": len(content_bytes),
                **result,
            },
            ensure_ascii=False,
        )
