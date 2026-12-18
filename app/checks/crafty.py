"""Bounded, allow-listed Crafty 4.x read-only API metrics."""

from __future__ import annotations

import asyncio
import json
import math
import re
from datetime import datetime, timezone
from typing import Any

import httpx

from app.config import Settings
from app.models import CraftyMetrics, Status

MAX_CRAFTY_SERVERS = 64
_SERVER_ID = re.compile(r"[a-z0-9-]{1,64}\Z")


class CraftyApiError(RuntimeError):
    def __init__(self, message: str, *, reachable: bool = True) -> None:
        super().__init__(message)
        self.reachable = reachable


def _number(value: object, *, maximum: float | None = None) -> float | int:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
        or (maximum is not None and value > maximum)
    ):
        raise CraftyApiError("invalid metric response")
    return value


def _count(value: object) -> int:
    if type(value) is not int or value < 0 or value > 2_147_483_647:
        raise CraftyApiError("invalid metric response")
    return value


def _display_size(value: object) -> str | None:
    if not isinstance(value, str) or not value or len(value) > 32:
        return None
    return value if value.isprintable() else None


class CraftyApiCheck:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    async def check(self) -> CraftyMetrics:
        checked_at = datetime.now(timezone.utc)
        if not self._settings.crafty_api_token:
            return CraftyMetrics(
                status=Status.UNKNOWN,
                checked_at=checked_at,
                error="Crafty API token not configured",
            )
        try:
            async with asyncio.timeout(self._settings.protocol_timeout):
                return await self._collect(checked_at)
        except TimeoutError:
            return self._failure(checked_at, "timeout", reachable=False)
        except CraftyApiError as exc:
            return self._failure(checked_at, str(exc), reachable=exc.reachable)
        except (httpx.TimeoutException, TimeoutError):
            return self._failure(checked_at, "timeout", reachable=False)
        except (httpx.HTTPError, OSError):
            return self._failure(checked_at, "connection failed", reachable=False)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            return self._failure(checked_at, "invalid metric response")

    @staticmethod
    def _failure(
        checked_at: datetime, error: str, *, reachable: bool = True
    ) -> CraftyMetrics:
        return CraftyMetrics(
            status=Status.DEGRADED if reachable else Status.OFFLINE,
            checked_at=checked_at,
            error=error,
        )

    async def _collect(self, checked_at: datetime) -> CraftyMetrics:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self._settings.http_timeout),
            follow_redirects=False,
            trust_env=False,
            verify=self._settings.verify_tls,
            max_redirects=0,
            transport=self._transport,
        ) as client:
            servers = await self._get_json(client, "/api/v2/servers", list)
            if len(servers) > MAX_CRAFTY_SERVERS:
                raise CraftyApiError("too many Crafty servers to check safely")
            server_ids: list[str] = []
            for server in servers:
                if not isinstance(server, dict):
                    raise CraftyApiError("invalid server list response")
                server_id = server.get("server_id")
                if not isinstance(server_id, str) or not _SERVER_ID.fullmatch(server_id):
                    raise CraftyApiError("invalid server list response")
                if server_id in server_ids:
                    raise CraftyApiError("invalid server list response")
                server_ids.append(server_id)

            semaphore = asyncio.Semaphore(8)

            async def bounded_stats(server_id: str):
                async with semaphore:
                    return await self._get_json(
                        client, f"/api/v2/servers/{server_id}/stats", dict
                    )

            results = await asyncio.gather(
                self._get_json(client, "/api/v2/crafty/stats", dict),
                *(bounded_stats(server_id) for server_id in server_ids),
                return_exceptions=True,
            )

        host_result = results[0]
        host_cpu: float | int | None = None
        host_ram: float | int | None = None
        host_ram_used: str | None = None
        host_ram_total: str | None = None
        host_failed = isinstance(host_result, BaseException)
        if not host_failed:
            assert isinstance(host_result, dict)
            host_cpu = _number(host_result.get("cpu_usage"), maximum=100)
            host_ram = _number(host_result.get("mem_percent"), maximum=100)
            host_ram_used = _display_size(host_result.get("mem_usage"))
            host_ram_total = _display_size(host_result.get("mem_total"))

        running = 0
        players = 0
        server_failed = False
        for result in results[1:]:
            if isinstance(result, BaseException):
                server_failed = True
                continue
            assert isinstance(result, dict)
            is_running = result.get("running")
            if not isinstance(is_running, bool):
                raise CraftyApiError("invalid server stats response")
            if is_running:
                running += 1
                players += _count(result.get("online"))
        partial = host_failed or server_failed
        return CraftyMetrics(
            status=Status.DEGRADED if partial else Status.ONLINE,
            checked_at=checked_at,
            servers_running=None if server_failed else running,
            servers_total=len(server_ids),
            players_online=None if server_failed else players,
            host_cpu_percent=host_cpu,
            host_ram_percent=host_ram,
            host_ram_used=host_ram_used,
            host_ram_total=host_ram_total,
            error="partial Crafty metrics unavailable" if partial else None,
        )

    async def _get_json(
        self, client: httpx.AsyncClient, path: str, expected_type: type
    ) -> Any:
        try:
            async with client.stream(
                "GET",
                f"{self._settings.crafty_url}{path}",
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {self._settings.crafty_api_token}",
                    "User-Agent": "MaFl-Status/1",
                },
            ) as response:
                if response.status_code in {401, 403}:
                    raise CraftyApiError("Crafty API authentication failed")
                if response.status_code != 200:
                    raise CraftyApiError(f"Crafty API HTTP {response.status_code}")
                body = bytearray()
                async for chunk in response.aiter_raw():
                    body.extend(chunk)
                    if len(body) > self._settings.http_max_bytes:
                        raise CraftyApiError("Crafty API response too large")
        except CraftyApiError:
            raise
        except (httpx.TimeoutException, TimeoutError):
            raise
        except (httpx.HTTPError, OSError) as exc:
            raise CraftyApiError("connection failed", reachable=False) from exc
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CraftyApiError("invalid metric response") from exc
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise CraftyApiError("invalid metric response")
        data = payload.get("data")
        if not isinstance(data, expected_type):
            raise CraftyApiError("invalid metric response")
        return data
