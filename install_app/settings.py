"""Настройки установщика SeisFlow (`settings/install.json`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InstallSettings(BaseModel):
    """Таймауты установки в секундах; значения — из настроек, не хардкод."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["1.0"]
    sync_timeout_seconds: int = Field(gt=0)
    download_timeout_seconds: int = Field(gt=0)
    version_check_timeout_seconds: int = Field(gt=0)
