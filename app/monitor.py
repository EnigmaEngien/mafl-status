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
        checks = [
            self._http.check("crafty", "Crafty", self._settings.crafty_url),
            self._http.check("playit", "Playit WebUI", self._settings.playit_url),
            check_minecraft(
                self._settings.minecraft,
                timeout=self._settings.protocol_timeout,
                max_response_bytes=self._settings.protocol_max_bytes,
            ),
            check_minecraft(
                self._settings.tunnel,
                timeout=self._settings.protocol_timeout,
                max_response_bytes=self._settings.protocol_max_bytes,
            ),
            self._crafty.check(),
        ]
        checks.extend(
            self._http.check(target.id, target.name, target.url)
            for target in self._settings.extra_http_targets
        )
        results = await asyncio.gather(*checks)
        crafty, playit, minecraft, tunnel, crafty_metrics = results[:5]
        minecraft_service = ServiceStatus(
            id="minecraft",
            name="Minecraft (LAN)",
            status=minecraft.status,
            latency_ms=minecraft.latency_ms,
            checked_at=minecraft.checked_at,
            error=minecraft.error,
            minecraft=minecraft,
        )
        tunnel_service = ServiceStatus(
            id="tunnel",
            name="Playit Tunnel (öffentlich)",
            status=tunnel.status,
            latency_ms=tunnel.latency_ms,
            checked_at=tunnel.checked_at,
            error=tunnel.error,
            minecraft=tunnel,
        )
        services = [crafty, playit, minecraft_service, tunnel_service, *results[5:]]
        return StatusSnapshot(
            status=aggregate_status(services),
            checked_at=checked_at,
            refresh_after_seconds=self._settings.widget_refresh_seconds,
            services=services,
            crafty_metrics=crafty_metrics,
            playit_agent=PlayitAgentStatus(checked_at=checked_at),
        )
