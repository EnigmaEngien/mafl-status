# MaFl Status DOX

## Purpose

MaFl Status is a read-only FastAPI status dashboard and umbrelOS widget provider for Crafty/Minecraft and Playit. Application code, tests and container releases live in this repository; the separate MaFls-store repository contains only the Umbrel package.

## Ownership

- `app/config.py` parses and validates environment configuration.
- `app/settings_store.py` owns authenticated MaFl-only settings persistence and secret redaction.
- `app/models.py` defines public status models and shared status values.
- `app/checks/` contains bounded HTTP, Crafty API and Minecraft Java protocol checks.
- `app/monitor.py` owns concurrent checks, caching and status aggregation.
- `app/widgets.py` owns the versioned Umbrel widget serialization contract.
- `app/main.py` wires read-only HTTP routes and static files.
- `static/` contains the dependency-free mobile dashboard.
- `tests/` contains isolated fixtures and local simulation services only.
- `Dockerfile` owns the isolated test stage and non-root runtime image.
- `compose.dev.yml` owns optional local development runtime hardening, not the Umbrel package.
- `.github/workflows/ci.yml` owns the reusable test workflow.
- `.github/workflows/release.yml` owns the GHCR multi-architecture release.

## Local Contracts

- All external service behavior is read-only. Never add lifecycle, Docker, Arcane or Umbrel mutation calls.
- Only MaFl Status's own protected settings file may be changed, through the authenticated settings endpoint. Runtime targets otherwise come from validated environment configuration; status and widget request parameters never select check targets.
- Settings writes require the dedicated `MAFL_SETTINGS_KEY` credential. Secret inputs are write-only and must never appear in responses, browser storage, logs or tests using real credentials.
- HTTP redirects are not followed. Network operations have short timeouts and bounded response/packet sizes.
- Public responses contain no credentials, secrets, cookies, private configuration or arbitrary target URLs.
- Keep Umbrel dashboard authentication enabled at the Umbrel proxy. Do not expose the application port publicly as a replacement for that authentication.
- Do not commit `.env`, `.a0proj`, credentials, production data or generated caches. Do not modify the store repository without an explicit request.
- Changes to widget output require exact schema tests and a README contract update.
- Do not claim Docker, deployment or external connectivity verification unless it was actually run.

## Work Guidance

- Make small, focused changes and preserve the separation between configuration, models, checks, aggregation and serialization.
- Use fixtures and loopback simulation servers for protocol and failure tests.
- Keep direct dependencies pinned. Use a non-root, slim container without host networking or Docker socket mounts.
- The Minecraft implementation targets Java Edition Server List Ping; it does not infer public tunnel health from the LAN check.

## Verification

- Run `python -m compileall -q app tests` after Python changes.
- With development dependencies installed, run `python -m pytest`.
- Run focused tests for changed protocol, timeout, aggregation, settings or widget behavior.
- Run `node --check static/app.js` and `node --check static/settings.js` after frontend changes.
- Inspect `git status --short` and the diff before any requested commit. Commits and pushes require explicit user requests.

## Child DOX Index

No child DOX files.
