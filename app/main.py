"""Read-only FastAPI routes and dependency-free dashboard."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import Settings, load_settings
from app.models import HealthResponse, StatusSnapshot
from app.monitor import StatusMonitor
from app.widgets import UmbrelWidgetResponse, build_widget_response

STATIC_DIRECTORY = Path(__file__).resolve().parent.parent / "static"
JSON_ROUTES = {"/api/health", "/api/status", "/widgets/status"}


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


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = load_settings() if settings is None else settings
    app = FastAPI(
        title="MaFl Status",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.monitor = StatusMonitor(settings)
    app.state.widget_refresh_seconds = settings.widget_refresh_seconds

    @app.middleware("http")
    async def read_only_response(request: Request, call_next) -> Response:
        if request.method not in {"GET", "HEAD"}:
            response = JSONResponse(
                status_code=405,
                content={"detail": "Method not allowed"},
                headers={"Allow": "GET, HEAD"},
            )
        elif request.url.path in JSON_ROUTES and request.query_params:
            response = JSONResponse(
                status_code=400,
                content={"detail": "Query parameters are not supported"},
            )
        else:
            response = await call_next(request)
        return _secure(response)

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse()

    @app.get("/api/status", response_model=StatusSnapshot)
    async def status(request: Request) -> StatusSnapshot:
        return await request.app.state.monitor.get_status()

    @app.get("/widgets/status", response_model=UmbrelWidgetResponse)
    async def umbrel_widget(request: Request) -> UmbrelWidgetResponse:
        snapshot = await request.app.state.monitor.get_status()
        return build_widget_response(
            snapshot, refresh_seconds=request.app.state.widget_refresh_seconds
        )

    app.mount("/", StaticFiles(directory=STATIC_DIRECTORY, html=True), name="dashboard")
    return app


app = create_app()
