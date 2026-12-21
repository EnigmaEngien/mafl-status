"""Concurrent checks, short-lived caching and credential-free aggregation."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

from app.checks.crafty import CraftyApiCheck
from app.checks.http import HttpCheck
from app.checks.minecraft import check_minecraft
from app.config import Settings
from app.models import PlayitAgentStatus, ServiceStatus, Status, StatusSnapshot

# Upper bound for parallel public tunnel pings; mirrors the Crafty API limit.
TUNNEL_CONCURRENCY = 8


def aggregate_status(services: list[ServiceStatus]) -> Status:
    configured = [service for service in services if service.status != Status.UNKNOWN]
    if not configured:
        return Status.UNKNOWN
    if all(service.status == Status.ONLINE for service in configured):
        return Status.ONLINE
    if all(service.status == Status.OFFLINE for service in configured):
        return Status.OFFLINE
    return Status.DEGRADED


class StatusMonitor:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._http = self._new_http(settings)
        self._crafty = CraftyApiCheck(settings)
        self._lock = asyncio.Lock()
        self._snapshot: StatusSnapshot | None = None
        self._expires_at = 0.0

    @staticmethod
    def _new_http(settings: Settings) -> HttpCheck:
        return HttpCheck(
            timeout=settings.http_timeout,
            max_bytes=settings.http_max_bytes,
            verify_tls=settings.verify_tls,
        )

    async def update_settings(self, settings: Settings) -> None:
        async with self._lock:
            self._settings = settings
            self._http = self._new_http(settings)
            self._crafty = CraftyApiCheck(settings)
            self._snapshot = None
            self._expires_at = 0.0

    async def get_status(self) -> StatusSnapshot:
        now = time.monotonic()
        if self._snapshot is not None and now < self._expires_at:
            return self._snapshot.model_copy(deep=True)
        async with self._lock:
            now = time.monotonic()
            if self._snapshot is not None and now < self._expires_at:
                return self._snapshot.model_copy(deep=True)
            self._snapshot = await self._collect()
            self._expires_at = time.monotonic() + self._settings.cache_seconds
            return self._snapshot.model_copy(deep=True)

    async def _collect(self) -> StatusSnapshot:
        checked_at = datetime.now(timezone.utc)
        tunnel_semaphore = asyncio.Semaphore(TUNNEL_CONCURRENCY)

        async def bounded_tunnel_check(endpoint):
            async with tunnel_semaphore:
                return await check_minecraft(
                    endpoint,
                    timeout=self._settings.protocol_timeout,
                    max_response_bytes=self._settings.protocol_max_bytes,
                )

        tunnels = self._settings.tunnels
        checks = [
            self._http.check("crafty", "Crafty", self._settings.crafty_url),
            self._http.check("playit", "Playit WebUI", self._settings.playit_url),
            check_minecraft(
                self._settings.minecraft,
                timeout=self._settings.protocol_timeout,
                max_response_bytes=self._settings.protocol_max_bytes,
            ),
            *(bounded_tunnel_check(endpoint) for endpoint in tunnels),
            self._crafty.check(),
        ]
        checks.extend(
            self._http.check(target.id, target.name, target.url)
            for target in self._settings.extra_http_targets
        )
        results = await asyncio.gather(*checks)
        crafty, playit, minecraft = results[0], results[1], results[2]
        tunnel_results = results[3 : 3 + len(tunnels)]
        crafty_metrics = results[3 + len(tunnels)]
        extras = results[4 + len(tunnels) :]

        # Synthetic identities only; configured order is preserved regardless
        # of completion order because asyncio.gather keeps input order.
        tunnel_services = [
            ServiceStatus(
                id=f"tunnel-{index + 1}",
                name=f"Playit Tunnel {index + 1}",
                status=result.status,
                latency_ms=result.latency_ms,
                checked_at=result.checked_at,
                error=result.error,
                minecraft=result,
            )
            for index, result in enumerate(tunnel_results)
        ]
        tunnel_error = (
            "not configured"
            if not tunnels
            else next(
                (service.error for service in tunnel_services if service.error), None
            )
        )
        tunnel_service = ServiceStatus(
            id="tunnel",
            name="Playit Tunnel (öffentlich)",
            status=aggregate_status(tunnel_services),
            checked_at=checked_at,
            error=tunnel_error,
        )
        minecraft_service = ServiceStatus(
            id="minecraft",
            name="Minecraft (LAN)",
            status=minecraft.status,
            latency_ms=minecraft.latency_ms,
            checked_at=minecraft.checked_at,
            error=minecraft.error,
            minecraft=minecraft,
        )
        services = [crafty, playit, minecraft_service, tunnel_service, *extras]
        return StatusSnapshot(
            status=aggregate_status(services),
            checked_at=checked_at,
            refresh_after_seconds=self._settings.widget_refresh_seconds,
            services=services,
            tunnels=tunnel_services,
            crafty_metrics=crafty_metrics,
            playit_agent=PlayitAgentStatus(checked_at=checked_at),
        )
