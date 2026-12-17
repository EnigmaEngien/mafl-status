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
        import asyncio

        await asyncio.sleep(0.01)
        return service(service_id, Status.ONLINE)

    async def minecraft_check(endpoint, **kwargs) -> MinecraftStatus:
        nonlocal minecraft_calls
        minecraft_calls += 1
        return minecraft(Status.ONLINE if endpoint is not None else Status.UNKNOWN)

    monkeypatch.setattr(monitor._http, "check", http_check)
    monkeypatch.setattr("app.monitor.check_minecraft", minecraft_check)
    import asyncio

    snapshots = await asyncio.gather(*(monitor.get_status() for _ in range(5)))
    assert http_calls == 2
    assert minecraft_calls == 2
    assert snapshots[0].status == Status.ONLINE
    assert len(snapshots[0].services) == 4
    snapshots[0].services[0].name = "changed locally"
    assert snapshots[1].services[0].name == "crafty"

    await monitor.get_status()
    assert http_calls == 2
    assert minecraft_calls == 2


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
        return minecraft(Status.ONLINE if endpoint is not None else Status.UNKNOWN)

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
