from datetime import UTC, datetime

from app.models import MinecraftStatus, ServiceStatus, Status, StatusSnapshot
from app.widgets import UmbrelWidgetResponse, build_widget_response

CHECKED_AT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def service(
    service_id: str,
    status: Status,
    *,
    minecraft: MinecraftStatus | None = None,
) -> ServiceStatus:
    return ServiceStatus(
        id=service_id,
        name=service_id.title(),
        status=status,
        checked_at=CHECKED_AT,
        minecraft=minecraft,
    )


def snapshot(tunnel_status: Status = Status.ONLINE) -> StatusSnapshot:
    minecraft = MinecraftStatus(
        status=Status.ONLINE,
        players_online=3,
        players_max=20,
        version="Fixture 1.0",
        checked_at=CHECKED_AT,
    )
    return StatusSnapshot(
        status=Status.DEGRADED,
        checked_at=CHECKED_AT,
        services=[
            service("crafty", Status.ONLINE),
            service("playit", Status.OFFLINE),
            service("minecraft", Status.ONLINE, minecraft=minecraft),
            service("tunnel", tunnel_status),
            service("extra", Status.ONLINE),
        ],
    )


def test_exact_four_stats_widget_schema() -> None:
    widget = build_widget_response(snapshot(), refresh_seconds=30)
    assert isinstance(widget, UmbrelWidgetResponse)
    assert widget.model_dump(mode="json") == {
        "type": "four-stats",
        "refresh": "30s",
        "link": "",
        "items": [
            {"title": "Crafty", "text": "Online", "subtext": "WebUI"},
            {"title": "Minecraft", "text": "3/20", "subtext": "Spieler online"},
            {"title": "Playit", "text": "Offline", "subtext": "WebUI"},
            {"title": "Tunnel", "text": "Online", "subtext": "End-to-End"},
        ],
    }


def test_unconfigured_tunnel_is_not_reported_offline() -> None:
    widget = build_widget_response(snapshot(Status.UNKNOWN), refresh_seconds=45)
    assert widget.model_dump(mode="json")["items"][3] == {
        "title": "Tunnel",
        "text": "Nicht konfiguriert",
        "subtext": "Playit",
    }
    assert widget.refresh == "45s"


def test_widget_has_exactly_four_string_valued_items() -> None:
    widget = build_widget_response(snapshot())
    assert len(widget.items) == 4
    assert all(
        isinstance(value, str)
        for item in widget.items
        for value in (item.title, item.text, item.subtext)
    )
