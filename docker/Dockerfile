# syntax=docker/dockerfile:1

ARG BASE=ghcr.io/linuxserver/baseimage-alpine:3.24@sha256:7315b19a32460a84b4474993ef33065483ffec792fbc70dbe12eab918aa2bbf4
ARG NODE=node:22.23.5-alpine3.24@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a

FROM ${NODE} AS interfaz
ARG VERSION_BUILD
ARG GIT_SHA
ARG VERSION_TAG
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY backend/app/__init__.py /src/backend/app/__init__.py
RUN LYDARR_VERSION_BUILD="${VERSION_BUILD}" LYDARR_GIT_SHA="${GIT_SHA}" \
    LYDARR_VERSION_TAG="${VERSION_TAG}" npm run build \
    && chmod -R go-w dist

FROM ${BASE} AS dependencias
RUN apk add --no-cache python3
COPY backend/requirements.lock /tmp/requirements.lock
RUN python3 -m venv /lsiopy \
    && /lsiopy/bin/pip install --no-cache-dir --require-hashes --only-binary=:all: \
        -r /tmp/requirements.lock
COPY backend/alembic.ini /src/backend/alembic.ini
COPY backend/alembic /src/backend/alembic
COPY backend/app /src/backend/app
COPY docker/root/ /src/raiz/
RUN chmod -R go-w /src

FROM ${BASE}
ARG VERSION_BUILD
ARG GIT_SHA
ARG VERSION_TAG
ARG BUILD_DATE
ARG PYTHON_SERIE=3.14
ARG FFMPEG_SERIE=8.1

RUN apk add --no-cache python3 ffmpeg \
    && python3 -c "import sys; v = '%d.%d' % sys.version_info[:2]; \
assert v == '${PYTHON_SERIE}', f'Python {v}, measured ${PYTHON_SERIE}'" \
    && ffmpeg -version | head -n 1 | grep -q "^ffmpeg version ${FFMPEG_SERIE}\." \
    || { echo "ffmpeg is not ${FFMPEG_SERIE}.x" >&2; exit 1; }

COPY --from=dependencias /lsiopy /lsiopy
COPY --from=dependencias /src/backend /app/backend
COPY --from=interfaz /src/frontend/dist /app/frontend/dist
COPY --from=dependencias /src/raiz/ /
RUN cd /app/backend && /lsiopy/bin/python -c \
    "from app.clients.lrclib import build_user_agent; print(build_user_agent())"

ENV CONFIG_DIR=/config \
    FRONTEND_DIR=/app/frontend/dist \
    FFMPEG_PATH=/usr/bin/ffmpeg \
    FFPROBE_PATH=/usr/bin/ffprobe \
    LISTEN_FILE=/run/lydarr/escucha \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LYDARR_VERSION_BUILD=${VERSION_BUILD} \
    LYDARR_GIT_SHA=${GIT_SHA} \
    LYDARR_VERSION_TAG=${VERSION_TAG}

LABEL maintainer="Lydarr contributors" \
      build_version="Lydarr ${VERSION_TAG} ${VERSION_BUILD}" \
      org.opencontainers.image.title="Lydarr" \
      org.opencontainers.image.authors="Lydarr contributors" \
      org.opencontainers.image.vendor="Lydarr" \
      org.opencontainers.image.url="https://lydarr.app" \
      org.opencontainers.image.documentation="https://github.com/lydarr-app/lydarr#readme" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.ref.name="${VERSION_TAG}" \
      org.opencontainers.image.description="Lyrics manager for Lidarr-managed music libraries" \
      org.opencontainers.image.source="https://github.com/lydarr-app/lydarr" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.version="${VERSION_BUILD}" \
      org.opencontainers.image.revision="${GIT_SHA}"

EXPOSE 8585
VOLUME /config
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD ["/usr/local/bin/lydarr-healthcheck"]
