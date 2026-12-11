# syntax=docker/dockerfile:1

# 纯 API 镜像：前端是独立产物（见 Dockerfile.web），不再烘进 Python 镜像。
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/app/.venv/bin:${PATH}"
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl util-linux \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN pip install "uv>=0.13" && uv sync --frozen --no-dev

COPY config/config.example.toml ./config/config.example.toml
COPY config/config.example.toml ./config/config.toml

RUN useradd --create-home --uid 10001 trade \
    && mkdir -p data logs \
    && chown -R trade:trade /app \
    # The compose service may run with the host UID instead of trade; code and
    # virtualenv files must remain readable by any runtime UID.
    && chmod -R a+rX /app

COPY docker/entrypoint.sh /usr/local/bin/trade-entrypoint
COPY docker/healthcheck.sh /usr/local/bin/trade-healthcheck
RUN chmod 0755 /usr/local/bin/trade-entrypoint /usr/local/bin/trade-healthcheck

ENTRYPOINT ["trade-entrypoint"]

# 监听地址与端口来自 config/config.toml 的 [server]：镜像既不 EXPOSE 固定端口，
# 也不给 serve 传 --host/--port，避免出现第二个“事实来源”。
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["/usr/local/bin/trade-healthcheck"]

CMD ["trade", "serve"]
