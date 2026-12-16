PYTHON ?= .venv/bin/python
UV ?= UV_CACHE_DIR=$(CURDIR)/.uv-cache uv
APP_UID ?= 1000
APP_GID ?= 1000

.PHONY: install api web dev build build-frontend build-backend test lint format check docker docker-down fix-perms

install:
	$(UV) sync

api:
	$(UV) run trade serve

web:
	npm --prefix frontend run dev

dev:
	@echo "Run 'make api' and 'make web' in two terminals."

build: build-backend build-frontend

# 后端产物：dist/*.whl、dist/*.tar.gz（不含前端）
build-backend:
	$(UV) build

# 前端产物：frontend/dist 静态文件（可独立部署）
build-frontend:
	npm --prefix frontend ci
	npm --prefix frontend run build

test:
	$(UV) run pytest
	npm --prefix frontend run test:run

lint:
	$(UV) run ruff check src tests
	npm --prefix frontend run lint

format:
	$(UV) run ruff format src tests

# Validate config/config.toml; exits non-zero on real problems.
check:
	$(UV) run trade-check

# Build the image and (re)start the service. All settings come from config/config.toml.
docker:
	docker compose up -d --build --remove-orphans

docker-down:
	docker compose down

# 用 root 容器把 bind mount 的 data/logs 属主改成 compose 里的运行 UID。
# 默认固定为 compose.yaml 的 1000:1000：宿主机以 root 运行时 id -u 是 0，
# 不能直接用 root 作为属主，否则容器里的 uid 1000 仍然无法写入。
# 现象：api 启动即退出并报 "/app/logs is not writable by uid 1000"。
fix-perms:
	docker run --rm -u 0 --entrypoint sh \
		-v "$(CURDIR)/data":/app/data -v "$(CURDIR)/logs":/app/logs \
		trade-api:latest -c 'chown -R $(APP_UID):$(APP_GID) /app/data /app/logs && ls -ld /app/logs'
	@echo "data/ 与 logs/ 已归属 $(APP_UID):$(APP_GID)"
