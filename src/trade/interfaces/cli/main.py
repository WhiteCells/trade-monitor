"""Command-line entry point.

Commands are registered in one table and implemented by layer-specific modules.
Argument parsing stays here; business logic never does.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from trade.infrastructure.config import ConfigError
from trade.infrastructure.okx_client import OkxApiError
from trade.interfaces.cli.commands import account as account_commands
from trade.interfaces.cli.commands import c2c as c2c_commands
from trade.interfaces.cli.commands import market as market_commands
from trade.interfaces.cli.commands import web as web_commands
from trade.interfaces.cli.common import (
    add_config_arg,
    history_end,
    load_config,
    positive_int,
    positive_interval,
)
from trade.interfaces.cli.formatting import AUTH_HINTS, error_code, make_emitter

__all__ = ["AUTH_HINTS", "build_parser", "main", "_error_code", "_make_emitter"]

# Backwards-compatible names used by tests and callers.
_error_code = error_code
_make_emitter = make_emitter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="trade", description="OKX 行情分析与交易平台")
    sub = parser.add_subparsers(dest="command", required=True)

    quotes = sub.add_parser("c2c", help="实时获取 C2C 买卖报价，按金额和支付方式筛选")
    add_config_arg(quotes)
    c2c_commands.add_arguments(quotes)

    candles = sub.add_parser("candles", help="获取最新 K 线")
    add_config_arg(candles)
    candles.add_argument("--bar", default=None, help="周期，例如 1m 或 5m")
    candles.add_argument("--limit", type=positive_int, default=None)

    once = sub.add_parser("collect-once", help="抓取一次 K 线、指标和盘口并落盘")
    add_config_arg(once)

    collect = sub.add_parser("collect", help="按配置持续采集行情")
    add_config_arg(collect)

    history = sub.add_parser("download-history", help="下载 OKX 官方历史行情到本地目录")
    add_config_arg(history)
    history.add_argument("--inst-id", default=None)
    history.add_argument("--output", default="history")
    history.add_argument("--days", type=positive_interval, default=365.0)
    history.add_argument("--end", type=history_end, default=None,
                         help="结束时间（ISO，未指定时区按 UTC），默认当前时间")
    history.add_argument("--bars", default=None, help="逗号分隔的周期")
    history.add_argument("--max-trades", type=positive_int, default=5_000)
    history.add_argument("--klines-only", action="store_true",
                         help="只下载 K 线，跳过成交、资金费率和订单簿")

    health = sub.add_parser("data-health", help="检查本地行情完整性、缺口和新鲜度")
    add_config_arg(health)
    health.add_argument("--data-root", default=None)
    health.add_argument("--inst-id", default=None)
    health.add_argument("--bars", default=None)
    health.add_argument("--json", action="store_true")

    compact = sub.add_parser("compact-data", help="把旧快照 K 线压缩为每行一根")
    compact.add_argument("--root", action="append", required=True, help="行情目录（含 klines/），可重复")
    compact.add_argument("--dry-run", action="store_true")

    feats = sub.add_parser("collect-features", help="采集多周期指标")
    add_config_arg(feats)
    feats.add_argument("--instruments", default=None)
    feats.add_argument("--bars", default=None)
    feats.add_argument("--interval", type=positive_interval, default=None)
    feats.add_argument("--once", action="store_true")
    feats.add_argument("--json", action="store_true")

    check = sub.add_parser("check-auth", help="检查实盘凭据，不下单")
    add_config_arg(check)

    account = sub.add_parser("account", help="读取实盘账户权益、持仓或未成交订单")
    add_config_arg(account)
    account.add_argument("--orders", action="store_true", help="改为列出未成交订单")

    book = sub.add_parser("order-book", help="获取盘口")
    add_config_arg(book)

    orders = sub.add_parser("orders", help="列出未成交订单")
    add_config_arg(orders)

    order = sub.add_parser("order", help="按配置提交实盘订单（默认只预览）")
    add_config_arg(order)
    order.add_argument("--confirm", action="store_true", help="确认后才会提交到 OKX 实盘")

    serve = sub.add_parser("serve", help="启动 HTTP API 与 React 看板")
    add_config_arg(serve)
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=positive_int, default=None)
    serve.add_argument("--static-dir", type=Path, default=None, help="前端构建目录，默认 frontend/dist")
    serve.add_argument("--collect", action=argparse.BooleanOptionalAction, default=True,
                       help="在同进程内启动行情采集（默认开启）")

    return parser


COMMANDS = {
    "c2c": c2c_commands.command,
    "candles": market_commands.candles,
    "order-book": market_commands.order_book,
    "orders": market_commands.orders,
    "collect-once": market_commands.collect_once,
    "collect": market_commands.collect,
    "collect-features": market_commands.collect_features,
    "download-history": market_commands.download_history,
    "data-health": market_commands.data_health,
    "compact-data": market_commands.compact_data,
    "order": market_commands.order,
    "check-auth": account_commands.check_auth,
    "account": account_commands.account,
    "serve": web_commands.serve,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args)
    except FileNotFoundError as exc:
        print(f"配置文件不存在：{exc}", file=sys.stderr)
        print("示例：cp config/config.example.toml config/config.toml", file=sys.stderr)
        return 2
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    handler = COMMANDS[args.command]
    try:
        return handler(args, config)
    except KeyboardInterrupt:
        return 0
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2
    except OkxApiError as exc:
        print(f"OKX 请求失败：{exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
