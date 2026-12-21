import json
import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import ConfigError, load_settings
from app.settings_store import (
    SettingsStorageError,
    SettingsStore,
    SettingsUpdate,
)

SYNTHETIC_TOKEN = "synthetic-token-for-fixture-only"
OTHER_SYNTHETIC_TOKEN = "another-synthetic-fixture-token"


def update_payload(**overrides) -> dict:
    payload = {
        "crafty_url": "https://crafty_server_1:8443",
        "playit_url": "http://host.docker.internal:18888",
        "minecraft_host": "crafty_server_1",
        "minecraft_port": 25565,
        "playit_tunnel_host": "",
        "playit_tunnel_port": 25565,
        "extra_http_targets": "fixture=Fixture service|http://127.0.0.1:8080",
        "http_timeout_seconds": 3.0,
        "protocol_timeout_seconds": 4.0,
        "cache_seconds": 10.0,
        "widget_refresh_seconds": 30,
        "verify_tls": False,
    }
    payload.update(overrides)
    return payload


def write_v1_record(path: Path, connections: dict, token: str | None = None) -> None:
    record: dict = {
        "version": 1,
        "connections": connections,
        "crafty_api_token_cleared": False,
    }
    if token is not None:
        record["crafty_api_token"] = token
    path.write_text(json.dumps(record))


def v1_connections() -> dict:
    return {
        "CRAFTY_URL": "https://crafty_server_1:8443",
        "PLAYIT_URL": "http://host.docker.internal:18888",
        "MINECRAFT_HOST": "crafty_server_1",
        "MINECRAFT_PORT": "25570",
        "PLAYIT_TUNNEL_HOST": "legacy-tunnel.example",
        "PLAYIT_TUNNEL_PORT": "30000",
        "EXTRA_HTTP_TARGETS": "fixture=Fixture|http://127.0.0.1:8080",
        "HTTP_TIMEOUT_SECONDS": "3",
        "PROTOCOL_TIMEOUT_SECONDS": "4",
        "CACHE_SECONDS": "10",
        "WIDGET_REFRESH_SECONDS": "30",
        "VERIFY_TLS": "false",
    }


def test_update_persists_connections_and_redacts_response(tmp_path: Path) -> None:
    path = tmp_path / "data" / "settings.json"
    store = SettingsStore(load_settings({}), path)
    update = SettingsUpdate.model_validate(
        update_payload(crafty_api_token=SYNTHETIC_TOKEN)
    )
    settings = store.update(update)
    assert settings.extra_http_targets[0].id == "fixture"
    assert settings.crafty_api_token == SYNTHETIC_TOKEN
    response = store.response()
    assert response.crafty_token_configured is True
    assert response.crafty_token_source == "settings"
    assert response.playit_tunnels == []
    serialized = response.model_dump_json()
    assert SYNTHETIC_TOKEN not in serialized
    assert "crafty_api_token" not in serialized
    assert path.exists()
    assert path.stat().st_mode & 0o777 == 0o600
    record = json.loads(path.read_text())
    assert record["version"] == 2
    assert record["connections"]["MINECRAFT_HOST"] == "crafty_server_1"
    assert record["connections"]["PLAYIT_TUNNELS"] == "[]"
    assert record["connections"]["PLAYIT_TUNNEL_HOST"] == ""


def test_version1_record_is_read_in_memory_without_rewrite(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    write_v1_record(path, v1_connections(), token=SYNTHETIC_TOKEN)
    before = path.read_bytes()
    store = SettingsStore(load_settings({}), path)
    assert path.read_bytes() == before
    assert [(tunnel.host, tunnel.port) for tunnel in store.settings.tunnels] == [
        ("legacy-tunnel.example", 30000)
    ]
    assert store.settings.minecraft.port == 25570
    assert store.settings.crafty_api_token == SYNTHETIC_TOKEN
    assert store.response().crafty_token_source == "settings"


def test_next_save_writes_version2_with_canonical_tunnels(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    write_v1_record(path, v1_connections(), token=SYNTHETIC_TOKEN)
    store = SettingsStore(load_settings({}), path)
    store.update(SettingsUpdate.model_validate(update_payload()))
    record = json.loads(path.read_text())
    assert record["version"] == 2
    assert record["connections"]["PLAYIT_TUNNELS"] == "[]"
    assert record["connections"]["PLAYIT_TUNNEL_HOST"] == ""
    reloaded = SettingsStore(load_settings({}), path)
    assert reloaded.settings.tunnels == ()
    assert reloaded.settings.minecraft.port == 25565
    assert reloaded.settings.crafty_api_token == SYNTHETIC_TOKEN


def test_version2_record_round_trip_preserves_order_and_token(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    connections = {
        "CRAFTY_URL": "https://crafty_server_1:8443",
        "PLAYIT_URL": "http://host.docker.internal:18888",
        "MINECRAFT_HOST": "crafty_server_1",
        "MINECRAFT_PORT": "25565",
        "PLAYIT_TUNNELS": json.dumps(
            [
                {"host": "first.example", "port": 25565},
                {"host": "second.example", "port": 25566},
            ]
        ),
        "EXTRA_HTTP_TARGETS": "",
        "HTTP_TIMEOUT_SECONDS": "3",
        "PROTOCOL_TIMEOUT_SECONDS": "4",
        "CACHE_SECONDS": "10",
        "WIDGET_REFRESH_SECONDS": "30",
        "VERIFY_TLS": "false",
    }
    path.write_text(
        json.dumps(
            {
                "version": 2,
                "connections": connections,
                "crafty_api_token": SYNTHETIC_TOKEN,
                "crafty_api_token_cleared": False,
            }
        )
    )
    store = SettingsStore(load_settings({}), path)
    assert [(tunnel.host, tunnel.port) for tunnel in store.settings.tunnels] == [
        ("first.example", 25565),
        ("second.example", 25566),
    ]
    assert store.response().playit_tunnels == [
        {"host": "first.example", "port": 25565},
        {"host": "second.example", "port": 25566},
    ]
    assert store.settings.crafty_api_token == SYNTHETIC_TOKEN


def test_array_updates_are_authoritative_and_ordered(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(load_settings({}), path)
    store.update(
        SettingsUpdate.model_validate(
            update_payload(
                playit_tunnels=[
                    {"host": "Second.Example.", "port": 25566},
                    {"host": "first.example", "port": 25565},
                ]
            )
        )
    )
    assert [(tunnel.host, tunnel.port) for tunnel in store.settings.tunnels] == [
        ("second.example", 25566),
        ("first.example", 25565),
    ]
    store.update(
        SettingsUpdate.model_validate(update_payload(playit_tunnels=[]))
    )
    assert store.settings.tunnels == ()
    record = json.loads(path.read_text())
    assert record["connections"]["PLAYIT_TUNNELS"] == "[]"


def test_legacy_single_tunnel_payload_still_supported(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(load_settings({}), path)
    store.update(
        SettingsUpdate.model_validate(
            update_payload(playit_tunnel_host="one.example", playit_tunnel_port=30000)
        )
    )
    assert [(tunnel.host, tunnel.port) for tunnel in store.settings.tunnels] == [
        ("one.example", 30000)
    ]
    assert store.response().playit_tunnels == [{"host": "one.example", "port": 30000}]


def test_invalid_tunnel_updates_are_rejected_and_change_nothing(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(load_settings({}), path)
    store.update(
        SettingsUpdate.model_validate(
            update_payload(playit_tunnels=[{"host": "one.example", "port": 25565}])
        )
    )
    before = path.read_bytes()
    invalid_updates = [
        update_payload(playit_tunnels=[{"host": "bad host", "port": 25565}]),
        update_payload(
            playit_tunnels=[
                {"host": "one.example", "port": 25565},
                {"host": "ONE.example", "port": 25565},
            ]
        ),
        update_payload(
            playit_tunnels=[{"host": "one.example", "port": 25565, "note": "x"}]
        ),
        update_payload(playit_tunnels=[{"host": "one.example", "port": 0}]),
        update_payload(playit_tunnels="not-a-list"),
        update_payload(
            playit_tunnels=[
                {"host": f"host-{index}.example", "port": 25565}
                for index in range(17)
            ]
        ),
    ]
    for payload in invalid_updates:
        with pytest.raises(ValidationError):
            SettingsUpdate.model_validate(payload)
    assert path.read_bytes() == before
    assert store.settings.tunnels[0].host == "one.example"


def test_version2_record_without_tunnels_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "version": 2,
                "connections": {
                    "CRAFTY_URL": "https://crafty_server_1:8443",
                    "MINECRAFT_HOST": "crafty_server_1",
                },
            }
        )
    )
    with pytest.raises(SettingsStorageError):
        SettingsStore(load_settings({}), path)


def test_blank_token_preserves_saved_and_environment_tokens(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(load_settings({}), path)
    store.update(SettingsUpdate.model_validate(
        update_payload(crafty_api_token=SYNTHETIC_TOKEN)
    ))
    store.update(SettingsUpdate.model_validate(update_payload(minecraft_port=25570)))
    assert store.settings.crafty_api_token == SYNTHETIC_TOKEN
    assert store.settings.minecraft.port == 25570
    reloaded = SettingsStore(load_settings({}), path)
    assert reloaded.settings.crafty_api_token == SYNTHETIC_TOKEN
    assert reloaded.settings.minecraft.port == 25570

    environment_store = SettingsStore(
        load_settings({"CRAFTY_API_TOKEN": OTHER_SYNTHETIC_TOKEN}),
        tmp_path / "environment.json",
    )
    environment_store.update(SettingsUpdate.model_validate(update_payload()))
    assert environment_store.settings.crafty_api_token == OTHER_SYNTHETIC_TOKEN
    assert environment_store.response().crafty_token_source == "environment"
    environment_reloaded = SettingsStore(
        load_settings({"CRAFTY_API_TOKEN": OTHER_SYNTHETIC_TOKEN}),
        tmp_path / "environment.json",
    )
    assert environment_reloaded.settings.crafty_api_token == OTHER_SYNTHETIC_TOKEN


def test_explicit_clear_removes_stored_and_environment_token(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(load_settings({}), path)
    store.update(SettingsUpdate.model_validate(
        update_payload(crafty_api_token=SYNTHETIC_TOKEN)
    ))
    store.update(SettingsUpdate.model_validate(
        update_payload(clear_crafty_api_token=True)
    ))
    assert store.settings.crafty_api_token is None
    assert store.response().crafty_token_configured is False
    reloaded = SettingsStore(load_settings({}), path)
    assert reloaded.settings.crafty_api_token is None

    environment_store = SettingsStore(
        load_settings({"CRAFTY_API_TOKEN": OTHER_SYNTHETIC_TOKEN}),
        tmp_path / "environment.json",
    )
    environment_store.update(SettingsUpdate.model_validate(
        update_payload(clear_crafty_api_token=True)
    ))
    assert environment_store.settings.crafty_api_token is None


def test_invalid_update_does_not_modify_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(load_settings({}), path)
    store.update(SettingsUpdate.model_validate(update_payload()))
    before = path.read_bytes()
    with pytest.raises(ConfigError):
        store.update(SettingsUpdate.model_validate(
            update_payload(crafty_url="https://user:password@example.com")
        ))
    assert path.read_bytes() == before


def test_symlink_and_invalid_saved_data_are_rejected(tmp_path: Path) -> None:
    target = tmp_path / "target.json"
    target.write_text("{}")
    link = tmp_path / "settings.json"
    os.symlink(target, link)
    with pytest.raises(SettingsStorageError):
        SettingsStore(load_settings({}), link)

    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"version": 1, "connections": {"UNKNOWN": "value"}}')
    with pytest.raises(SettingsStorageError):
        SettingsStore(load_settings({}), invalid)


def test_settings_update_never_serializes_secret_input() -> None:
    update = SettingsUpdate.model_validate(
        update_payload(crafty_api_token=SYNTHETIC_TOKEN)
    )
    assert SYNTHETIC_TOKEN not in repr(update)
    assert SYNTHETIC_TOKEN not in update.model_dump_json()
