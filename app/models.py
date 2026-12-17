"""Public, credential-free status models."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal


from pydantic import BaseModel, ConfigDict, Field


class Status(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"
    UNKNOWN = "unknown"


class PublicModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MinecraftStatus(PublicModel):
    status: Status
    latency_ms: int | None = Field(default=None, ge=0)
    players_online: int | None = Field(default=None, ge=0)
    players_max: int | None = Field(default=None, ge=0)
    version: str | None = None
    checked_at: datetime
    error: str | None = None


class ServiceStatus(PublicModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")
    name: str = Field(min_length=1, max_length=64)
    status: Status
    latency_ms: int | None = Field(default=None, ge=0)
    checked_at: datetime
    error: str | None = None
    minecraft: MinecraftStatus | None = None


class StatusSnapshot(PublicModel):
    status: Status
    checked_at: datetime
    refresh_after_seconds: int = Field(default=30, ge=5, le=3600)
    services: list[ServiceStatus]


class HealthResponse(PublicModel):
    status: Literal["ok"] = "ok"
