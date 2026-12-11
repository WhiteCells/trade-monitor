"""Read-only account diagnostics and explicit live-order submission."""

from __future__ import annotations

import json
import sys

from trade.application.services.account_service import (
    AccountNotConfigured,
    AccountService,
    AccountUnavailable,
)
from trade.infrastructure.config import AppConfig
from trade.infrastructure.okx_client import OkxApiError, OkxClient
from trade.interfaces.cli.formatting import AUTH_HINTS, error_code


def check_auth(args, config: AppConfig) -> int:
    """Probe the live account read-only and explain any failure."""
    try:
        config.require_credentials()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    client = OkxClient(config.okx)
    entry: dict = {"environment": "live", "ok": False}
    try:
        balance = client.account_balance()
        entry.update(ok=True, total_equity=balance.get("totalEq"))
    except (OkxApiError, OSError, ValueError) as exc:
        message = str(exc)
        code = error_code(message)
        entry.update(code=code, message=message,
                     hint=AUTH_HINTS.get(code or "", "凭据或网络异常。"))
    print(json.dumps(entry, ensure_ascii=False, indent=2))
    if entry["ok"]:
        print(f"live: 连通，账户权益 {entry['total_equity']} USDT", file=sys.stderr)
        return 0
    print(f"live: 失败 [{entry.get('code')}] {entry.get('hint')}", file=sys.stderr)
    return 1


def account(args, config: AppConfig) -> int:
    service = AccountService(config)
    try:
        if args.orders:
            payload = {"pending_orders": service.pending_orders()}
        else:
            payload = service.summary()
    except AccountNotConfigured as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except AccountUnavailable as exc:
        print(f"账户查询失败：{exc}", file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0
