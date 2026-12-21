from pathlib import Path

import httpx
import pytest

from app.config import load_settings
from app.main import create_app
from app.settings_store import SettingsStore

KEY = "synthetic-settings-key-32-chars-minimum"
TOKEN = "synthetic-write-only-token-for-invalid-request"


def payload(**overrides) -> dict:
    data = {
        "crafty_url": "https://crafty_server_1:8443",
        "playit_url": "http://host.docker.internal:18888",
        "minecraft_host": "crafty_server_1",
        "minecraft_port": 25565,
        "playit_tunnel_host": "",
        "playit_tunnel_port": 25565,
        "extra_http_targets": "fixture=Fixture|http://127.0.0.1:8080",
        "http_timeout_seconds": 3.0,
        "protocol_timeout_seconds": 4.0,
        "cache_seconds": 10.0,
        "widget_refresh_seconds": 30,
        "verify_tls": False,
    }
    data.update(overrides)
    return data


@pytest.fixture
async def client(tmp_path: Path):
    settings = load_settings({})
    store = SettingsStore(settings, tmp_path / "settings.json")
    app = create_app(settings, settings_store=store, settings_key=KEY)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://fixture"
    ) as test_client:
        yield test_client, app


@pytest.mark.asyncio
async def test_settings_require_key(client) -> None:
    test_client, _ = client
    missing = await test_client.get("/api/settings")
    wrong = await test_client.get(
        "/api/settings", headers={"X-MaFl-Settings-Key": "wrong"}
    )
    allowed = await test_client.get(
        "/api/settings", headers={"X-MaFl-Settings-Key": KEY}
    )
    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert allowed.status_code == 200
    assert allowed.json()["crafty_token_configured"] is False
    assert allowed.json()["playit_tunnels"] == []


@pytest.mark.asyncio
async def test_settings_can_be_saved_and_reloaded(client) -> None:
    test_client, app = client
    response = await test_client.post(
        "/api/settings",
        headers={"X-MaFl-Settings-Key": KEY},
        json=payload(crafty_api_token="synthetic-new-token"),
    )
    assert response.status_code == 200
    assert response.json()["crafty_token_configured"] is True
    assert "synthetic-new-token" not in response.text
    assert app.state.monitor._settings.extra_http_targets[0].id == "fixture"
    assert app.state.monitor._snapshot is None

    reloaded = await test_client.get(
        "/api/settings", headers={"X-MaFl-Settings-Key": KEY}
    )
    assert reloaded.status_code == 200
    assert reloaded.json()["extra_http_targets"].startswith("fixture=Fixture|")
    assert "synthetic-new-token" not in reloaded.text


@pytest.mark.asyncio
async def test_playit_tunnels_round_trip_preserves_order(client) -> None:
    test_client, app = client
    tunnels = [
        {"host": "Second.Example.", "port": 25566},
        {"host": "first.example", "port": 25565},
    ]
    saved = await test_client.post(
        "/api/settings",
        headers={"X-MaFl-Settings-Key": KEY},
        json=payload(playit_tunnels=tunnels),
    )
    assert saved.status_code == 200
    assert saved.json()["playit_tunnels"] == [
        {"host": "second.example", "port": 25566},
        {"host": "first.example", "port": 25565},
    ]
    # Legacy mirror fields reflect the first configured tunnel.
    assert saved.json()["playit_tunnel_host"] == "second.example"
    assert saved.json()["playit_tunnel_port"] == 25566
    assert [(t.host, t.port) for t in app.state.monitor._settings.tunnels] == [
        ("second.example", 25566),
        ("first.example", 25565),
    ]
    assert app.state.monitor._snapshot is None

    reloaded = await test_client.get(
        "/api/settings", headers={"X-MaFl-Settings-Key": KEY}
    )
    assert reloaded.json()["playit_tunnels"] == [
        {"host": "second.example", "port": 25566},
        {"host": "first.example", "port": 25565},
    ]


@pytest.mark.asyncio
async def test_empty_tunnels_array_clears_all_tunnels(client) -> None:
    test_client, _ = client
    saved = await test_client.post(
        "/api/settings",
        headers={"X-MaFl-Settings-Key": KEY},
        json=payload(
            playit_tunnels=[{"host": "one.example", "port": 25565}]
        ),
    )
    assert saved.json()["playit_tunnels"] == [{"host": "one.example", "port": 25565}]
    cleared = await test_client.post(
        "/api/settings",
        headers={"X-MaFl-Settings-Key": KEY},
        json=payload(playit_tunnels=[]),
    )
    assert cleared.status_code == 200
    assert cleared.json()["playit_tunnels"] == []
    assert cleared.json()["playit_tunnel_host"] == ""
    reloaded = await test_client.get(
        "/api/settings", headers={"X-MaFl-Settings-Key": KEY}
    )
    assert reloaded.json()["playit_tunnels"] == []


@pytest.mark.asyncio
async def test_legacy_single_tunnel_payload_still_supported(client) -> None:
    test_client, _ = client
    saved = await test_client.post(
        "/api/settings",
        headers={"X-MaFl-Settings-Key": KEY},
        json=payload(playit_tunnel_host="one.example", playit_tunnel_port=30000),
    )
    assert saved.status_code == 200
    assert saved.json()["playit_tunnels"] == [{"host": "one.example", "port": 30000}]


@pytest.mark.asyncio
async def test_invalid_tunnel_payload_is_rejected_without_changes(client, tmp_path: Path) -> None:
    test_client, app = client
    store = app.state.settings_store
    good = await test_client.post(
        "/api/settings",
        headers={"X-MaFl-Settings-Key": KEY},
        json=payload(playit_tunnels=[{"host": "one.example", "port": 25565}]),
    )
    assert good.status_code == 200
    before = store._path.read_bytes()
    for body in (
        payload(playit_tunnels=[{"host": "bad host", "port": 25565}]),
        payload(playit_tunnels=[{"host": "one.example", "port": 0}]),
        payload(playit_tunnels=[{"host": "one.example", "port": 25565, "note": "x"}]),
        payload(
            playit_tunnels=[
                {"host": f"host-{index}.example", "port": 25565}
                for index in range(17)
            ]
        ),
    ):
        response = await test_client.post(
            "/api/settings",
            headers={"X-MaFl-Settings-Key": KEY},
            json=body,
        )
        assert response.status_code == 422
    assert store._path.read_bytes() == before
    reloaded = await test_client.get(
        "/api/settings", headers={"X-MaFl-Settings-Key": KEY}
    )
    assert reloaded.json()["playit_tunnels"] == [{"host": "one.example", "port": 25565}]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        '{"crafty_api_token": "synthetic-write-only-token-for-invalid-request"}',
        '{"unknown": true, "crafty_api_token": "synthetic-write-only-token-for-invalid-request"}',
        "not-json",
    ],
)
async def test_invalid_payload_never_echoes_secret(client, body: str) -> None:
    test_client, _ = client
    response = await test_client.post(
        "/api/settings",
        headers={
            "X-MaFl-Settings-Key": KEY,
            "Content-Type": "application/json",
        },
        content=body,
    )
    assert response.status_code == 422
    assert TOKEN not in response.text
    assert response.json() == {"detail": "Invalid settings payload"}


@pytest.mark.asyncio
async def test_settings_write_is_limited_to_own_endpoint(client) -> None:
    test_client, _ = client
    other = await test_client.post("/api/status", json={"crafty_url": "http://other"})
    wrong_method = await test_client.put(
        "/api/settings", headers={"X-MaFl-Settings-Key": KEY}, json=payload()
    )
    wrong_type = await test_client.post(
        "/api/settings",
        headers={"X-MaFl-Settings-Key": KEY, "Content-Type": "text/plain"},
        content="{}",
    )
    cross_site = await test_client.post(
        "/api/settings",
        headers={
            "X-MaFl-Settings-Key": KEY,
            "Origin": "https://attacker.example",
            "Sec-Fetch-Site": "cross-site",
        },
        json=payload(),
    )
    assert other.status_code == 405
    assert wrong_method.status_code == 405
    assert wrong_type.status_code == 415
    assert cross_site.status_code == 403


@pytest.mark.asyncio
async def test_settings_payload_size_is_bounded(client) -> None:
    test_client, _ = client
    response = await test_client.post(
        "/api/settings",
        headers={"X-MaFl-Settings-Key": KEY, "Content-Type": "application/json"},
        content=b" " * 65_537,
    )
    assert response.status_code == 413


@pytest.mark.asyncio
async def test_weak_or_missing_key_disables_settings(tmp_path: Path) -> None:
    settings = load_settings({})
    store = SettingsStore(settings, tmp_path / "settings.json")
    app = create_app(settings, settings_store=store, settings_key="short")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://fixture"
    ) as test_client:
        response = await test_client.get(
            "/api/settings", headers={"X-MaFl-Settings-Key": "short"}
        )
    assert response.status_code == 503
