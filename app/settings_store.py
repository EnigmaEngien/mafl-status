"""Authenticated MaFl-only settings persistence with write-only secrets."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.config import (
    ConfigError,
    Settings,
    load_settings,
    parse_playit_tunnels,
    tunnels_to_json,
)

MAX_STORE_BYTES = 131_072
MAX_TOKEN_LENGTH = 4096


class SettingsStorageError(RuntimeError):
    """The dedicated settings file cannot be read or written safely."""


class ConnectionFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    crafty_url: str
    playit_url: str
    minecraft_host: str
    minecraft_port: int
    playit_tunnel_host: str = ""
    playit_tunnel_port: int = 25565
    playit_tunnels: list[dict[str, object]] | None = None
    extra_http_targets: str = ""
    http_timeout_seconds: float
    protocol_timeout_seconds: float
    cache_seconds: float
    widget_refresh_seconds: int
    verify_tls: bool


class SettingsUpdate(ConnectionFields):
    # Blank or omitted means keep the existing token; never serialize this field.
    crafty_api_token: str | None = Field(default=None, exclude=True, repr=False)
    clear_crafty_api_token: bool = False

    @model_validator(mode="after")
    def validate_secret_input(self):
        if self.crafty_api_token is not None:
            if len(self.crafty_api_token) > MAX_TOKEN_LENGTH:
                raise ValueError("Crafty API token is too long")
            if not self.crafty_api_token.isprintable():
                raise ValueError("Crafty API token contains invalid characters")
        if self.clear_crafty_api_token and self.crafty_api_token:
            raise ValueError("Cannot set and clear the Crafty API token together")
        try:
            _update_tunnels_json(self)
        except ConfigError as exc:
            raise ValueError(str(exc)) from exc
        return self


class SettingsResponse(ConnectionFields):
    crafty_token_configured: bool
    crafty_token_source: Literal["environment", "settings", "none"]


def _settings_to_env(settings: Settings) -> dict[str, str]:
    return {
        "CRAFTY_URL": settings.crafty_url,
        "PLAYIT_URL": settings.playit_url,
        "MINECRAFT_HOST": settings.minecraft.host,
        "MINECRAFT_PORT": str(settings.minecraft.port),
        "PLAYIT_TUNNELS": tunnels_to_json(settings.tunnels),
        "PLAYIT_TUNNEL_HOST": "",
        "PLAYIT_TUNNEL_PORT": "25565",
        "EXTRA_HTTP_TARGETS": ",".join(
            f"{target.id}={target.name}|{target.url}"
            for target in settings.extra_http_targets
        ),
        "HTTP_TIMEOUT_SECONDS": str(settings.http_timeout),
        "PROTOCOL_TIMEOUT_SECONDS": str(settings.protocol_timeout),
        "CACHE_SECONDS": str(settings.cache_seconds),
        "WIDGET_REFRESH_SECONDS": str(settings.widget_refresh_seconds),
        "VERIFY_TLS": str(settings.verify_tls).lower(),
        "HTTP_MAX_BYTES": str(settings.http_max_bytes),
        "PROTOCOL_MAX_BYTES": str(settings.protocol_max_bytes),
    }


def _update_tunnels_json(update: SettingsUpdate) -> str:
    """Resolve the effective tunnels of an update; the array is authoritative."""
    if update.playit_tunnels is not None:
        tunnels = parse_playit_tunnels(update.playit_tunnels)
    elif update.playit_tunnel_host.strip():
        tunnels = parse_playit_tunnels(
            [{"host": update.playit_tunnel_host, "port": update.playit_tunnel_port}]
        )
    else:
        tunnels = ()
    return tunnels_to_json(tunnels)


def _update_to_env(update: SettingsUpdate) -> dict[str, str]:
    return {
        "CRAFTY_URL": update.crafty_url,
        "PLAYIT_URL": update.playit_url,
        "MINECRAFT_HOST": update.minecraft_host,
        "MINECRAFT_PORT": str(update.minecraft_port),
        "PLAYIT_TUNNELS": _update_tunnels_json(update),
        "PLAYIT_TUNNEL_HOST": "",
        "PLAYIT_TUNNEL_PORT": "25565",
        "EXTRA_HTTP_TARGETS": update.extra_http_targets,
        "HTTP_TIMEOUT_SECONDS": str(update.http_timeout_seconds),
        "PROTOCOL_TIMEOUT_SECONDS": str(update.protocol_timeout_seconds),
        "CACHE_SECONDS": str(update.cache_seconds),
        "WIDGET_REFRESH_SECONDS": str(update.widget_refresh_seconds),
        "VERIFY_TLS": str(update.verify_tls).lower(),
    }


class SettingsStore:
    """Load and atomically update only MaFl Status's own settings file."""

    def __init__(self, base_settings: Settings, path: str | Path) -> None:
        self._base_settings = base_settings
        self._base_env = _settings_to_env(base_settings)
        self._path = Path(path)
        self._lock = threading.RLock()
        with self._lock:
            self._record = self._read_record()
            self._settings, self._token_source = self._effective(self._record)

    @property
    def settings(self) -> Settings:
        with self._lock:
            return self._settings

    def response(self) -> SettingsResponse:
        with self._lock:
            settings = self._settings
            return SettingsResponse(
                crafty_url=settings.crafty_url,
                playit_url=settings.playit_url,
                minecraft_host=settings.minecraft.host,
                minecraft_port=settings.minecraft.port,
                playit_tunnel_host=settings.tunnel.host if settings.tunnel else "",
                playit_tunnel_port=settings.tunnel.port if settings.tunnel else 25565,
                playit_tunnels=[
                    endpoint.model_dump(mode="json") for endpoint in settings.tunnels
                ],
                extra_http_targets=",".join(
                    f"{target.id}={target.name}|{target.url}"
                    for target in settings.extra_http_targets
                ),
                http_timeout_seconds=settings.http_timeout,
                protocol_timeout_seconds=settings.protocol_timeout,
                cache_seconds=settings.cache_seconds,
                widget_refresh_seconds=settings.widget_refresh_seconds,
                verify_tls=settings.verify_tls,
                crafty_token_configured=bool(settings.crafty_api_token),
                crafty_token_source=self._token_source,
            )

    def update(self, update: SettingsUpdate) -> Settings:
        """Validate, persist and return settings without returning any secret."""
        with self._lock:
            connections = _update_to_env(update)
            env = dict(self._base_env)
            env.update(connections)
            previous_token = self._record.get("crafty_api_token") if self._record else None
            previous_cleared = (
                bool(self._record.get("crafty_api_token_cleared", False))
                if self._record
                else False
            )
            if update.clear_crafty_api_token:
                token = None
                cleared = True
            elif update.crafty_api_token:
                token = update.crafty_api_token
                cleared = False
            else:
                token = previous_token
                cleared = previous_cleared
            if token is not None:
                env["CRAFTY_API_TOKEN"] = token
            elif not cleared:
                env["CRAFTY_API_TOKEN"] = self._base_settings.crafty_api_token or ""
            else:
                env["CRAFTY_API_TOKEN"] = ""
            try:
                load_settings(env)
            except ConfigError:
                raise
            except Exception as exc:
                raise ConfigError("The connection settings are invalid") from exc

            record: dict[str, object] = {
                "version": 2,
                "connections": connections,
                "crafty_api_token_cleared": cleared,
            }
            if token is not None:
                record["crafty_api_token"] = token
            self._write_record(record)
            self._record = record
            self._settings, self._token_source = self._effective(record)
            return self._settings

    def _effective(self, record: dict[str, object] | None) -> tuple[Settings, str]:
        env = dict(self._base_env)
        token_source = "none"
        if record is not None:
            connections = record["connections"]
            assert isinstance(connections, dict)
            # Stored tunnel values are authoritative for the effective settings.
            # Normalize them first so a saved single tunnel never appears to
            # conflict with the canonical JSON derived from the environment.
            legacy_host = str(connections.get("PLAYIT_TUNNEL_HOST", "")).strip()
            canonical = str(connections.get("PLAYIT_TUNNELS", "")).strip()
            if canonical:
                # The canonical array is authoritative; never combine it with a
                # stored legacy host so validation cannot see a false conflict.
                env["PLAYIT_TUNNELS"] = canonical
                env["PLAYIT_TUNNEL_HOST"] = ""
                env["PLAYIT_TUNNEL_PORT"] = "25565"
            elif legacy_host:
                env["PLAYIT_TUNNEL_HOST"] = str(connections["PLAYIT_TUNNEL_HOST"])
                env["PLAYIT_TUNNEL_PORT"] = str(
                    connections.get("PLAYIT_TUNNEL_PORT", "25565")
                )
                env["PLAYIT_TUNNELS"] = ""
            else:
                env["PLAYIT_TUNNELS"] = "[]"
                env["PLAYIT_TUNNEL_HOST"] = ""
                env["PLAYIT_TUNNEL_PORT"] = "25565"
            env.update(
                {
                    key: value
                    for key, value in connections.items()
                    if not key.startswith("PLAYIT_TUNNEL")
                }
            )
        token = self._base_settings.crafty_api_token
        if token:
            token_source = "environment"
        if record is not None:
            stored_token = record.get("crafty_api_token")
            if isinstance(stored_token, str) and stored_token:
                token = stored_token
                token_source = "settings"
            elif record.get("crafty_api_token_cleared", False):
                token = None
                token_source = "none"
        env["CRAFTY_API_TOKEN"] = token or ""
        try:
            settings = load_settings(env)
        except ConfigError as exc:
            raise SettingsStorageError("The saved MaFl settings are invalid") from exc
        return settings, token_source

    def _read_record(self) -> dict[str, object] | None:
        if not self._path.exists():
            return None
        if self._path.is_symlink() or not self._path.is_file():
            raise SettingsStorageError("The MaFl settings path is not a regular file")
        try:
            if self._path.stat().st_size > MAX_STORE_BYTES:
                raise SettingsStorageError("The MaFl settings file is too large")
            with self._path.open("r", encoding="utf-8") as handle:
                record = json.load(handle)
        except SettingsStorageError:
            raise
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise SettingsStorageError("The MaFl settings file cannot be read") from exc
        self._validate_record(record)
        return record

    @staticmethod
    def _validate_record(record: object) -> None:
        if not isinstance(record, dict) or set(record) - {
            "version",
            "connections",
            "crafty_api_token",
            "crafty_api_token_cleared",
        }:
            raise SettingsStorageError("The MaFl settings file has an invalid structure")
        version = record.get("version")
        if version not in (1, 2) or not isinstance(record.get("connections"), dict):
            raise SettingsStorageError("The MaFl settings file has an invalid structure")
        allowed_keys = {
            "CRAFTY_URL", "PLAYIT_URL", "MINECRAFT_HOST", "MINECRAFT_PORT",
            "PLAYIT_TUNNELS", "PLAYIT_TUNNEL_HOST", "PLAYIT_TUNNEL_PORT",
            "EXTRA_HTTP_TARGETS",
            "HTTP_TIMEOUT_SECONDS", "PROTOCOL_TIMEOUT_SECONDS", "CACHE_SECONDS",
            "WIDGET_REFRESH_SECONDS", "VERIFY_TLS",
        }
        connections = record["connections"]
        if set(connections) - allowed_keys or not all(
            isinstance(value, str) for value in connections.values()
        ):
            raise SettingsStorageError("The MaFl settings file has invalid connections")
        if version == 2 and "PLAYIT_TUNNELS" not in connections:
            raise SettingsStorageError("The MaFl settings file has invalid connections")
        token = record.get("crafty_api_token")
        if token is not None and (
            not isinstance(token, str)
            or not token
            or len(token) > MAX_TOKEN_LENGTH
            or not token.isprintable()
        ):
            raise SettingsStorageError("The MaFl settings file has an invalid token")
        if not isinstance(record.get("crafty_api_token_cleared", False), bool):
            raise SettingsStorageError("The MaFl settings file has an invalid token flag")

    def _write_record(self, record: dict[str, object]) -> None:
        parent = self._path.parent
        temporary: str | None = None
        try:
            if parent.is_symlink():
                raise SettingsStorageError("The MaFl settings directory is unsafe")
            parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix=".settings-", dir=parent)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(record, handle, separators=(",", ":"), ensure_ascii=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self._path)
            temporary = None
            os.chmod(self._path, 0o600)
        except SettingsStorageError:
            raise
        except OSError as exc:
            raise SettingsStorageError(
                "Settings are not writable; mount a writable MaFl data volume at /data"
            ) from exc
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
