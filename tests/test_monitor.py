import asyncio
import json
from datetime import UTC, datetime

import pytest

from app.config import load_settings
from app.models import MinecraftStatus, ServiceStatus, Status
from app.monitor import StatusMonitor, aggregate_status

CHECKED_AT = datetime(2026, 1, 2, tzinfo=UTC)


def service(service_id: str, status: Status) -> ServiceStatus:
    return ServiceStatus(
        id=service_id, name=service_id, status=status, checked_at=CHECKED_AT
    )


def minecraft(status: Status) -> MinecraftStatus:
    return MinecraftStatus(
        status=status,
        checked_at=CHECKED_AT,
        players_online=2 if status == Status.ONLINE else None,
        players_max=10 if status == Status.ONLINE else None,
        error="not configured" if status == Status.UNKNOWN else None,
    )


def tunnels_setting(endpoints: list[tuple[str, int]]) -> dict[str, str]:
    return {
        "PLAYIT_TUNNELS": json.dumps(
            [{"host": host, "port": port} for host, port in endpoints]
        )
    }


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([Status.UNKNOWN], Status.UNKNOWN),
        ([Status.UNKNOWN, Status.ONLINE], Status.ONLINE),
        ([Status.ONLINE, Status.ONLINE], Status.ONLINE),
        ([Status.OFFLINE, Status.UNKNOWN], Status.OFFLINE),
        ([Status.OFFLINE, Status.OFFLINE], Status.OFFLINE),
        ([Status.ONLINE, Status.OFFLINE], Status.DEGRADED),
        ([Status.ONLINE, Status.UNKNOWN, Status.OFFLINE], Status.DEGRADED),
    ],
)
def test_status_aggregation(statuses: list[Status], expected: Status) -> None:
    services = [service(f"service-{index}", value) for index, value in enumerate(statuses)]
    assert aggregate_status(services) == expected


@pytest.mark.asyncio
async def test_checks_run_together_and_cache_is_shared(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load_settings({"CACHE_SECONDS": "60"})
    monitor = StatusMonitor(settings)
    http_calls = 0
    minecraft_calls = 0

    async def http_check(service_id: str, name: str, url: str) -> ServiceStatus:
        nonlocal http_calls
        http_calls += 1
        await asyncio.sleep(0.01)
        return service(service_id, Status.ONLINE)

    async def minecraft_check(endpoint, **kwargs) -> MinecraftStatus:
        nonlocal minecraft_calls
        minecraft_calls += 1
        return minecraft(Status.ONLINE)

    monkeypatch.setattr(monitor._http, "check", http_check)
    monkeypatch.setattr("app.monitor.check_minecraft", minecraft_check)
    snapshots = await asyncio.gather(*(monitor.get_status() for _ in range(5)))
    assert http_calls == 2
    assert minecraft_calls == 1
    assert snapshots[0].status == Status.ONLINE
    assert [item.id for item in snapshots[0].services] == [
        "crafty",
        "playit",
        "minecraft",
        "tunnel",
    ]
    assert snapshots[0].tunnels == []
    assert snapshots[0].services[3].status == Status.UNKNOWN
    snapshots[0].services[0].name = "changed locally"
    assert snapshots[1].services[0].name == "crafty"

    await monitor.get_status()
    assert http_calls == 2
    assert minecraft_calls == 1


@pytest.mark.asyncio
async def test_each_tunnel_is_checked_independently_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = load_settings(
        tunnels_setting(
            [
                ("one.example", 25565),
                ("two.example", 25566),
                ("three.example", 25567),
            ]
        )
    )
    monitor = StatusMonitor(settings)
    seen_endpoints: list[tuple[str, int]] = []
    results_by_host = {
        "crafty_server_1": Status.ONLINE,
        "one.example": Status.ONLINE,
        "two.example": Status.OFFLINE,
        "three.example": Status.ONLINE,
    }

    async def http_check(service_id: str, name: str, url: str) -> ServiceStatus:
        return service(service_id, Status.ONLINE)

    async def minecraft_check(endpoint, **kwargs) -> MinecraftStatus:
        seen_endpoints.append((endpoint.host, endpoint.port))
        return minecraft(results_by_host[endpoint.host])

    monkeypatch.setattr(monitor._http, "check", http_check)
    monkeypatch.setattr("app.monitor.check_minecraft", minecraft_check)
    snapshot = await monitor.get_status()
    assert [(tunnel.id, tunnel.name, tunnel.status) for tunnel in snapshot.tunnels] == [
        ("tunnel-1", "Playit Tunnel 1", Status.ONLINE),
        ("tunnel-2", "Playit Tunnel 2", Status.OFFLINE),
        ("tunnel-3", "Playit Tunnel 3", Status.ONLINE),
    ]
    assert snapshot.services[3].status == Status.DEGRADED
    assert snapshot.status == Status.DEGRADED
    # The LAN check runs once against the configured LAN endpoint and never
    # against a public tunnel endpoint.
    assert seen_endpoints.count(("crafty_server_1", 25565)) == 1
    assert {host for host, _ in seen_endpoints} == {
        "crafty_server_1",
        "one.example",
        "two.example",
        "three.example",
    }
    assert len(seen_endpoints) == 4
    # Public output carries synthetic identities only, never target addresses.
    assert "example" not in snapshot.model_dump_json()
    assert all("example" not in tunnel.name for tunnel in snapshot.tunnels)


@pytest.mark.asyncio
async def test_tunnel_checks_run_concurrently(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load_settings(
        tunnels_setting(
            [(f"host-{index}.example", 25565) for index in range(3)]
        )
    )
    monitor = StatusMonitor(settings)
    started: list[str] = []
    start_counts: dict[str, int] = {}

    async def http_check(service_id: str, name: str, url: str) -> ServiceStatus:
        return service(service_id, Status.ONLINE)

    async def minecraft_check(endpoint, **kwargs) -> MinecraftStatus:
        started.append(endpoint.host)
        await asyncio.sleep(0.02)
        start_counts[endpoint.host] = len(started)
        return minecraft(Status.ONLINE)

    monkeypatch.setattr(monitor._http, "check", http_check)
    monkeypatch.setattr("app.monitor.check_minecraft", minecraft_check)
    snapshot = await monitor.get_status()
    tunnel_hosts = [host for host in started if host != "crafty_server_1"]
    assert len(snapshot.tunnels) == 3
    # LAN check plus three independent tunnel checks run concurrently.
    assert len(started) == 4
    assert len(tunnel_hosts) == 3
    assert all(count == 4 for count in start_counts.values())


@pytest.mark.asyncio
async def test_settings_update_invalidates_cached_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = load_settings(tunnels_setting([("one.example", 25565)]))
    monitor = StatusMonitor(settings)
    calls = {"count": 0}

    async def http_check(service_id: str, name: str, url: str) -> ServiceStatus:
        return service(service_id, Status.ONLINE)

    async def minecraft_check(endpoint, **kwargs) -> MinecraftStatus:
        calls["count"] += 1
        return minecraft(Status.ONLINE)

    monkeypatch.setattr(monitor._http, "check", http_check)
    monkeypatch.setattr("app.monitor.check_minecraft", minecraft_check)
    first = await monitor.get_status()
    assert [tunnel.id for tunnel in first.tunnels] == ["tunnel-1"]

    updated = load_settings(
        tunnels_setting([("one.example", 25565), ("two.example", 25566)])
    )
    await monitor.update_settings(updated)
    second = await monitor.get_status()
    assert [tunnel.id for tunnel in second.tunnels] == ["tunnel-1", "tunnel-2"]
    # First round: LAN + one tunnel. Second round: LAN + two tunnels.
    assert calls["count"] == 5


@pytest.mark.asyncio
async def test_additional_targets_affect_dashboard_not_widget_cores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = load_settings(
        {"EXTRA_HTTP_TARGETS": "fixture=Fixture service|http://127.0.0.1:8080"}
    )
    monitor = StatusMonitor(settings)

    async def http_check(service_id: str, name: str, url: str) -> ServiceStatus:
        return service(service_id, Status.OFFLINE if service_id == "fixture" else Status.ONLINE)

    async def minecraft_check(endpoint, **kwargs) -> MinecraftStatus:
        return minecraft(Status.ONLINE)

    monkeypatch.setattr(monitor._http, "check", http_check)
    monkeypatch.setattr("app.monitor.check_minecraft", minecraft_check)
    snapshot = await monitor.get_status()
    assert snapshot.status == Status.DEGRADED
    assert [item.id for item in snapshot.services] == [
        "crafty",
        "playit",
        "minecraft",
        "tunnel",
        "fixture",
    ]
