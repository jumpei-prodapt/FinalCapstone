# The demo image for graders (ADR-153): one image for the seed, the API, the Streamlit
# workbench and the HTMX web UI. Run it with `docker compose --profile demo up --build`.
#
# - Built from uv.lock (`uv sync --frozen --no-dev`); no key, .env or data/ goes in (see
#   .dockerignore). The model key reaches the api container only, at run time.
# - Tesseract (OCR) and the local embedding model (bge-small-en-v1.5, about 64 MB) are baked
#   in, so the demo downloads nothing at run time.
# - Runs as a non-root user. Every command is a Python module (no shell scripts, so CRLF
#   line endings from a Windows checkout cannot break a start-up).

# Base images pinned by exact tag and digest (multi-arch index; checked 2026-12-16).
ARG PYTHON_IMAGE=python:3.13.18-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.11.6@sha256:b1e699368d24c57cda93c338a57a8c5a119009ba809305cc8e86986d4a006754

FROM ${UV_IMAGE} AS uv

# --- build: the locked environment in /app/.venv ---
FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.13 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_NO_CACHE=1
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# --- runtime ---
FROM ${PYTHON_IMAGE} AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /home/app --create-home app \
    && mkdir -p /demo-state \
    && chown app:app /demo-state \
    && chmod 0700 /demo-state
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEMO_DIR=/demo-state \
    FASTEMBED_CACHE_PATH=/opt/fastembed \
    HF_HUB_DISABLE_TELEMETRY=1
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY . /app
# The embedding model, fetched once at build time into a read-only folder (W202).
RUN python -m scripts.demo.warm \
    && chmod -R a+rX /opt/fastembed
ENV HF_HUB_OFFLINE=1
USER app
EXPOSE 8000 8501 8700
CMD ["python", "-m", "scripts.demo.serve", "--host", "0.0.0.0", "--port", "8000"]
