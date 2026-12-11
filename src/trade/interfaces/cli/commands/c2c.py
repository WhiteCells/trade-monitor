"""C2C quote command: argument parsing, retries and terminal rendering."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

from trade.infrastructure.c2c import C2CClient, C2CError
from trade.infrastructure.config import AppConfig, OkxConfig
from trade.infrastructure.storage import utc_now

_PAYMENT_ALIASES = {
    "alipay": "aliPay", "支付宝": "aliPay",
    "wechat": "wxPay", "wechatpay": "wxPay", "wxpay": "wxPay", "微信": "wxPay",
    "bank": "bank", "银行卡": "bank", "银行转账": "bank",
}
_PAYMENT_LABELS = {"aliPay": "支付宝", "wxPay": "微信", "bank": "银行卡"}


def payment_methods(value: str) -> tuple[str, ...]:
    """Accept comma-separated aliases, or an exact payment code for other fiats."""
    values = [item.strip() for item in value.split(",")]
    if not all(values):
        raise argparse.ArgumentTypeError("支付方式不能为空")
    if any(item.lower() == "all" for item in values):
        if len(values) != 1:
            raise argparse.ArgumentTypeError("all 不能和其他支付方式组合")
        return ()
    return tuple(dict.fromkeys(_PAYMENT_ALIASES.get(item.lower(), item) for item in values))


def positive_amount(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("金额必须是正数") from None
    if not amount.is_finite() or amount <= 0:
        raise argparse.ArgumentTypeError("金额必须是有限正数")
    return amount


def _interval(value: str) -> float:
    try:
        interval = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("刷新间隔必须是秒数") from None
    if not math.isfinite(interval) or interval < 1:
        raise argparse.ArgumentTypeError("刷新间隔必须至少为 1 秒")
    return interval


def _limit(value: str) -> int:
    try:
        limit = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("条数必须是正整数") from None
    if limit <= 0:
        raise argparse.ArgumentTypeError("条数必须是正整数")
    return limit


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--base", default="USDT", help="数字货币，默认 USDT")
    parser.add_argument("--quote", default="CNY", help="法币，默认 CNY")
    parser.add_argument("--side", choices=("buy", "sell", "both"), default="both",
                        help="你的交易方向：buy 买币、sell 卖币、both 双向（默认）")
    parser.add_argument("--amount", type=positive_amount, help="单笔法币金额，例如 1000 表示 1000 CNY")
    parser.add_argument("--payment", type=payment_methods, default=(),
                        help="all（默认）、alipay、wechat、bank；多个用逗号分隔，匹配任意一种")
    parser.add_argument("--interval", type=_interval, default=5.0, help="刷新间隔，默认 5 秒，至少 1 秒")
    parser.add_argument("--limit", type=_limit, default=10, help="每个方向最多展示/保存的报价条数，默认 10")
    parser.add_argument("--once", action="store_true", help="只查询一次")
    parser.add_argument("--json", action="store_true", help="每次快照输出一行 JSON，便于管道处理")
    parser.add_argument("--output", type=Path, help="同时追加快照到 JSONL 文件")
    parser.add_argument("--proxy", default=None, help="覆盖 OKX_PROXY/配置中的代理；传空字符串表示直连")


def print_snapshot(snapshot: dict) -> None:
    base, quote = snapshot["base_currency"], snapshot["quote_currency"]
    amount = snapshot["amount"]
    print(f"\n[{snapshot['collected_at']}] {base}/{quote}  金额：{amount or '不限'} {quote}")
    for side, rows in snapshot["quotes"].items():
        action = "买入" if side == "buy" else "卖出"
        print(f"你{action} {base}，匹配 {snapshot['matched_counts'][side]} 条，展示 {len(rows)} 条")
        if not rows:
            print("  暂无符合金额、支付方式和剩余数量的报价")
            continue
        print(f"  价格({quote}) | 可用数量({base}) | 单笔限额({quote}) | 支付方式 | 商家")
        for row in rows:
            methods = ",".join(_PAYMENT_LABELS.get(item, item) for item in row["payment_methods"])
            print(f"  {row['price']} | {row['available_amount']} | {row['min_amount']}–{row['max_amount']}"
                  f" | {methods} | {row['merchant']}")
    sys.stdout.flush()


def command(args: argparse.Namespace, config: AppConfig) -> int:
    """CLI handler: adapt the application config to the C2C client config."""
    return run(args, config.okx)


def run(args: argparse.Namespace, config: OkxConfig) -> int:
    if args.proxy is not None:
        config = replace(config, proxy=args.proxy)
    client = C2CClient(config)
    failures = 0
    try:
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
        while True:
            started = time.monotonic()
            try:
                snapshot = client.snapshot(base=args.base, quote=args.quote, side=args.side,
                                           amount=args.amount, payments=args.payment, limit=args.limit)
            except C2CError as exc:
                failures += 1
                delay = max(args.interval, min(60.0, args.interval * 2 ** min(failures - 1, 6)))
                suffix = "" if args.once else f"；{delay:g} 秒后重试"
                print(f"[{utc_now()}] {exc}{suffix}", file=sys.stderr, flush=True)
                if args.once:
                    return 1
                time.sleep(delay)
                continue
            failures = 0
            line = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
            if args.output:
                with args.output.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            if args.json:
                print(line, flush=True)
            else:
                print_snapshot(snapshot)
            if args.once:
                return 0
            # Never send catch-up bursts after a slow request.
            time.sleep(max(1.0, args.interval - (time.monotonic() - started)))
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        print(f"C2C 输出失败：{exc}", file=sys.stderr)
        return 1
