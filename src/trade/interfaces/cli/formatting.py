"""Shared CLI helpers: instrument resolution and error-code parsing."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

AUTH_HINTS = {
    "50101": "该 Key 不属于当前环境，请确认 Key 与 base_url 一致。",
    "50102": "API Key 无效或已被删除。",
    "50105": "passphrase 与这个 Key 不匹配（Key 本身存在）。",
    "50111": "API Key 格式无效。",
    "50113": "签名错误，通常是 secret_key 不对。",
}


def infer_instrument(data_root: str | Path, preferred: str | None = None) -> str:
    root = Path(data_root)
    if preferred and (root / "klines" / f"1m_{preferred}.jsonl").exists():
        return preferred
    candidates = sorted((root / "klines").glob("1m_*.jsonl")) if (root / "klines").exists() else []
    if preferred is None and len(candidates) == 1:
        return candidates[0].name.removeprefix("1m_").removesuffix(".jsonl")
    if preferred:
        raise FileNotFoundError(f"找不到标的 {preferred} 的 1m K 线文件")
    if len(candidates) > 1:
        raise ValueError("数据根目录包含多个标的，请通过 --inst-id 指定")
    raise FileNotFoundError(f"找不到 1m K 线文件：{root / 'klines'}")


def resolve_instrument(data_root: str | Path, requested: str | None, configured: str) -> str:
    preferred = requested
    configured_path = Path(data_root) / "klines" / f"1m_{configured}.jsonl"
    if preferred is None and configured_path.exists():
        preferred = configured
    return infer_instrument(data_root, preferred)


def error_code(message: str) -> str | None:
    match = re.search(r'"code"\s*:\s*"?(\d+)"?', message) or re.search(r"OKX error (\d+)", message)
    return match.group(1) if match else None


def make_emitter(log_path: str | None):
    """Return (emit, handle): print to stderr and optionally append to a file."""
    import sys

    handle = None
    if log_path:
        path = Path(log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open("a", encoding="utf-8", buffering=1)

    def emit(message: str) -> None:
        print(message, file=sys.stderr, flush=True)
        if handle is not None:
            stamp = datetime.now().astimezone().isoformat(timespec="seconds")
            handle.write(f"{stamp} {message}\n")
            handle.flush()

    return emit, handle
