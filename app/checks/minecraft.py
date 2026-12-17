"""Bounded Minecraft Java Edition Server List Ping (protocol 47+)."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from typing import Any

from app.config import Endpoint
from app.models import MinecraftStatus, Status


class ProtocolError(ValueError):
    """The remote peer did not return a valid bounded status response."""


def encode_varint(value: int) -> bytes:
    """Encode a signed/unsigned 32-bit protocol integer."""
    if not -(1 << 31) <= value < (1 << 32):
        raise ValueError("VarInt value is outside the 32-bit range")
    value &= 0xFFFFFFFF
    encoded = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            byte |= 0x80
        encoded.append(byte)
        if not value:
            return bytes(encoded)


def decode_varint(data: bytes, offset: int = 0) -> tuple[int, int]:
    result = 0
    for index in range(5):
        position = offset + index
        if position >= len(data):
            raise ProtocolError("truncated VarInt")
        byte = data[position]
        if index == 4 and byte > 0x0F:
            raise ProtocolError("VarInt exceeds 32 bits")
        result |= (byte & 0x7F) << (7 * index)
        if not byte & 0x80:
            return result, position + 1
    raise ProtocolError("VarInt is too long")


def _string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    if len(encoded) > 32_767:
        raise ValueError("Minecraft hostname is too long")
    return encode_varint(len(encoded)) + encoded


def _packet(payload: bytes) -> bytes:
    return encode_varint(len(payload)) + payload


def build_status_request(host: str, port: int) -> bytes:
    handshake = (
        encode_varint(0)
        + encode_varint(-1)  # Ask the server to use its native version.
        + _string(host)
        + port.to_bytes(2, "big")
        + encode_varint(1)
    )
    return _packet(handshake) + _packet(encode_varint(0))


def parse_status_packet(packet: bytes) -> dict[str, Any]:
    packet_id, offset = decode_varint(packet)
    if packet_id != 0:
        raise ProtocolError("unexpected response packet")
    json_length, offset = decode_varint(packet, offset)
    if json_length != len(packet) - offset:
        raise ProtocolError("invalid JSON string length")
    try:
        payload = json.loads(packet[offset:].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ProtocolError("invalid status JSON") from exc
    if not isinstance(payload, dict):
        raise ProtocolError("status JSON must be an object")

    players = payload.get("players")
    if not isinstance(players, dict):
        raise ProtocolError("missing players object")
    online = players.get("online")
    maximum = players.get("max")
    if (
        isinstance(online, bool)
        or isinstance(maximum, bool)
        or not isinstance(online, int)
        or not isinstance(maximum, int)
        or online < 0
        or maximum < 0
        or online > 2_147_483_647
        or maximum > 2_147_483_647
    ):
        raise ProtocolError("invalid player counts")

    version = payload.get("version")
    version_name = version.get("name") if isinstance(version, dict) else None
    if not isinstance(version_name, str):
        version_name = None
    elif len(version_name) > 256:
        version_name = version_name[:256]
    return {
        "players_online": online,
        "players_max": maximum,
        "version": version_name,
    }


async def _read_varint(reader: asyncio.StreamReader) -> int:
    result = 0
    for index in range(5):
        byte = (await reader.readexactly(1))[0]
        if index == 4 and byte > 0x0F:
            raise ProtocolError("VarInt exceeds 32 bits")
        result |= (byte & 0x7F) << (7 * index)
        if not byte & 0x80:
            return result
    raise ProtocolError("VarInt is too long")


async def ping(
    endpoint: Endpoint, *, timeout: float, max_response_bytes: int = 1_048_576
) -> dict[str, Any]:
    """Return only allow-listed status fields from a real TCP handshake."""
    async with asyncio.timeout(timeout):
        reader, writer = await asyncio.open_connection(endpoint.host, endpoint.port)
        try:
            writer.write(build_status_request(endpoint.host, endpoint.port))
            await writer.drain()
            packet_length = await _read_varint(reader)
            if packet_length < 1 or packet_length > max_response_bytes:
                raise ProtocolError("response packet exceeds configured bounds")
            packet = await reader.readexactly(packet_length)
            result = parse_status_packet(packet)
            # Closing our side is sufficient after the complete bounded response.
            # Do not turn a valid ping into a timeout while awaiting peer close.
            writer.close()
            return result
        finally:
            writer.close()


def _error_name(exc: BaseException) -> str:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, (ProtocolError, json.JSONDecodeError, UnicodeError)):
        return "invalid server response"
    return "connection failed"


async def check_minecraft(
    endpoint: Endpoint | None,
    *,
    timeout: float,
    max_response_bytes: int = 1_048_576,
) -> MinecraftStatus:
    checked_at = datetime.now(timezone.utc)
    if endpoint is None:
        return MinecraftStatus(
            status=Status.UNKNOWN, checked_at=checked_at, error="not configured"
        )
    started = time.monotonic()
    try:
        result = await ping(
            endpoint, timeout=timeout, max_response_bytes=max_response_bytes
        )
    except (TimeoutError, OSError, asyncio.IncompleteReadError, ProtocolError) as exc:
        return MinecraftStatus(
            status=Status.OFFLINE,
            checked_at=checked_at,
            error=_error_name(exc),
        )
    latency = max(0, round((time.monotonic() - started) * 1000))
    return MinecraftStatus(
        status=Status.ONLINE,
        latency_ms=latency,
        checked_at=checked_at,
        **result,
    )
