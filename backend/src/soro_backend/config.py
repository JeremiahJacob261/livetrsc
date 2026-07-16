from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Validated process configuration.

    Production deliberately refuses wildcard origins and unauthenticated mode.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_ENV: Literal["development", "test", "production"] = "development"
    ALLOWED_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    AUTH_MODE: Literal["off", "token"] = "off"
    SESSION_SIGNING_SECRET: SecretStr | None = None
    TURNSTILE_SECRET: SecretStr | None = None
    PUBLIC_BASE_URL: str = "http://localhost:8000"

    MAX_SESSION_SECONDS: int = Field(3600, ge=60, le=3600)
    MAX_SESSIONS_PER_CONTAINER: int = Field(2, ge=1, le=8)
    MAX_CONTAINERS: int = Field(10, ge=1, le=100)
    AUDIO_QUEUE_SECONDS: float = Field(3.0, ge=1.0, le=10.0)
    OUTBOUND_QUEUE_SIZE: int = Field(128, ge=16, le=1024)
    FINAL_TRANSLATION_QUEUE_SIZE: int = Field(16, ge=2, le=64)
    MAX_BINARY_FRAME_BYTES: int = Field(2560, ge=640, le=65_536)
    MAX_JSON_MESSAGE_BYTES: int = Field(8192, ge=1024, le=65_536)

    INITIAL_MESSAGE_TIMEOUT_SECONDS: float = Field(5.0, ge=1.0, le=15.0)
    HEARTBEAT_INTERVAL_SECONDS: float = Field(10.0, ge=2.0, le=60.0)
    CLIENT_INACTIVITY_WARNING_SECONDS: float = Field(20.0, ge=5.0, le=120.0)
    HEARTBEAT_TIMEOUT_SECONDS: float = Field(30.0, ge=10.0, le=180.0)
    INFERENCE_TIMEOUT_SECONDS: float = Field(20.0, ge=1.0, le=120.0)

    ENGLISH_CHUNK_SECONDS: float = Field(0.08, ge=0.04, le=1.0)
    ENGLISH_RIGHT_CONTEXT_SECONDS: float = Field(0.24, ge=0.08, le=2.0)
    ENGLISH_LEFT_CONTEXT_SECONDS: float = Field(5.6, ge=1.0, le=30.0)
    YORUBA_INFERENCE_INTERVAL_MS: int = Field(800, ge=320, le=2000)
    YORUBA_CONTEXT_SECONDS: float = Field(5.0, ge=2.0, le=10.0)
    STABILITY_MS: int = Field(700, ge=100, le=3000)
    TRANSLATION_MIN_INTERVAL_MS: int = Field(500, ge=300, le=2000)
    TRANSLATION_MIN_NEW_TOKENS: int = Field(4, ge=1, le=20)
    TRANSLATION_CONTEXT_SENTENCES: int = Field(2, ge=0, le=4)
    TRANSLATION_MAX_INPUT_TOKENS: int = Field(256, ge=32, le=1024)

    VAD_MODE: int = Field(2, ge=0, le=3)
    VAD_SPEECH_START_MS: int = Field(100, ge=20, le=1000)
    VAD_FINAL_SILENCE_MS: int = Field(600, ge=100, le=3000)
    VAD_MAX_SEGMENT_SECONDS: float = Field(15.0, ge=2.0, le=60.0)
    VAD_MIN_SPEECH_MS: int = Field(200, ge=20, le=2000)
    VAD_PREROLL_MS: int = Field(200, ge=0, le=1000)

    HF_HOME: Path = Path("/models")
    LOG_LEVEL: str = "INFO"
    METRICS_ENABLED: bool = True
    METRICS_TOKEN: SecretStr | None = None
    USE_FAKE_MODELS: bool = False

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        return value

    @field_validator("ALLOWED_ORIGINS")
    @classmethod
    def unique_origins(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(origin.rstrip("/") for origin in value))

    @model_validator(mode="after")
    def validate_security(self) -> Settings:
        if self.APP_ENV == "production":
            if self.AUTH_MODE == "off":
                raise ValueError("AUTH_MODE=off is allowed only in development and test")
            if not self.ALLOWED_ORIGINS or "*" in self.ALLOWED_ORIGINS:
                raise ValueError("production requires an exact non-wildcard origin allowlist")
        if self.AUTH_MODE == "token":
            secret = self.SESSION_SIGNING_SECRET
            if secret is None or len(secret.get_secret_value()) < 32:
                raise ValueError(
                    "token auth requires SESSION_SIGNING_SECRET of at least 32 characters"
                )
        if self.HEARTBEAT_TIMEOUT_SECONDS <= self.HEARTBEAT_INTERVAL_SECONDS:
            raise ValueError("HEARTBEAT_TIMEOUT_SECONDS must exceed heartbeat interval")
        return self

    @property
    def audio_queue_frames(self) -> int:
        return max(1, int(self.AUDIO_QUEUE_SECONDS / 0.02))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
