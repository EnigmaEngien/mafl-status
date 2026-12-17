"""Exact, credential-free umbrelOS ``four-stats`` widget serialization."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import ServiceStatus, Status, StatusSnapshot


class FourStatsItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    text: str
    subtext: str


class UmbrelWidgetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["four-stats"] = "four-stats"
    refresh: str
    link: str = ""
    items: list[FourStatsItem] = Field(min_length=4, max_length=4)


def _status_text(service: ServiceStatus) -> str:
    return {
        Status.ONLINE: "Online",
        Status.OFFLINE: "Offline",
        Status.DEGRADED: "Eingeschränkt",
        Status.UNKNOWN: "Unbekannt",
    }[service.status]


def _minecraft_item(service: ServiceStatus) -> FourStatsItem:
    minecraft = service.minecraft
    if (
        service.status == Status.ONLINE
        and minecraft is not None
        and minecraft.players_online is not None
        and minecraft.players_max is not None
    ):
        return FourStatsItem(
            title="Minecraft",
            text=f"{minecraft.players_online}/{minecraft.players_max}",
            subtext="Spieler online",
        )
    return FourStatsItem(
        title="Minecraft", text=_status_text(service), subtext="LAN"
    )


def build_widget_response(
    snapshot: StatusSnapshot, *, refresh_seconds: int = 30
) -> UmbrelWidgetResponse:
    services = {service.id: service for service in snapshot.services}
    tunnel = services["tunnel"]
    tunnel_text = (
        "Nicht konfiguriert" if tunnel.status == Status.UNKNOWN else _status_text(tunnel)
    )
    return UmbrelWidgetResponse(
        refresh=f"{refresh_seconds}s",
        items=[
            FourStatsItem(
                title="Crafty", text=_status_text(services["crafty"]), subtext="WebUI"
            ),
            _minecraft_item(services["minecraft"]),
            FourStatsItem(
                title="Playit", text=_status_text(services["playit"]), subtext="WebUI"
            ),
            FourStatsItem(
                title="Tunnel",
                text=tunnel_text,
                subtext="End-to-End" if tunnel.status != Status.UNKNOWN else "Playit",
            ),
        ],
    )
