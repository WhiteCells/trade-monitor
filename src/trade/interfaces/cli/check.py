"""Configuration check driven by the TOML file.

The platform reads config/config.toml and nothing else: there is no .env file
and no per-field environment override, so this command inspects exactly the
file the app will load — credentials, admin token and proxy reachability.
"""

from __future__ import annotations

import argparse
import os
import sys
import tomllib
from pathlib import Path
from typing import Any


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    value = raw.get(name)
    return value if isinstance(value, dict) else {}


def effective_config_path(explicit: str | None = None) -> Path:
    candidate = explicit or os.getenv("TRADE_CONFIG") or "config/config.toml"
    return Path(candidate)


def verify(raw: dict[str, Any], *, check_proxy: bool = True) -> list[str]:
    """Return human readable problems; empty means the setup is usable."""
    problems: list[str] = []
    okx = _section(raw, "okx")
    for key in ("api_key", "secret_key", "passphrase"):
        if not str(okx.get(key) or "").strip():
            problems.append(f"okx.{key} 为空：账户与下单接口不可用（公共行情不受影响）")
    proxy = str(okx.get("proxy") or "").strip()
    if proxy.lower() not in {"", "none", "direct", "off"} and check_proxy:
        from urllib.parse import urlsplit

        host = urlsplit(proxy).hostname or ""
        port = urlsplit(proxy).port or 0
        if host and port:
            from trade.infrastructure.transport import port_open

            if not port_open(host, port):
                problems.append(f"代理 {host}:{port} 当前不可达；启动后会尝试其他宿主地址或直连")
    admin_token = str(_section(raw, "server").get("admin_token") or "").strip()
    if not admin_token:
        problems.append("server.admin_token 为空：后台页面的保存操作处于禁用状态")
    elif len(admin_token) < 12:
        problems.append("server.admin_token 太短，建议至少 12 个字符")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="trade-check", description=__doc__)
    parser.add_argument("--config", default=None, help="默认 config/config.toml")
    parser.add_argument("--skip-proxy", action="store_true", help="不探测代理连通性")
    args = parser.parse_args(argv)

    path = effective_config_path(args.config)
    if not path.is_file():
        print(f"configuration not found: {path}", file=sys.stderr)
        return 2
    raw = _load(path)

    problems = verify(raw, check_proxy=not args.skip_proxy)
    print(f"config: {path}")
    if not problems:
        print("OK: 配置完整，代理可达")
        return 0
    for problem in problems:
        print(f"! {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
