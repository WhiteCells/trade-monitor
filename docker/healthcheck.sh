#!/bin/sh
# Health probe that follows config/config.toml instead of a hard-coded port:
# the API port lives in [server] port, so the image must not guess it.
set -eu

config="${TRADE_CONFIG:-/app/config/config.toml}"
if [ ! -f "$config" ]; then
    config=/tmp/trade/config.toml
fi

port=$(python - "$config" <<'PY'
import sys
import tomllib

try:
    with open(sys.argv[1], "rb") as handle:
        print(tomllib.load(handle).get("server", {}).get("port") or 8000)
except Exception:
    print(8000)
PY
)

exec curl -fsS "http://127.0.0.1:${port}/api/v1/health"
