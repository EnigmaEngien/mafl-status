"""Exact, credential-free umbrelOS widget serialization."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import ServiceStatus, Status, StatusSnapshot


class FourStatsItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    text: str
    subtext: str


class ThreeStatsItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    icon: str
    text: str
    subtext: str


class UmbrelWidgetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["four-stats"] = "four-stats"
    refresh: str
    link: str = ""
    items: list[FourStatsItem] = Field(min_length=4, max_length=4)


class CraftyWidgetResponse(UmbrelWidgetResponse):
    pass


class PlayitWidgetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["three-stats"] = "three-stats"
    refresh: str
    link: str = ""
    items: list[ThreeStatsItem] = Field(min_length=3, max_length=3)


def _status_value_text(status: Status) -> str:
    return {
        Status.ONLINE: "Online",
        Status.OFFLINE: "Offline",
        Status.DEGRADED: "Eingeschränkt",
        Status.UNKNOWN: "Unbekannt",
    }[status]


def _status_text(service: ServiceStatus) -> str:
    return _status_value_text(service.status)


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
    return FourStatsItem(title="Minecraft", text=_status_text(service), subtext="LAN")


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


def build_crafty_widget_response(
    snapshot: StatusSnapshot, *, refresh_seconds: int = 30
) -> CraftyWidgetResponse:
    metrics = snapshot.crafty_metrics
    if metrics is None:
        return CraftyWidgetResponse(
            refresh=f"{refresh_seconds}s",
            items=[
                FourStatsItem(title=title, text="—", subtext="Nicht verfügbar")
                for title in ("Server", "Spieler", "CPU", "RAM")
            ],
        )
    running = metrics.servers_running
    total = metrics.servers_total
    players = metrics.players_online
    cpu = metrics.host_cpu_percent
    ram = metrics.host_ram_percent
    ram_detail = "Host (Crafty)"
    if metrics.host_ram_used and metrics.host_ram_total:
        ram_detail = f"{metrics.host_ram_used} / {metrics.host_ram_total}"
    elif metrics.status == Status.UNKNOWN:
        ram_detail = "API-Token fehlt"
    return CraftyWidgetResponse(
        refresh=f"{refresh_seconds}s",
        items=[
            FourStatsItem(
                title="Server",
                text=f"{running}/{total}" if running is not None and total is not None else "—",
                subtext="läuft" if running is not None else "Nicht verfügbar",
            ),
            FourStatsItem(
                title="Spieler",
                text=str(players) if players is not None else "—",
                subtext="online" if players is not None else "Nicht verfügbar",
            ),
            FourStatsItem(
                title="CPU",
                text=f"{cpu:.1f} %" if cpu is not None else "—",
                subtext="Host (Crafty)" if cpu is not None else "Nicht verfügbar",
            ),
            FourStatsItem(
                title="RAM",
                text=f"{ram:.1f} %" if ram is not None else "—",
                subtext=ram_detail if ram is not None else "Nicht verfügbar",
            ),
        ],
    )


def build_playit_widget_response(
    snapshot: StatusSnapshot, *, refresh_seconds: int = 30
) -> PlayitWidgetResponse:
    services = {service.id: service for service in snapshot.services}
    tunnel = services["tunnel"]
    public_text = (
        "Nicht konfiguriert" if tunnel.status == Status.UNKNOWN else _status_text(tunnel)
    )
    agent = snapshot.playit_agent
    agent_text = _status_value_text(agent.status) if agent else "Unbekannt"
    return PlayitWidgetResponse(
        refresh=f"{refresh_seconds}s",
        items=[
            ThreeStatsItem(
                icon="server", text=_status_text(services["crafty"]), subtext="Crafty"
            ),
            ThreeStatsItem(icon="link", text=agent_text, subtext="Tunnel verbunden"),
            ThreeStatsItem(icon="globe", text=public_text, subtext="Online"),
        ],
    )
