"""Market data, collection and data-maintenance commands."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from trade.application.services.collector import MarketCollector
from trade.application.services.data_health import inspect_instrument
from trade.application.services.features import FeatureCollector
from trade.infrastructure.config import AppConfig
from trade.infrastructure.history import HistoryDownloader
from trade.infrastructure.okx_client import OkxClient
from trade.infrastructure.storage import compact_kline_file
from trade.interfaces.cli.common import bars_arg, instruments_arg
from trade.interfaces.cli.formatting import resolve_instrument


def candles(args, config: AppConfig) -> int:
    client = OkxClient(config.okx)
    bar = args.bar or config.market.bars[0]
    limit = args.limit or config.market.candle_limit
    print(json.dumps(client.candles(config.market.instruments[0], bar, limit), ensure_ascii=False, indent=2))
    return 0


def order_book(args, config: AppConfig) -> int:
    client = OkxClient(config.okx)
    print(json.dumps(client.order_book(config.market.instruments[0]),
                     ensure_ascii=False, indent=2))
    return 0


def orders(args, config: AppConfig) -> int:
    config.require_credentials()
    client = OkxClient(config.okx)
    print(json.dumps(client.pending_orders(inst_id=config.market.instruments[0]),
                     ensure_ascii=False, indent=2))
    return 0


def collect_once(args, config: AppConfig) -> int:
    client = OkxClient(config.okx)
    print(json.dumps(MarketCollector(client, config).collect_once(), ensure_ascii=False, indent=2))
    return 0


def collect(args, config: AppConfig) -> int:
    client = OkxClient(config.okx)
    try:
        MarketCollector(client, config).run_forever()
    except KeyboardInterrupt:
        return 0
    return 0


def collect_features(args, config: AppConfig) -> int:
    client = OkxClient(config.okx)
    instruments = instruments_arg(args.instruments, config.instrument_universe())
    bars = bars_arg(args.bars, tuple(config.market.bars))
    interval = args.interval or config.data.interval_seconds
    collector = FeatureCollector(client, str(config.data.root), instruments, bars,
                                 interval=interval, limit=config.market.candle_limit)
    if args.once:
        result = collector.run_once()
        payload = {"result": result, "status": collector.status()}
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else
              f"本轮处理 {result['processed']} 个(标的,周期)，新增 {result['written']} 根K线，"
              f"错误 {len(result['errors'])} 个。\n"
              f"{json.dumps(collector.status(), ensure_ascii=False, indent=2)}")
        return 0 if not result["errors"] else 1
    print(f"采集 {len(instruments)} 个标的 × {len(bars)} 个周期，每 {interval:g}s 一轮。", file=sys.stderr)
    try:
        collector.run_forever()
    except KeyboardInterrupt:
        return 0
    return 0


def download_history(args, config: AppConfig) -> int:
    bars = bars_arg(args.bars, tuple(config.market.bars))
    client = OkxClient(config.okx)
    downloader = HistoryDownloader(client, args.output)
    manifest = downloader.download(
        args.inst_id or config.market.instruments[0],
        bars,
        days=args.days,
        max_trades=args.max_trades,
        end_ms=args.end,
        progress=lambda message: print(f"正在下载：{message}", file=sys.stderr, flush=True),
        include_aux=not args.klines_only,
    )
    print(json.dumps({
        "output": str(downloader.root),
        "inst_id": manifest["inst_id"],
        "requested_start": manifest["requested_start"],
        "requested_end": manifest["requested_end"],
        "api_page_requests": manifest["api_page_requests"],
        "api_retries": manifest["api_retries"],
        "files": manifest["files"],
        "warnings": manifest["warnings"],
        "errors": manifest["errors"],
    }, ensure_ascii=False, indent=2))
    return 1 if manifest["errors"] else 0


def data_health(args, config: AppConfig) -> int:
    data_root = args.data_root or config.data.root
    bars = bars_arg(args.bars, tuple(config.market.bars))
    try:
        inst_id = resolve_instrument(data_root, args.inst_id, config.market.instruments[0])
        report = inspect_instrument(data_root, inst_id, bars)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"数据目录：{report['root']}  标的：{report['instrument']}  "
              f"健康：{'是' if report['healthy'] else '否'}")
        for bar, row in report["bars"].items():
            if row["candles"]:
                print(f"{bar:>3}  {row['candles']:>6} 根  最新收盘 {row['last_closed']}  "
                      f"价格 {row['last_close']}  缺口 {row['gaps']}  "
                      f"K线延迟 {row['candle_age_seconds']:.0f}s  快照延迟 "
                      f"{row['live_age_seconds'] if row['live_age_seconds'] is not None else 'n/a'}s")
            else:
                print(f"{bar:>3}  无数据")
            for issue in row["issues"]:
                print(f"      ! {issue}")
        for error in report["recent_errors"]:
            print(f"  最近错误 {error.get('time')} {error.get('source')}: {error.get('error')}")
    return 0 if report["healthy"] else 1


def compact_data(args, config: AppConfig) -> int:
    total_saved = 0
    for root in args.root:
        folder = Path(root) / "klines"
        if not folder.exists():
            print(f"跳过 {root}：没有 klines/", file=sys.stderr)
            continue
        for path in sorted(folder.glob("*.jsonl")):
            result = compact_kline_file(path, dry_run=args.dry_run)
            total_saved += result["before_bytes"] - result["after_bytes"]
            print(json.dumps(result, ensure_ascii=False))
    print(json.dumps({"saved_bytes": total_saved, "dry_run": args.dry_run}, ensure_ascii=False))
    return 0


def order(args, config: AppConfig) -> int:
    """Place the configured order. Live only, and only with --confirm."""
    payload = {
        "inst_id": config.market.instruments[0],
        "td_mode": config.trade.td_mode,
        "side": config.trade.side,
        "ord_type": config.trade.ord_type,
        "size": config.trade.size,
        "price": config.trade.price,
        "leverage": config.trade.leverage,
        "stop_loss_price": config.trade.stop_loss_price,
        "take_profit_price": config.trade.take_profit_price,
        "reduce_only": config.trade.reduce_only,
    }
    if not args.confirm:
        print(json.dumps({"dry_run": True, "order": payload}, ensure_ascii=False, indent=2))
        print("未发送订单。确认参数后加 --confirm 才会提交到 OKX 实盘。", file=sys.stderr)
        return 0
    config.require_credentials()
    client = OkxClient(config.okx)
    print(json.dumps(client.order_from_config(config.market.instruments[0], config.trade),
                     ensure_ascii=False, indent=2))
    return 0
