from datetime import UTC, datetime

import pytest

from app.models import MinecraftStatus, ServiceStatus, Status, StatusSnapshot
from app.widgets import (
    PlayitWidgetResponse,
    UmbrelWidgetResponse,
    build_playit_widget_response,
    build_widget_response,
)

CHECKED_AT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
FORBIDDEN_TEXTS = {"Nicht konfiguriert", "Unbekannt", "Eingeschränkt"}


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


def tunnel_result(index: int, status: Status) -> ServiceStatus:
    return ServiceStatus(
        id=f"tunnel-{index}",
        name=f"Playit Tunnel {index}",
        status=status,
        checked_at=CHECKED_AT,
        minecraft=MinecraftStatus(status=status, checked_at=CHECKED_AT),
    )


def snapshot(
    tunnels=(),
    *,
    crafty: Status = Status.ONLINE,
    playit: Status = Status.ONLINE,
    lan: Status = Status.ONLINE,
) -> StatusSnapshot:
    minecraft = MinecraftStatus(
        status=lan,
        players_online=4 if lan == Status.ONLINE else None,
        players_max=20 if lan == Status.ONLINE else None,
        checked_at=CHECKED_AT,
    )
    return StatusSnapshot(
        status=Status.DEGRADED,
        checked_at=CHECKED_AT,
        services=[
            service("crafty", crafty),
            service("playit", playit),
            service("minecraft", lan, minecraft=minecraft),
            service("tunnel", Status.OFFLINE),
            service("extra", Status.ONLINE),
        ],
        tunnels=list(tunnels),
    )


def test_exact_four_stats_widget_schema_acceptance() -> None:
    tunnels = [
        tunnel_result(1, Status.ONLINE),
        tunnel_result(2, Status.OFFLINE),
        tunnel_result(3, Status.ONLINE),
    ]
    widget = build_widget_response(snapshot(tunnels), refresh_seconds=30)
    assert isinstance(widget, UmbrelWidgetResponse)
    assert widget.model_dump(mode="json") == {
        "type": "four-stats",
        "refresh": "30s",
        "link": "",
        "items": [
            {"title": "Crafty", "text": "Online", "subtext": "WebUI"},
            {"title": "Minecraft", "text": "Online", "subtext": "LAN"},
            {"title": "Playit", "text": "Online", "subtext": "WebUI"},
            {"title": "Tunnels", "text": "Online", "subtext": "End-to-End"},
        ],
    }


def test_exact_playit_widget_schema_acceptance() -> None:
    tunnels = [
        tunnel_result(1, Status.ONLINE),
        tunnel_result(2, Status.OFFLINE),
        tunnel_result(3, Status.ONLINE),
    ]
    widget = build_playit_widget_response(snapshot(tunnels), refresh_seconds=30)
    assert isinstance(widget, PlayitWidgetResponse)
    assert widget.model_dump(mode="json")["items"] == [
        {"icon": "server", "text": "Online", "subtext": "Crafty"},
        {"icon": "link", "text": "2/3", "subtext": "Tunnels"},
        {"icon": "globe", "text": "Online", "subtext": "Playit"},
    ]


@pytest.mark.parametrize(
    ("statuses", "general_text", "playit_text"),
    [
        ([], "Offline", "0/0"),
        ([Status.OFFLINE], "Offline", "0/1"),
        ([Status.ONLINE], "Online", "1/1"),
        (
            [Status.ONLINE, Status.OFFLINE, Status.OFFLINE],
            "Online",
            "1/3",
        ),
        ([Status.ONLINE, Status.ONLINE, Status.ONLINE], "Online", "3/3"),
    ],
)
def test_widget_status_matrix(
    statuses: list[Status], general_text: str, playit_text: str
) -> None:
    tunnels = [tunnel_result(index + 1, value) for index, value in enumerate(statuses)]
    general = build_widget_response(snapshot(tunnels))
    playit = build_playit_widget_response(snapshot(tunnels))
    assert general.items[3].title == "Tunnels"
    assert general.items[3].text == general_text
    assert general.items[3].subtext == "End-to-End"
    assert playit.items[1].icon == "link"
    assert playit.items[1].text == playit_text
    assert playit.items[1].subtext == "Tunnels"


def test_minecraft_widget_shows_reachability_not_players() -> None:
    online = build_widget_response(snapshot())
    assert online.items[1].model_dump() == {
        "title": "Minecraft",
        "text": "Online",
        "subtext": "LAN",
    }
    offline = build_widget_response(snapshot(lan=Status.OFFLINE))
    assert offline.items[1].model_dump() == {
        "title": "Minecraft",
        "text": "Offline",
        "subtext": "LAN",
    }


def test_playit_webui_item_reflects_webui_not_tunnels() -> None:
    tunnels = [tunnel_result(1, Status.ONLINE)]
    widget = build_playit_widget_response(snapshot(tunnels, playit=Status.OFFLINE))
    assert widget.items[2].model_dump() == {
        "icon": "globe",
        "text": "Offline",
        "subtext": "Playit",
    }
    assert widget.items[1].text == "1/1"


def test_unknown_and_degraded_states_are_never_widget_text() -> None:
    tunnels = [tunnel_result(1, Status.UNKNOWN), tunnel_result(2, Status.DEGRADED)]
    for widget in (
        build_widget_response(snapshot(tunnels, lan=Status.UNKNOWN)),
        build_playit_widget_response(snapshot(tunnels, lan=Status.UNKNOWN)),
    ):
        for item in widget.items:
            values = (
                (item.title, item.text, item.subtext)
                if hasattr(item, "title")
                else (item.icon, item.text, item.subtext)
            )
            assert not FORBIDDEN_TEXTS.intersection(values)


def test_widget_has_exactly_four_string_valued_items() -> None:
    widget = build_widget_response(snapshot())
    assert len(widget.items) == 4
    assert all(
        isinstance(value, str)
        for item in widget.items
        for value in (item.title, item.text, item.subtext)
    )
