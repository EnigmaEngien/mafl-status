"""Read-only service routes plus authenticated MaFl-only connection settings."""

from __future__ import annotations

import asyncio
import hmac
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.config import ConfigError, Settings, load_settings
from app.models import HealthResponse, StatusSnapshot
from app.monitor import StatusMonitor
from app.settings_store import (
    SettingsResponse,
    SettingsStorageError,
    SettingsStore,
    SettingsUpdate,
)
from app.widgets import (
    CraftyWidgetResponse,
    PlayitWidgetResponse,
    UmbrelWidgetResponse,
    build_crafty_widget_response,
    build_playit_widget_response,
    build_widget_response,
)

STATIC_DIRECTORY = Path(__file__).resolve().parent.parent / "static"
DEFAULT_SETTINGS_FILE = "/data/settings.json"
MAX_SETTINGS_BODY_BYTES = 65_536
JSON_ROUTES = {
    "/api/health",
    "/api/status",
    "/api/settings",
    "/widgets/status",
    "/widgets/crafty",
    "/widgets/playit",
}


def _secure(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'self'; form-action 'none'"
    )
    return response


def _settings_error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


def _authorize_settings(request: Request) -> None:
    expected = request.app.state.settings_key
    if not expected or len(expected) < 32:
        raise HTTPException(
            status_code=503,
            detail="Settings are disabled; configure a strong MAFL_SETTINGS_KEY",
        )
    supplied = request.headers.get("X-MaFl-Settings-Key", "")
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Settings authentication failed")


def _validate_settings_request(request: Request) -> JSONResponse | None:
    content_type = request.headers.get("content-type", "")
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        return _settings_error(415, "Settings require application/json")
    length = request.headers.get("content-length")
    if length is not None:
        try:
            if int(length) > MAX_SETTINGS_BODY_BYTES:
                return _settings_error(413, "Settings payload is too large")
        except ValueError:
            return _settings_error(400, "Invalid Content-Length")
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None and fetch_site.lower() != "same-origin":
        return _settings_error(403, "Cross-site settings changes are not allowed")
    origin = request.headers.get("origin")
    if origin:
        try:
            origin_host = urlsplit(origin).netloc.lower()
        except ValueError:
            origin_host = ""
        if not origin_host or origin_host != request.headers.get("host", "").lower():
            return _settings_error(403, "Cross-site settings changes are not allowed")
    return None


async def _settings_payload(request: Request) -> SettingsUpdate:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_SETTINGS_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Settings payload is too large")
    try:
        raw = json.loads(body)
        return SettingsUpdate.model_validate(raw)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, TypeError) as exc:
        # Never use FastAPI's default validation response: it can echo the input,
        # including write-only tokens supplied in an invalid request.
        raise HTTPException(status_code=422, detail="Invalid settings payload") from exc


def create_app(
    settings: Settings | None = None,
    *,
    settings_store: SettingsStore | None = None,
    settings_key: str | None = None,
) -> FastAPI:
    base_settings = load_settings() if settings is None else settings
    store = settings_store or SettingsStore(
        base_settings,
        os.environ.get("MAFL_SETTINGS_FILE", DEFAULT_SETTINGS_FILE),
    )
    app = FastAPI(
        title="MaFl Status",
        version="1.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.monitor = StatusMonitor(store.settings)
    app.state.settings_store = store
    app.state.settings_key = (
        os.environ.get("MAFL_SETTINGS_KEY", "") if settings_key is None else settings_key
    )

    @app.middleware("http")
    async def guarded_routes(request: Request, call_next) -> Response:
        path = request.url.path
        is_settings_write = request.method == "POST" and path == "/api/settings"
        if request.method not in {"GET", "HEAD"} and not is_settings_write:
            response = JSONResponse(
                status_code=405,
                content={"detail": "Method not allowed"},
                headers={"Allow": "GET, HEAD"},
            )
        elif path in JSON_ROUTES and request.query_params:
            response = _settings_error(400, "Query parameters are not supported")
        elif is_settings_write and (error := _validate_settings_request(request)):
            response = error
        else:
            response = await call_next(request)
        return _secure(response)

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse()

    @app.get("/api/status", response_model=StatusSnapshot)
    async def status(request: Request) -> StatusSnapshot:
        return await request.app.state.monitor.get_status()

    @app.get("/api/settings", response_model=SettingsResponse)
    async def get_connection_settings(request: Request) -> SettingsResponse:
        _authorize_settings(request)
        return request.app.state.settings_store.response()

    @app.post("/api/settings", response_model=SettingsResponse)
    async def update_connection_settings(request: Request) -> SettingsResponse:
        _authorize_settings(request)
        update = await _settings_payload(request)
        try:
            updated = await asyncio.to_thread(
                request.app.state.settings_store.update, update
            )
        except ConfigError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except SettingsStorageError as exc:
            raise HTTPException(
                status_code=503,
                detail="Settings could not be saved; check the writable MaFl data volume",
            ) from exc
        await request.app.state.monitor.update_settings(updated)
        return request.app.state.settings_store.response()

    @app.get("/widgets/status", response_model=UmbrelWidgetResponse)
    async def umbrel_widget(request: Request) -> UmbrelWidgetResponse:
        snapshot = await request.app.state.monitor.get_status()
        return build_widget_response(
            snapshot, refresh_seconds=snapshot.refresh_after_seconds
        )

    @app.get("/widgets/crafty", response_model=CraftyWidgetResponse)
    async def crafty_widget(request: Request) -> CraftyWidgetResponse:
        snapshot = await request.app.state.monitor.get_status()
        return build_crafty_widget_response(
            snapshot, refresh_seconds=snapshot.refresh_after_seconds
        )

    @app.get("/widgets/playit", response_model=PlayitWidgetResponse)
    async def playit_widget(request: Request) -> PlayitWidgetResponse:
        snapshot = await request.app.state.monitor.get_status()
        return build_playit_widget_response(
            snapshot, refresh_seconds=snapshot.refresh_after_seconds
        )

    app.mount("/", StaticFiles(directory=STATIC_DIRECTORY, html=True), name="dashboard")
    return app


app = create_app()
