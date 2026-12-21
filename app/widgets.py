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


def _binary_text(status: Status) -> str:
    """Widgets report reachability only; degraded and unknown read as Offline."""
    return "Online" if status == Status.ONLINE else "Offline"


def build_widget_response(
    snapshot: StatusSnapshot, *, refresh_seconds: int = 30
) -> UmbrelWidgetResponse:
    services = {service.id: service for service in snapshot.services}
    tunnels_online = any(
        tunnel.status == Status.ONLINE for tunnel in snapshot.tunnels
    )
    return UmbrelWidgetResponse(
        refresh=f"{refresh_seconds}s",
        items=[
            FourStatsItem(
                title="Crafty",
                text=_binary_text(services["crafty"].status),
                subtext="WebUI",
            ),
            FourStatsItem(
                title="Minecraft",
                text=_binary_text(services["minecraft"].status),
                subtext="LAN",
            ),
            FourStatsItem(
                title="Playit",
                text=_binary_text(services["playit"].status),
                subtext="WebUI",
            ),
            FourStatsItem(
                title="Tunnels",
                text="Online" if tunnels_online else "Offline",
                subtext="End-to-End",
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
    tunnels = snapshot.tunnels
    tunnels_online = sum(
        1 for tunnel in tunnels if tunnel.status == Status.ONLINE
    )
    return PlayitWidgetResponse(
        refresh=f"{refresh_seconds}s",
        items=[
            ThreeStatsItem(
                icon="server", text=_status_text(services["crafty"]), subtext="Crafty"
            ),
            ThreeStatsItem(
                icon="link", text=f"{tunnels_online}/{len(tunnels)}", subtext="Tunnels"
            ),
            ThreeStatsItem(
                icon="globe",
                text=_binary_text(services["playit"].status),
                subtext="Playit",
            ),
        ],
    )
