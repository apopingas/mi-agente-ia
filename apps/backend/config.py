from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    freellmapi_base_url: str = Field(
        default="http://localhost:3001/v1",
        alias="FREELLMAPI_BASE_URL",
    )
    freellmapi_api_key: str = Field(
        default="freellmapi-placeholder",
        alias="FREELLMAPI_API_KEY",
    )
    model_fallback_list: str = Field(
        default="qwen/qwen-2.5-72b-instruct,meta-llama/llama-3.3-70b-instruct,deepseek/deepseek-chat,auto",
        alias="MODEL_FALLBACK_LIST",
    )
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")

    # Fase 2: E2B Sandbox
    e2b_api_key: str = Field(default="", alias="E2B_API_KEY")
    e2b_sandbox_timeout: int = Field(default=300, ge=30, le=3600, alias="E2B_SANDBOX_TIMEOUT")

    # Fase 2: Google Drive OAuth 2.0
    google_client_id: str = Field(default="", alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(default="", alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: str = Field(
        default="http://localhost:7860/auth/google/callback",
        alias="GOOGLE_REDIRECT_URI",
    )
    google_refresh_token: str = Field(default="", alias="GOOGLE_REFRESH_TOKEN")
    google_token_path: str = Field(default="/tmp/google_drive_token.json", alias="GOOGLE_TOKEN_PATH")
    google_drive_folder_name: str = Field(default="AgenteIA", alias="GOOGLE_DRIVE_FOLDER_NAME")

    max_iterations: int = Field(default=10, ge=1, le=25, alias="MAX_ITERATIONS")
    port: int = Field(default=7860, alias="PORT")

    @property
    def fallback_models(self) -> list[str]:
        return [m.strip() for m in self.model_fallback_list.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
