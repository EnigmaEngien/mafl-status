import json
import os
from pathlib import Path

import pytest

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
    serialized = response.model_dump_json()
    assert SYNTHETIC_TOKEN not in serialized
    assert "crafty_api_token" not in serialized
    assert path.exists()
    assert path.stat().st_mode & 0o777 == 0o600
    record = json.loads(path.read_text())
    assert record["version"] == 1
    assert record["connections"]["MINECRAFT_HOST"] == "crafty_server_1"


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
