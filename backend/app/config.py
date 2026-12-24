"""Settings, read from the environment (or a local .env file)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_prefix="TS_", extra="ignore")

    environment: str = "development"  # or "production"
    database_url: str = f"sqlite:///{ROOT / 'data' / 'traffic_sentinel.db'}"
    cors_origins: str = "http://localhost:8000"  # comma-separated
    # Number of trusted reverse proxies in front of the app. 0 ignores X-Forwarded-For.
    trusted_proxies: int = 0
    background_sync: bool = True
    # "met-norway" allows commercial use; the free "open-meteo" service does not.
    weather_source: Literal["open-meteo", "met-norway"] = "open-meteo"
    http_user_agent: str = "traffic-sentinel/2.0 (+https://github.com/traffic-sentinel)"
    # A long random string. USSD reporting is off while this is empty.
    ussd_token: str = ""
    max_upload_bytes: int = 5_000_000

    @field_validator("database_url")
    @classmethod
    def _use_psycopg(cls, url: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    @property
    def production(self) -> bool:
        return self.environment == "production"

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def countries() -> dict[str, dict]:
    return json.loads((ROOT / "config" / "countries.json").read_text(encoding="utf-8"))
