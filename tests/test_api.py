from datetime import UTC, datetime

import httpx
import pytest

from app.config import load_settings
from app.main import create_app
from app.models import MinecraftStatus, ServiceStatus, Status, StatusSnapshot

CHECKED_AT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def fixture_snapshot() -> StatusSnapshot:
    minecraft = MinecraftStatus(
        status=Status.ONLINE,
        players_online=2,
        players_max=10,
        version="Fixture version",
        checked_at=CHECKED_AT,
    )
    return StatusSnapshot(
        status=Status.DEGRADED,
        checked_at=CHECKED_AT,
        refresh_after_seconds=30,
        services=[
            ServiceStatus(
                id="crafty", name="Crafty", status=Status.ONLINE, checked_at=CHECKED_AT
            ),
            ServiceStatus(
                id="playit", name="Playit WebUI", status=Status.ONLINE, checked_at=CHECKED_AT
            ),
            ServiceStatus(
                id="minecraft",
                name="Minecraft (LAN)",
                status=Status.ONLINE,
                checked_at=CHECKED_AT,
                minecraft=minecraft,
            ),
            ServiceStatus(
                id="tunnel",
                name="Playit Tunnel (öffentlich)",
                status=Status.UNKNOWN,
                checked_at=CHECKED_AT,
                error="not configured",
            ),
        ],
    )


@pytest.fixture
async def client():
    settings = load_settings(
        {
            "CRAFTY_URL": "http://sensitive-internal-name:8443",
            "PLAYIT_URL": "http://another-sensitive-name:1470",
            "PLAYIT_TUNNEL_HOST": "private-tunnel-address.example",
        }
    )
    app = create_app(settings)

    class Monitor:
        async def get_status(self):
            return fixture_snapshot()

    app.state.monitor = Monitor()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://fixture") as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_health_and_static_dashboard(client: httpx.AsyncClient) -> None:
    health = await client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    assert health.headers["cache-control"] == "no-store"
    assert health.headers["x-content-type-options"] == "nosniff"
    dashboard = await client.get("/")
    assert dashboard.status_code == 200
    assert "Serverstatus" in dashboard.text
    assert "default-src 'self'" in dashboard.headers["content-security-policy"]


@pytest.mark.asyncio
async def test_widget_endpoint_matches_exact_contract(client: httpx.AsyncClient) -> None:
    response = await client.get("/widgets/status")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {
        "type": "four-stats",
        "refresh": "30s",
        "link": "",
        "items": [
            {"title": "Crafty", "text": "Online", "subtext": "WebUI"},
            {"title": "Minecraft", "text": "2/10", "subtext": "Spieler online"},
            {"title": "Playit", "text": "Online", "subtext": "WebUI"},
            {"title": "Tunnel", "text": "Nicht konfiguriert", "subtext": "Playit"},
        ],
    }


@pytest.mark.asyncio
async def test_feature_widget_endpoints(client: httpx.AsyncClient) -> None:
    crafty = await client.get("/widgets/crafty")
    assert crafty.status_code == 200
    assert crafty.json()["type"] == "four-stats"
    assert len(crafty.json()["items"]) == 4
    assert all(item["text"] == "—" for item in crafty.json()["items"])

    playit = await client.get("/widgets/playit")
    assert playit.status_code == 200
    assert playit.json() == {
        "type": "three-stats",
        "refresh": "30s",
        "link": "",
        "items": [
            {"icon": "server", "text": "Online", "subtext": "Crafty"},
            {"icon": "link", "text": "Unbekannt", "subtext": "Tunnel verbunden"},
            {"icon": "globe", "text": "Nicht konfiguriert", "subtext": "Online"},
        ],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
async def test_routes_are_read_only(client: httpx.AsyncClient, method: str) -> None:
    response = await client.request(method, "/api/status", json={"url": "http://other"})
    assert response.status_code == 405
    assert response.headers["allow"] == "GET, HEAD"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/status", "/widgets/status", "/api/health"])
async def test_query_parameters_cannot_select_targets(client: httpx.AsyncClient, path: str) -> None:
    response = await client.get(path, params={"url": "http://169.254.169.254"})
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_public_responses_do_not_leak_targets(client: httpx.AsyncClient) -> None:
    for path in (
        "/api/status",
        "/widgets/status",
        "/widgets/crafty",
        "/widgets/playit",
        "/api/health",
    ):
        response = await client.get(path)
        assert "sensitive-internal-name" not in response.text
        assert "another-sensitive-name" not in response.text
        assert "private-tunnel-address.example" not in response.text
        assert "secret" not in response.text.lower()
