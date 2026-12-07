# syntax=docker/dockerfile:1.7
# =============================================================================
# AzurPromiliaCopilot (APC) Multi-Arch Container Image (linux/amd64, linux/arm64)
# Supports BOTH:
#   1. Official Web Cloud Game (`cloud_web`) via headless Chromium (zero emulator / zero ADB)
#   2. Android Emulator / Redroid / Cloud Phone over ADB + MaaTouch
# =============================================================================

FROM scratch AS prebuilt-wheelhouse

# Stage 1: Build pinned, APC-branded Alasio wheel (with compiled WebUI frontend)
# Runs natively on $BUILDPLATFORM; skipped in <1s when CI supplies `prebuilt-wheelhouse`.
FROM --platform=$BUILDPLATFORM python:3.13-slim-bookworm AS alasio-builder

COPY --from=ghcr.io/astral-sh/uv:0.6.6 /uv /uvx /usr/local/bin/

WORKDIR /src
COPY deploy/ deploy/
COPY --from=prebuilt-wheelhouse / /prebuilt/

RUN set -eux; \
    mkdir -p /wheelhouse; \
    if ls /prebuilt/alasio-*.whl >/dev/null 2>&1; then \
        cp /prebuilt/alasio-*.whl /wheelhouse/; \
    else \
        apt-get update; \
        apt-get install -y --no-install-recommends ca-certificates curl git gnupg; \
        curl -fsSL https://deb.nodesource.com/setup_22.x | bash -; \
        apt-get install -y --no-install-recommends nodejs; \
        npm install -g pnpm@10; \
        python deploy/build_alasio.py --work /tmp/alasio --out /wheelhouse; \
        rm -rf /tmp/alasio /var/lib/apt/lists/*; \
    fi

# Stage 2: Production runtime (amd64 / arm64)
FROM python:3.13-slim-bookworm AS runtime

ARG APC_VERSION=dev
LABEL org.opencontainers.image.title="AzurPromiliaCopilot" \
      org.opencontainers.image.description="Azur Promilia automation (Alasio WebUI + Web Cloud Game Chromium + Android ADB)" \
      org.opencontainers.image.url="https://apc.moe" \
      org.opencontainers.image.source="https://github.com/X-Zero-L/AzurPromiliaCopilot" \
      org.opencontainers.image.version="${APC_VERSION}" \
      org.opencontainers.image.licenses="GPL-3.0-only"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai \
    APC_CONTAINER=1 \
    APC_HOST=0.0.0.0 \
    APC_PORT=22467 \
    PATH="/opt/venv/bin:${PATH}"

# Runtime dependencies:
# - tini: PID 1 zombie reaper for Chromium & worker subprocesses
# - chromium + fonts-noto-cjk: Official Web Cloud Game (`cloud_web`) headless WebRTC H.264 mode
# - adb: Android ADB TCP connection support
# - libgl1 / libglib2.0-0 / libgomp1: OpenCV & ONNXRuntime OCR
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        adb \
        ca-certificates \
        chromium \
        curl \
        fonts-noto-cjk \
        git \
        libgl1 \
        libglib2.0-0 \
        libgomp1 \
        tini \
        tzdata; \
    ln -snf "/usr/share/zoneinfo/${TZ}" /etc/localtime; \
    echo "${TZ}" > /etc/timezone; \
    rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.6.6 /uv /usr/local/bin/uv

WORKDIR /app
COPY requirements.txt /tmp/requirements.txt
COPY --from=alasio-builder /wheelhouse /tmp/wheelhouse

RUN set -eux; \
    uv venv --python /usr/local/bin/python3 /opt/venv; \
    WHEEL="$(ls /tmp/wheelhouse/alasio-*.whl)"; \
    sed -E "s|^alasio==[^[:space:]]+|alasio[mod] @ file://${WHEEL}|" /tmp/requirements.txt > /tmp/req-docker.txt; \
    uv pip install --no-cache --python /opt/venv/bin/python -r /tmp/req-docker.txt; \
    rm -rf /tmp/requirements.txt /tmp/req-docker.txt /tmp/wheelhouse /usr/local/bin/uv

COPY . /app
COPY deploy/docker/entrypoint.sh /usr/local/bin/apc-entrypoint.sh

RUN set -eux; \
    chmod +x /usr/local/bin/apc-entrypoint.sh; \
    mkdir -p /opt/apc-defaults /app/config /app/log; \
    cp /app/config/deploy.template.yaml /opt/apc-defaults/deploy.template.yaml

VOLUME ["/app/config", "/app/log"]
EXPOSE 22467

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${APC_PORT:-22467}/" >/dev/null || exit 1

ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/apc-entrypoint.sh"]
