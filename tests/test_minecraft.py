import asyncio
import json

import pytest

from app.checks.minecraft import (
    ProtocolError,
    build_status_request,
    check_minecraft,
    decode_varint,
    encode_varint,
    parse_status_packet,
    ping,
)
from app.config import Endpoint
from app.models import Status


def packet(payload: bytes) -> bytes:
    return encode_varint(len(payload)) + payload


def response_payload() -> bytes:
    payload = json.dumps(
        {
            "version": {"name": "Fixture Java 1.0", "protocol": 999},
            "players": {
                "max": 20,
                "online": 3,
                "sample": [{"name": "Synthetic player", "id": "fixture-id"}],
            },
            "description": {"text": "Synthetic fixture only"},
            "favicon": "data:image/png;base64,fixture",
        },
        separators=(",", ":"),
    ).encode()
    return packet(encode_varint(0) + encode_varint(len(payload)) + payload)


@pytest.mark.parametrize(
    ("value", "encoded"),
    [
        (0, b"\x00"),
        (1, b"\x01"),
        (127, b"\x7f"),
        (128, b"\x80\x01"),
        (25565, b"\xdd\xc7\x01"),
        (-1, b"\xff\xff\xff\xff\x0f"),
    ],
)
def test_varint_encoding(value: int, encoded: bytes) -> None:
    assert encode_varint(value) == encoded


def test_varint_decoding_consumes_exact_bytes() -> None:
    assert decode_varint(b"prefix\xdd\xc7\x01suffix", 6) == (25565, 9)


@pytest.mark.parametrize(
    "data",
    [b"", b"\x80", b"\x80\x80\x80\x80\x80\x00", b"\xff\xff\xff\xff\x1f"],
)
def test_invalid_varints_are_rejected(data: bytes) -> None:
    with pytest.raises(ProtocolError):
        decode_varint(data)


def test_handshake_contains_protocol_and_status_request() -> None:
    request = build_status_request("mc.example", 25565)
    host = b"mc.example"
    handshake_body = (
        b"\x00\xff\xff\xff\xff\x0f"
        + bytes([len(host)])
        + host
        + b"\x63\xdd\x01"
    )
    assert request == bytes([len(handshake_body)]) + handshake_body + b"\x01\x00"


def test_status_parser_allowlists_public_fields() -> None:
    packet_bytes = response_payload()
    packet_length, offset = decode_varint(packet_bytes)
    result = parse_status_packet(packet_bytes[offset : offset + packet_length])
    assert result == {
        "players_online": 3,
        "players_max": 20,
        "version": "Fixture Java 1.0",
    }
    assert "Synthetic player" not in str(result)
    assert "favicon" not in result


@pytest.mark.parametrize(
    "body",
    [
        b"\x01\x02{}",
        b"\x00\x03{}",
        b"\x00\x02{}",
        b"\x00\x02[]",
    ],
)
def test_invalid_status_packets_are_rejected(body: bytes) -> None:
    with pytest.raises(ProtocolError):
        parse_status_packet(body)


@pytest.mark.parametrize(
    "players",
    [
        None,
        [],
        {},
        {"online": True, "max": 20},
        {"online": 1, "max": False},
        {"online": -1, "max": 20},
        {"online": 1, "max": -1},
        {"online": "1", "max": 20},
    ],
)
def test_invalid_players_are_rejected(players) -> None:
    raw = json.dumps({"players": players}).encode()
    body = b"\x00" + encode_varint(len(raw)) + raw
    with pytest.raises(ProtocolError):
        parse_status_packet(body)


@pytest.mark.asyncio
async def test_real_fragmented_server_list_ping() -> None:
    request_seen = asyncio.Event()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        request = await reader.read(1024)
        assert request.startswith(b"\x13\x00")
        request_seen.set()
        response = response_payload()
        for byte in response:
            writer.write(bytes([byte]))
            await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        result = await ping(Endpoint(host="127.0.0.1", port=port), timeout=1)
        await asyncio.wait_for(request_seen.wait(), 0.1)
        assert result["players_online"] == 3
        assert result["players_max"] == 20
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_minecraft_success_has_public_fields_only() -> None:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(1024)
        writer.write(response_payload())
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        result = await check_minecraft(Endpoint(host="127.0.0.1", port=port), timeout=1)
        assert result.status == Status.ONLINE
        assert result.players_online == 3
        assert result.latency_ms is not None
        assert "Synthetic player" not in result.model_dump_json()
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["timeout", "oversize", "truncated"])
async def test_network_failures_become_offline(mode: str) -> None:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(1024)
        if mode == "timeout":
            await asyncio.sleep(0.2)
        elif mode == "oversize":
            writer.write(encode_varint(2048))
            await writer.drain()
        else:
            writer.write(b"\x20\x00\x02{}")
            await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        result = await check_minecraft(
            Endpoint(host="127.0.0.1", port=port),
            timeout=0.03,
            max_response_bytes=1024,
        )
        assert result.status == Status.OFFLINE
        assert result.error in {"timeout", "connection failed", "invalid server response"}
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_unconfigured_tunnel_is_unknown_not_offline() -> None:
    result = await check_minecraft(None, timeout=0.1)
    assert result.status == Status.UNKNOWN
    assert result.error == "not configured"
