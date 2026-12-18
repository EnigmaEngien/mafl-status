import asyncio
import json

import httpx
import pytest

from app.checks.crafty import CraftyApiCheck
from app.config import load_settings
from app.models import Status

TOKEN = "synthetic-crafty-token-not-a-real-credential"


def payload(data):
    return {"status": "ok", "data": data}


def settings():
    return load_settings({
        "CRAFTY_URL": "http://crafty.fixture:8443",
        "CRAFTY_API_TOKEN": TOKEN,
        "HTTP_MAX_BYTES": "1024",
        "PROTOCOL_TIMEOUT_SECONDS": "1",
    })


def fixture_transport(handler):
    def streaming_handler(request: httpx.Request) -> httpx.Response:
        response = handler(request)
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=httpx.ByteStream(response.content),
        )

    return httpx.MockTransport(streaming_handler)


@pytest.mark.asyncio
async def test_no_token_means_unknown_without_network() -> None:
    configured = load_settings({"CRAFTY_API_TOKEN": ""})
    result = await CraftyApiCheck(configured).check()
    assert result.status == Status.UNKNOWN
    assert result.error == "Crafty API token not configured"
    assert result.servers_running is None
    assert result.host_cpu_percent is None


@pytest.mark.asyncio
async def test_metrics_are_aggregated_and_raw_data_is_not_exposed() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        assert request.url.path != "/config"
        if request.url.path == "/api/v2/servers":
            return httpx.Response(200, json=payload([
                {"server_id": "server-one", "server_name": "private fixture name", "path": "/private/path"},
                {"server_id": "server-two", "server_name": "other private name"},
                {"server_id": "server-three"},
            ]))
        if request.url.path == "/api/v2/crafty/stats":
            return httpx.Response(200, json=payload({
                "cpu_usage": 12.34,
                "mem_percent": 56.0,
                "mem_usage": "2.2 GB",
                "mem_total": "4.0 GB",
                "disk_json": "/private/mount",
            }))
        if request.url.path == "/api/v2/servers/server-one/stats":
            return httpx.Response(200, json=payload({
                "running": True,
                "online": 3,
                "players": "synthetic player names",
                "server_id": {"path": "/private/path"},
            }))
        if request.url.path == "/api/v2/servers/server-two/stats":
            return httpx.Response(200, json=payload({"running": True, "online": 2}))
        if request.url.path == "/api/v2/servers/server-three/stats":
            return httpx.Response(200, json=payload({"running": False, "online": 99}))
        raise AssertionError(request.url.path)

    result = await CraftyApiCheck(settings(), transport=fixture_transport(handler)).check()
    assert result.status == Status.ONLINE
    assert result.servers_running == 2
    assert result.servers_total == 3
    assert result.players_online == 5
    assert result.host_cpu_percent == 12.34
    assert result.host_ram_percent == 56.0
    assert result.host_ram_used == "2.2 GB"
    assert result.host_ram_total == "4.0 GB"
    serialized = result.model_dump_json()
    for forbidden in [TOKEN, "private", "player names", "/api/v2"]:
        assert forbidden not in serialized
    assert len(seen) == 5


@pytest.mark.asyncio
async def test_authentication_failure_is_not_connection_offline() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"status": "error", "error": "ACCESS_DENIED"})

    result = await CraftyApiCheck(settings(), transport=fixture_transport(handler)).check()
    assert result.status == Status.DEGRADED
    assert result.error == "Crafty API authentication failed"
    assert TOKEN not in result.model_dump_json()



@pytest.mark.asyncio
async def test_partial_server_failure_marks_totals_unknown() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/servers":
            return httpx.Response(
                200, json=payload([{"server_id": "one"}, {"server_id": "two"}])
            )
        if request.url.path == "/api/v2/crafty/stats":
            return httpx.Response(200, json=payload({"cpu_usage": 5, "mem_percent": 20}))
        if request.url.path.endswith("/one/stats"):
            return httpx.Response(200, json=payload({"running": True, "online": 4}))
        return httpx.Response(500)

    result = await CraftyApiCheck(settings(), transport=fixture_transport(handler)).check()
    assert result.status == Status.DEGRADED
    assert result.servers_running is None
    assert result.players_online is None
    assert result.servers_total == 2
    assert result.host_cpu_percent == 5


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json={"status": "error", "data": []}),
        httpx.Response(200, json=payload([{"server_id": "bad id with spaces"}])),
        httpx.Response(200, content=b"x" * 1100),
        httpx.Response(302, headers={"location": "http://169.254.169.254"}),
    ],
)
async def test_invalid_or_oversize_response_fails_safely(response: httpx.Response) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        # Mock responses with eager content are already consumed; create a fresh
        # streaming response just as a real network response would arrive.
        headers = {}
        if "location" in response.headers:
            headers["location"] = response.headers["location"]
        return httpx.Response(
            response.status_code,
            content=response.content,
            headers=headers,
        )

    result = await CraftyApiCheck(settings(), transport=fixture_transport(handler)).check()
    assert result.status in {Status.DEGRADED, Status.OFFLINE}
    assert result.error
    assert "169.254.169.254" not in result.model_dump_json()


@pytest.mark.asyncio
async def test_timeout_returns_offline() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("fixture timeout", request=request)

    result = await CraftyApiCheck(settings(), transport=fixture_transport(handler)).check()
    assert result.status == Status.OFFLINE
    assert result.error == "timeout"
