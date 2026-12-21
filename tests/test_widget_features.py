from datetime import UTC, datetime

from app.models import (
    CraftyMetrics,
    MinecraftStatus,
    PlayitAgentStatus,
    ServiceStatus,
    Status,
    StatusSnapshot,
)
from app.widgets import build_crafty_widget_response, build_playit_widget_response

CHECKED_AT = datetime(2026, 1, 2, tzinfo=UTC)


def tunnel_result(index: int, status: Status) -> ServiceStatus:
    return ServiceStatus(
        id=f"tunnel-{index}",
        name=f"Playit Tunnel {index}",
        status=status,
        checked_at=CHECKED_AT,
        minecraft=MinecraftStatus(status=status, checked_at=CHECKED_AT),
    )


def snapshot() -> StatusSnapshot:
    return StatusSnapshot(
        status=Status.ONLINE,
        checked_at=CHECKED_AT,
        services=[
            ServiceStatus(
                id="crafty", name="Crafty", status=Status.ONLINE, checked_at=CHECKED_AT
            ),
            ServiceStatus(
                id="playit", name="Playit", status=Status.OFFLINE, checked_at=CHECKED_AT
            ),
            ServiceStatus(
                id="minecraft",
                name="Minecraft",
                status=Status.ONLINE,
                checked_at=CHECKED_AT,
            ),
            ServiceStatus(
                id="tunnel",
                name="Tunnel",
                status=Status.DEGRADED,
                checked_at=CHECKED_AT,
            ),
        ],
        tunnels=[
            tunnel_result(1, Status.ONLINE),
            tunnel_result(2, Status.OFFLINE),
            tunnel_result(3, Status.ONLINE),
        ],
        crafty_metrics=CraftyMetrics(
            status=Status.ONLINE,
            checked_at=CHECKED_AT,
            servers_running=2,
            servers_total=3,
            players_online=5,
            host_cpu_percent=12.34,
            host_ram_percent=56.0,
            host_ram_used="2.2 GB",
            host_ram_total="4.0 GB",
        ),
        playit_agent=PlayitAgentStatus(checked_at=CHECKED_AT),
    )


def test_crafty_widget_exact_schema() -> None:
    assert build_crafty_widget_response(snapshot(), refresh_seconds=45).model_dump(
        mode="json"
    ) == {
        "type": "four-stats",
        "refresh": "45s",
        "link": "",
        "items": [
            {"title": "Server", "text": "2/3", "subtext": "läuft"},
            {"title": "Spieler", "text": "5", "subtext": "online"},
            {"title": "CPU", "text": "12.3 %", "subtext": "Host (Crafty)"},
            {"title": "RAM", "text": "56.0 %", "subtext": "2.2 GB / 4.0 GB"},
        ],
    }


def test_playit_widget_exact_schema_uses_tunnel_counts() -> None:
    assert build_playit_widget_response(snapshot(), refresh_seconds=30).model_dump(
        mode="json"
    ) == {
        "type": "three-stats",
        "refresh": "30s",
        "link": "",
        "items": [
            {"icon": "server", "text": "Online", "subtext": "Crafty"},
            {"icon": "link", "text": "2/3", "subtext": "Tunnels"},
            {"icon": "globe", "text": "Offline", "subtext": "Playit"},
        ],
    }


def test_playit_widget_ignores_playit_agent_status() -> None:
    current = snapshot()
    current.playit_agent = PlayitAgentStatus(
        checked_at=CHECKED_AT, status=Status.ONLINE, error=None
    )
    widget = build_playit_widget_response(current)
    assert widget.items[1].text == "2/3"


def test_playit_widget_zero_tunnels_report_zero_over_zero() -> None:
    current = snapshot()
    current.tunnels = []
    widget = build_playit_widget_response(current)
    assert widget.items[1].model_dump() == {
        "icon": "link",
        "text": "0/0",
        "subtext": "Tunnels",
    }


def test_missing_metrics_are_explicitly_unknown() -> None:
    current = snapshot()
    current.crafty_metrics = None
    widget = build_crafty_widget_response(current)
    assert len(widget.items) == 4
    assert all(item.text == "—" for item in widget.items)
    assert all(item.subtext == "Nicht verfügbar" for item in widget.items)
