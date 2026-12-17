import asyncio

import pytest

from app.checks.http import HttpCheck
from app.models import Status


async def serve(handler) -> tuple[asyncio.AbstractServer, str]:
    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, f"http://127.0.0.1:{port}"


async def stop(server: asyncio.AbstractServer) -> None:
    server.close()
    await server.wait_closed()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "expected"),
    [(200, Status.ONLINE), (204, Status.ONLINE), (302, Status.ONLINE), (401, Status.ONLINE), (403, Status.ONLINE), (404, Status.OFFLINE), (500, Status.OFFLINE)],
)
async def test_http_status_classification(status: int, expected: Status) -> None:
    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        headers = (
            b"Location: http://127.0.0.1:1/unreachable\r\n" if status == 302 else b""
        )
        writer.write(
            f"HTTP/1.1 {status} Fixture\r\n".encode()
            + headers
            + b"Content-Length: 2\r\nConnection: close\r\n\r\nok"
        )
        await writer.drain()
        writer.close()

    server, url = await serve(handler)
    try:
        result = await HttpCheck(timeout=1, verify_tls=True).check("fixture", "Fixture", url)
        assert result.status == expected
        assert result.error is None if expected == Status.ONLINE else result.error == f"HTTP {status}"
    finally:
        await stop(server)


@pytest.mark.asyncio
async def test_redirect_target_is_not_requested() -> None:
    request_count = 0

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal request_count
        request_count += 1
        await reader.readuntil(b"\r\n\r\n")
        writer.write(
            b"HTTP/1.1 302 Found\r\nLocation: /forbidden\r\n"
            b"Content-Length: 0\r\nConnection: close\r\n\r\n"
        )
        await writer.drain()
        writer.close()

    server, url = await serve(handler)
    try:
        result = await HttpCheck(timeout=1).check("fixture", "Fixture", url)
        assert result.status == Status.ONLINE
        assert request_count == 1
    finally:
        await stop(server)


@pytest.mark.asyncio
async def test_response_size_limit_is_enforced_on_raw_stream() -> None:
    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Length: 4096\r\nConnection: close\r\n\r\n"
            + b"x" * 4096
        )
        await writer.drain()
        writer.close()

    server, url = await serve(handler)
    try:
        result = await HttpCheck(timeout=1, max_bytes=1024).check("fixture", "Fixture", url)
        assert result.status == Status.OFFLINE
        assert result.error == "response too large"
    finally:
        await stop(server)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["stall", "drip"])
async def test_total_timeout_covers_headers_and_slow_body(mode: str) -> None:
    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        if mode == "drip":
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\nConnection: close\r\n\r\nx"
            )
            await writer.drain()
        await asyncio.sleep(0.2)
        writer.close()

    server, url = await serve(handler)
    try:
        result = await HttpCheck(timeout=0.03).check("fixture", "Fixture", url)
        assert result.status == Status.OFFLINE
        assert result.error == "timeout"
    finally:
        await stop(server)


@pytest.mark.asyncio
async def test_connection_failure_does_not_leak_target() -> None:
    result = await HttpCheck(timeout=0.1).check(
        "fixture", "Fixture", "http://127.0.0.1:1"
    )
    assert result.status == Status.OFFLINE
    assert result.error == "connection failed"
    assert "127.0.0.1" not in result.model_dump_json()
