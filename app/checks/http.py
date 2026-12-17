"""Read-only HTTP reachability checks with fixed targets and strict bounds."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import httpx

from app.models import ServiceStatus, Status


class ResponseTooLarge(Exception):
    """The response exceeded the configured compressed-byte bound."""


class HttpCheck:
    def __init__(
        self, *, timeout: float, max_bytes: int = 65_536, verify_tls: bool = False
    ) -> None:
        self._timeout = timeout
        self._max_bytes = max_bytes
        self._verify_tls = verify_tls

    async def check(self, service_id: str, name: str, url: str) -> ServiceStatus:
        try:
            async with asyncio.timeout(self._timeout):
                return await self._check(service_id, name, url)
        except TimeoutError:
            return self._result(
                service_id,
                name,
                Status.OFFLINE,
                datetime.now(timezone.utc),
                error="timeout",
            )

    async def _check(self, service_id: str, name: str, url: str) -> ServiceStatus:
        checked_at = datetime.now(timezone.utc)
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout),
                follow_redirects=False,
                trust_env=False,
                verify=self._verify_tls,
                max_redirects=0,
            ) as client:
                async with client.stream(
                    "GET",
                    url,
                    headers={"Accept": "text/html", "User-Agent": "MaFl-Status/1"},
                ) as response:
                    status = response.status_code
                    # A redirect itself proves reachability. Do not fetch its target
                    # or download an unnecessary body.
                    if not 300 <= status < 400:
                        bytes_read = 0
                        async for chunk in response.aiter_raw():
                            bytes_read += len(chunk)
                            if bytes_read > self._max_bytes:
                                raise ResponseTooLarge
        except (httpx.TimeoutException, TimeoutError):
            return self._result(
                service_id, name, Status.OFFLINE, checked_at, error="timeout"
            )
        except ResponseTooLarge:
            return self._result(
                service_id,
                name,
                Status.OFFLINE,
                checked_at,
                error="response too large",
            )
        except (httpx.HTTPError, OSError):
            return self._result(
                service_id,
                name,
                Status.OFFLINE,
                checked_at,
                error="connection failed",
            )

        latency = max(0, round((time.monotonic() - started) * 1000))
        reachable = 200 <= status < 400 or status in {401, 403}
        return self._result(
            service_id,
            name,
            Status.ONLINE if reachable else Status.OFFLINE,
            checked_at,
            latency_ms=latency,
            error=None if reachable else f"HTTP {status}",
        )

    @staticmethod
    def _result(
        service_id: str,
        name: str,
        status: Status,
        checked_at: datetime,
        *,
        latency_ms: int | None = None,
        error: str | None = None,
    ) -> ServiceStatus:
        return ServiceStatus(
            id=service_id,
            name=name,
            status=status,
            latency_ms=latency_ms,
            checked_at=checked_at,
            error=error,
        )
