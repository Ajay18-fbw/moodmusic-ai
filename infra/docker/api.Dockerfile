# API image: only the API and the shared packages are installed (no ML dependencies).
# Build from the repository root:  docker build -f infra/docker/api.Dockerfile .
FROM python:3.12-slim AS runtime

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:${PATH}"

WORKDIR /app

# Dependencies first (cached layer). Every workspace member's pyproject must exist for uv.
COPY pyproject.toml uv.lock .python-version ./
COPY apps/api/pyproject.toml apps/api/pyproject.toml
COPY packages/moodmusic_core/pyproject.toml packages/moodmusic_core/pyproject.toml
COPY packages/moodmusic_song_index/pyproject.toml packages/moodmusic_song_index/pyproject.toml
COPY ml/pyproject.toml ml/pyproject.toml
RUN uv sync --frozen --no-dev --package moodmusic-api --no-install-workspace

COPY packages/moodmusic_core packages/moodmusic_core
COPY packages/moodmusic_song_index packages/moodmusic_song_index
COPY apps/api apps/api
RUN uv sync --frozen --no-dev --package moodmusic-api

RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8000
CMD ["uvicorn", "moodmusic_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
