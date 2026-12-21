"""Strict environment parsing for fixed, read-only check targets."""

from __future__ import annotations

import ipaddress
import json
import math
import os
import re
from typing import Mapping
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_CRAFTY_URL = "https://crafty_server_1:8443"
# The separate Playit package binds its WebUI to host loopback. Its manifest
# publishes the authenticated Umbrel app gateway on host port 18888.
DEFAULT_PLAYIT_URL = "http://host.docker.internal:18888"
DEFAULT_MINECRAFT_HOST = "crafty_server_1"
MAX_EXTRA_TARGETS = 8
MAX_PLAYIT_TUNNELS = 16
MAX_PLAYIT_TUNNELS_BYTES = 16 * 1024
# Docker Compose DNS names may contain underscores.
_HOST_LABEL = re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?\Z")
_TARGET_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,31}\Z")
_RESERVED_IDS = {"crafty", "playit", "minecraft", "tunnel"}


class ConfigError(ValueError):
    """Raised for unsafe or unusable application configuration."""


def _host(value: str, variable: str) -> str:
    value = value.strip().rstrip(".").lower()
    if not value or len(value) > 253:
        raise ConfigError(f"{variable} must contain a hostname or IP address")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        return value
    try:
        value.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ConfigError(f"{variable} must be an ASCII hostname or IP address") from exc
    if not all(_HOST_LABEL.fullmatch(label) for label in value.split(".")):
        raise ConfigError(f"{variable} has an invalid hostname")
    return value


def _integer(value: str, variable: str, minimum: int, maximum: int) -> int:
    if not re.fullmatch(r"[0-9]+", value.strip()):
        raise ConfigError(f"{variable} must be a non-negative integer")
    number = int(value)
    if not minimum <= number <= maximum:
        raise ConfigError(f"{variable} must be between {minimum} and {maximum}")
    return number


def _number(value: str, variable: str, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise ConfigError(f"{variable} must be a number") from exc
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ConfigError(f"{variable} must be between {minimum} and {maximum}")
    return number


def _boolean(value: str, variable: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{variable} must be true or false")


def _http_url(raw: str, variable: str) -> str:
    raw = raw.strip()
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise ConfigError(f"{variable} is not a valid URL") from exc
    if parsed.scheme not in {"http", "https"} or parsed.hostname is None:
        raise ConfigError(f"{variable} must be an http:// or https:// URL with a host")
    if parsed.username is not None or parsed.password is not None:
        raise ConfigError(f"{variable} must not contain credentials")
    if parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
        raise ConfigError(f"{variable} must not contain a path, query or fragment")
    host = _host(parsed.hostname, variable)
    _integer(str(port or (443 if parsed.scheme == "https" else 80)), variable, 1, 65535)
    bracketed_host = f"[{host}]" if ":" in host else host
    netloc = bracketed_host if port is None else f"{bracketed_host}:{port}"
    return f"{parsed.scheme}://{netloc}"


class ExtraTarget(BaseModel):
    """An additional fixed target; its URL is never publicly serialized."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")
    name: str = Field(min_length=1, max_length=64)
    url: str


class Endpoint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    host: str
    port: int = Field(ge=1, le=65535)


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    crafty_url: str
    playit_url: str
    minecraft: Endpoint
    tunnels: tuple[Endpoint, ...] = ()
    extra_http_targets: tuple[ExtraTarget, ...] = ()
    http_timeout: float = Field(gt=0, le=30)
    protocol_timeout: float = Field(gt=0, le=30)
    cache_seconds: float = Field(ge=0, le=300)
    widget_refresh_seconds: int = Field(default=30, ge=5, le=3600)
    verify_tls: bool = False
    crafty_api_token: str | None = Field(default=None, exclude=True, repr=False)
    http_max_bytes: int = Field(default=65_536, ge=1024, le=1_048_576)
    protocol_max_bytes: int = Field(default=1_048_576, ge=1024, le=2_097_152)

    @property
    def tunnel(self) -> Endpoint | None:
        """Compatibility view of the first tunnel for older integrations."""
        return self.tunnels[0] if self.tunnels else None


def tunnels_to_json(tunnels: tuple[Endpoint, ...]) -> str:
    return json.dumps(
        [endpoint.model_dump(mode="json") for endpoint in tunnels],
        separators=(",", ":"),
        ensure_ascii=True,
    )


def parse_playit_tunnels(raw: object, variable: str = "PLAYIT_TUNNELS") -> tuple[Endpoint, ...]:
    """Parse canonical tunnel JSON or an API array without exposing targets in errors."""
    if isinstance(raw, str):
        if len(raw.encode("utf-8")) > MAX_PLAYIT_TUNNELS_BYTES:
            raise ConfigError(f"{variable} exceeds the 16 KiB input limit")
        try:
            entries = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{variable} must be a valid JSON array") from exc
    else:
        entries = raw
    if not isinstance(entries, (list, tuple)):
        raise ConfigError(f"{variable} must be a JSON array")
    if len(entries) > MAX_PLAYIT_TUNNELS:
        raise ConfigError(f"{variable} supports at most {MAX_PLAYIT_TUNNELS} tunnels")

    tunnels: list[Endpoint] = []
    seen: set[tuple[str, int]] = set()
    for index, entry in enumerate(entries):
        item_variable = f"{variable}[{index}]"
        if not isinstance(entry, dict) or set(entry) != {"host", "port"}:
            raise ConfigError(f"{item_variable} must contain only host and port")
        host = entry["host"]
        port = entry["port"]
        if not isinstance(host, str):
            raise ConfigError(f"{item_variable} host must be a string")
        if type(port) is not int:
            raise ConfigError(f"{item_variable} port must be an integer")
        normalized_host = _host(host, f"{item_variable} host")
        normalized_port = _integer(str(port), f"{item_variable} port", 1, 65535)
        identity = (normalized_host, normalized_port)
        if identity in seen:
            raise ConfigError(f"{variable} contains a duplicate tunnel endpoint")
        seen.add(identity)
        tunnels.append(Endpoint(host=normalized_host, port=normalized_port))
    return tuple(tunnels)


def _environment_tunnels(env: Mapping[str, str]) -> tuple[Endpoint, ...]:
    raw = env.get("PLAYIT_TUNNELS", "")
    has_canonical = bool(raw.strip())
    legacy_host = env.get("PLAYIT_TUNNEL_HOST", "").strip()
    if has_canonical and legacy_host:
        raise ConfigError("PLAYIT_TUNNELS cannot be combined with legacy tunnel settings")
    if has_canonical:
        return parse_playit_tunnels(raw)
    if not legacy_host:
        return ()
    return (
        Endpoint(
            host=_host(legacy_host, "PLAYIT_TUNNEL_HOST"),
            port=_integer(
                env.get("PLAYIT_TUNNEL_PORT", "25565"), "PLAYIT_TUNNEL_PORT", 1, 65535
            ),
        ),
    )


def _extra_targets(env: Mapping[str, str]) -> tuple[ExtraTarget, ...]:
    raw = env.get("EXTRA_HTTP_TARGETS", "").strip()
    if not raw:
        return ()
    entries = raw.split(",")
    if len(entries) > MAX_EXTRA_TARGETS:
        raise ConfigError(f"EXTRA_HTTP_TARGETS supports at most {MAX_EXTRA_TARGETS} targets")
    targets: list[ExtraTarget] = []
    seen = set(_RESERVED_IDS)
    for entry in entries:
        try:
            assignment, raw_url = entry.split("|", 1)
            target_id, name = assignment.split("=", 1)
        except ValueError as exc:
            raise ConfigError(
                "EXTRA_HTTP_TARGETS entries must use id=Display name|http://host:port"
            ) from exc
        target_id = target_id.strip()
        name = name.strip()
        if not _TARGET_ID.fullmatch(target_id):
            raise ConfigError("An extra target has an invalid id")
        if target_id in seen:
            raise ConfigError("Extra target ids must be unique and not replace core checks")
        if (
            not name
            or len(name) > 64
            or not name.isprintable()
            or any(character in name for character in ",|")
        ):
            raise ConfigError(f"Extra target {target_id} has an invalid display name")
        seen.add(target_id)
        targets.append(
            ExtraTarget(
                id=target_id,
                name=name,
                url=_http_url(raw_url, f"EXTRA_HTTP_TARGETS[{target_id}]"),
            )
        )
    return tuple(targets)


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    api_token = env.get("CRAFTY_API_TOKEN", "").strip()
    if len(api_token) > 4096 or not api_token.isprintable():
        raise ConfigError("CRAFTY_API_TOKEN is too long or contains invalid characters")
    return Settings(
        crafty_url=_http_url(env.get("CRAFTY_URL", DEFAULT_CRAFTY_URL), "CRAFTY_URL"),
        playit_url=_http_url(env.get("PLAYIT_URL", DEFAULT_PLAYIT_URL), "PLAYIT_URL"),
        minecraft=Endpoint(
            host=_host(
                env.get("MINECRAFT_HOST", DEFAULT_MINECRAFT_HOST), "MINECRAFT_HOST"
            ),
            port=_integer(env.get("MINECRAFT_PORT", "25565"), "MINECRAFT_PORT", 1, 65535),
        ),
        tunnels=_environment_tunnels(env),
        extra_http_targets=_extra_targets(env),
        http_timeout=_number(
            env.get("HTTP_TIMEOUT_SECONDS", "3"), "HTTP_TIMEOUT_SECONDS", 0.1, 30
        ),
        protocol_timeout=_number(
            env.get("PROTOCOL_TIMEOUT_SECONDS", "4"), "PROTOCOL_TIMEOUT_SECONDS", 0.1, 30
        ),
        cache_seconds=_number(env.get("CACHE_SECONDS", "10"), "CACHE_SECONDS", 0, 300),
        widget_refresh_seconds=_integer(
            env.get("WIDGET_REFRESH_SECONDS", "30"), "WIDGET_REFRESH_SECONDS", 5, 3600
        ),
        verify_tls=_boolean(env.get("VERIFY_TLS", "false"), "VERIFY_TLS"),
        crafty_api_token=api_token or None,
        http_max_bytes=_integer(
            env.get("HTTP_MAX_BYTES", "65536"), "HTTP_MAX_BYTES", 1024, 1_048_576
        ),
        protocol_max_bytes=_integer(
            env.get("PROTOCOL_MAX_BYTES", "1048576"),
            "PROTOCOL_MAX_BYTES",
            1024,
            2_097_152,
        ),
    )
