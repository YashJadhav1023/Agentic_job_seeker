# Agentic Job Seeker backend: FastAPI + MCP + headless/remote Chromium for the apply bots.
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
    JOBHUB_BUN=/usr/local/bin/bun \
    JOBHUB_PROFILE=/app/data/profile.yaml \
    JOBHUB_PYTHON=/usr/local/bin/python \
    DISPLAY=:99 \
    TZ=Asia/Kolkata

# Virtual display + VNC/noVNC so you can log in to LinkedIn/Naukri/Indeed from your phone's browser.
RUN apt-get update && apt-get install -y --no-install-recommends \
        xvfb x11vnc novnc websockify fluxbox tini ca-certificates curl git tzdata fonts-liberation unzip \
    && rm -rf /var/lib/apt/lists/*

# Bun runs the ai-job-search LinkedIn public-search CLI (zero runtime deps).
COPY --from=oven/bun:1.4.4 /usr/local/bin/bun /usr/local/bin/bun

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && chmod -R a+rX /opt/pw-browsers \
    && rm -rf /var/lib/apt/lists/*

# pdftotext reads the resume for job scoring (kept after the heavy layers so they stay cached).
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# Obscura (Apache-2.0): lightweight headless browser with CDP. Standard non-stealth build only.
ARG OBSCURA_VERSION=v0.2.9
RUN ARCH=$(uname -m) && \
    case "$ARCH" in \
      x86_64) OBSCURA_ARCH="x86_64"; OBSCURA_SHA256="c96b3997f6a9993b113d3f680d4c0799583dace51bc6329803b34d9ec9c71b25" ;; \
      aarch64|arm64) OBSCURA_ARCH="aarch64"; OBSCURA_SHA256="ef709abd0ebe8f1c777c8bf6b143420a9469a4982e3426f3eb626adcf029a527" ;; \
      *) echo "Unsupported arch for obscura: $ARCH" && exit 1 ;; \
    esac && \
    mkdir -p /tmp/obscura && \
    curl -fsSL "https://github.com/h4ckf0r0day/obscura/releases/download/${OBSCURA_VERSION}/obscura-${OBSCURA_ARCH}-linux.tar.gz" -o /tmp/obscura.tar.gz && \
    echo "${OBSCURA_SHA256}  /tmp/obscura.tar.gz" | sha256sum -c - && \
    tar -xzf /tmp/obscura.tar.gz -C /tmp/obscura && \
    BIN=$(find /tmp/obscura -type f -name obscura | head -n1) && \
    test -n "$BIN" && install -m 0755 "$BIN" /usr/local/bin/obscura && \
    rm -rf /tmp/obscura /tmp/obscura.tar.gz && \
    /usr/local/bin/obscura --version

COPY . .
RUN ./scripts/fetch_vendored.sh

RUN useradd --create-home --uid 1000 jobhub \
    && mkdir -p /app/data /app/runs /app/.secrets /app/.profiles /app/.fastembed \
    && chmod 700 /app/.secrets \
    && chown -R jobhub:jobhub /app
USER jobhub

ENV JOBHUB_FASTEMBED_CACHE=/app/.fastembed
RUN python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='BAAI/bge-small-en-v1.5', cache_dir='/app/.fastembed')"

# Optional: kiro-cli for LLM post analysis (profile llm.provider: kiro + KIRO_API_KEY in deploy/.env).
# Build with --build-arg INSTALL_KIRO=1 (docker compose: JOBHUB_INSTALL_KIRO=1 in deploy/.env).
ARG INSTALL_KIRO=0
ENV PATH=/home/jobhub/.local/bin:$PATH
RUN if [ "$INSTALL_KIRO" = "1" ]; then curl -fsSL https://cli.kiro.dev/install | bash && kiro-cli --version; fi

ARG GIT_SHA=unknown
ENV JOBHUB_GIT_SHA=$GIT_SHA

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker/entrypoint.sh"]
