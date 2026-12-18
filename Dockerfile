# syntax=docker/dockerfile:1.20
ARG PYTHON_IMAGE=python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

# Isolated test target: docker build --target test .
FROM ${PYTHON_IMAGE} AS test
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /opt/mafl-status
COPY requirements-dev.txt ./
RUN python -m pip install --require-hashes --no-deps -r requirements-dev.txt
COPY app ./app
COPY static ./static
COPY tests ./tests
COPY pytest.ini ./
RUN python -m compileall -q app tests && python -m pytest

# Minimal non-root runtime image; tests and test dependencies stay out of it.
FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /opt/mafl-status
RUN groupadd --gid 10001 mafl && useradd --uid 10001 --gid mafl --no-create-home mafl \
    && mkdir -p /data && chown mafl:mafl /data && chmod 700 /data
COPY requirements.txt ./
RUN python -m pip install --require-hashes --no-deps -r requirements.txt
COPY --chown=mafl:mafl app ./app
COPY --chown=mafl:mafl static ./static
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import json, urllib.request; assert json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:8000/api/health', timeout=3))['status'] == 'ok'"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
