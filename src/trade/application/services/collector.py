"""One-second market-data and indicator collector.

The collector is deliberately boring: it fetches public endpoints, stores one
line per closed candle, keeps a small live snapshot for the forming candle and
keeps running when a single endpoint fails. A failure is recorded under
collection_errors/ instead of stopping the loop.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from trade.domain.indicators import calculate_snapshot
from trade.infrastructure.config import AppConfig
from trade.infrastructure.okx_client import OkxApiError, OkxClient
from trade.infrastructure.storage import JsonlStore, utc_now


class MarketCollector:
    def __init__(self, client: OkxClient, config: AppConfig, *, sleep: Callable[[float], None] = time.sleep):
        self.client = client
        self.config = config
        self.store = JsonlStore(config.data.root)
        self._sleep = sleep
        self._last_analytics_at = 0.0
        self.consecutive_failures = 0
        self.last_error: str | None = None

    def collect_once(self) -> dict[str, Any]:
        """Collect one round. Individual endpoints may fail without aborting."""
        collected: dict[str, Any] = {}
        inst_id = self.config.market.instruments[0]
        stamp = utc_now()
        for bar in self.config.market.bars:
            candles = self._fetch("candles_" + bar, lambda bar=bar: self.client.candles(
                inst_id, bar, self.config.market.candle_limit))
            if not candles:
                continue
            self.store.write_live_candles(bar, inst_id, candles, stamp)
            self.store.append_candles(bar, inst_id, candles)
            closed = [row for row in candles if int(row.get("confirm", 1)) == 1]
            if not closed:
                continue
            snapshot = calculate_snapshot(closed)
            collected[bar] = snapshot
            for indicator, values in snapshot.items():
                self.store.append_indicator(indicator, bar, inst_id,
                                            {"time": stamp, "inst_id": inst_id,
                                             "bar": bar, "value": values})

        book = self._fetch("order_book_" + inst_id,
                           lambda: self.client.order_book(inst_id, 20))
        if book:
            self.store.append("order_book", inst_id, {"time": stamp, "data": book})
        collected["market_data"] = {"trade_flow": self._collect_trade_flow(inst_id)}

        analytics_interval = 10.0
        now = time.monotonic()
        if now - self._last_analytics_at >= analytics_interval:
            collected["market_data"].update(self._collect_derivatives(inst_id))
            self._last_analytics_at = now
        return collected

    def _fetch(self, name: str, fetch: Callable[[], Any]) -> Any:
        """Fetch one endpoint, recording and swallowing recoverable failures."""
        try:
            return fetch()
        except (OkxApiError, OSError, ValueError) as exc:
            self.last_error = f"{name}: {exc}"
            self.store.append("collection_errors", name, {"time": utc_now(), "error": str(exc)})
            return None

    def _collect_trade_flow(self, inst_id: str) -> dict[str, Any]:
        stamp = utc_now()
        trades = self._fetch("trades_" + inst_id, lambda: self.client.recent_trades(inst_id))
        if trades is not None:
            return self._save_trade_flow(inst_id, trades, stamp)
        return {}

    def _collect_derivatives(self, inst_id: str) -> dict[str, Any]:
        stamp = utc_now()
        result: dict[str, Any] = {}
        if not inst_id.endswith("-SWAP"):
            return result

        endpoints = (
            ("open_interest", lambda: self.client.open_interest(inst_id)),
            ("funding_rate", lambda: self.client.funding_rate(inst_id)),
            ("mark_price", lambda: self.client.mark_price(inst_id)),
            ("liquidations", lambda: self.client.liquidation_orders(inst_id)),
        )
        for name, fetch in endpoints:
            data = self._fetch(name + "_" + inst_id, fetch)
            if data is None:
                continue
            record = {"time": stamp, "inst_id": inst_id, "value": data}
            self.store.append("derivatives/" + name, inst_id, record)
            result[name] = data

        index_inst_id = inst_id[:-5]
        index = self._fetch("index_ticker_" + index_inst_id,
                            lambda: self.client.index_ticker(index_inst_id))
        mark = result.get("mark_price")
        if index is not None:
            self.store.append("derivatives/index_ticker", inst_id,
                              {"time": stamp, "inst_id": index_inst_id, "value": index})
            try:
                mark_value, index_value = float(mark["markPx"]), float(index["idxPx"])
                basis = {
                    "mark_price": mark_value,
                    "index_price": index_value,
                    "basis": mark_value - index_value,
                    "basis_pct": (mark_value / index_value - 1.0) * 100.0 if index_value else None,
                }
                self.store.append("derivatives/basis", inst_id,
                                  {"time": stamp, "inst_id": inst_id, "value": basis})
                result["basis"] = basis
            except (KeyError, TypeError, ValueError):
                pass
        return result

    def _save_trade_flow(self, inst_id: str, trades: list[dict[str, Any]], stamp: str) -> dict[str, Any]:
        state = self.store.load_state("trade_flow", inst_id)
        seen = set(str(value) for value in state.get("seen_trade_ids", []))
        new_trades = [trade for trade in trades if trade["trade_id"] not in seen]
        cvd = float(state.get("cvd", 0.0))
        buy_volume = float(state.get("buy_volume", 0.0))
        sell_volume = float(state.get("sell_volume", 0.0))
        new_buy = new_sell = 0.0
        for trade in new_trades:
            if trade["side"] == "buy":
                new_buy += trade["size"]
            elif trade["side"] == "sell":
                new_sell += trade["size"]
        cvd += new_buy - new_sell
        buy_volume += new_buy
        sell_volume += new_sell
        recent_ids = [trade["trade_id"] for trade in trades]
        known_ids = list(dict.fromkeys([*state.get("seen_trade_ids", []), *recent_ids]))[-2000:]
        self.store.save_state("trade_flow", inst_id, {
            "seen_trade_ids": known_ids, "cvd": cvd,
            "buy_volume": buy_volume, "sell_volume": sell_volume,
        })
        if new_trades:
            self.store.append("order_flow/trades", inst_id,
                              {"time": stamp, "data": new_trades})
        snapshot = {
            "new_buy_volume": new_buy,
            "new_sell_volume": new_sell,
            "delta": new_buy - new_sell,
            "cvd_cumulative": cvd,
            "cumulative_buy_volume": buy_volume,
            "cumulative_sell_volume": sell_volume,
            "cvd_scope": "since_state_reset",
            "new_trade_count": len(new_trades),
            "tracked_trade_count": len(known_ids),
            "initial_snapshot_bootstrap": not bool(state),
        }
        self.store.append_indicator("trade_flow", "trades", inst_id,
                                    {"time": stamp, "inst_id": inst_id, "bar": "trades", "value": snapshot})
        return snapshot

    def run_forever(self) -> None:
        """Poll on a monotonic schedule, surviving transient API and disk errors."""
        interval = max(0.1, self.config.data.interval_seconds)
        next_run = time.monotonic()
        while True:
            try:
                self.collect_once()
                self.consecutive_failures = 0
                self.last_error = None
            except KeyboardInterrupt:
                raise
            except Exception as exc:  # noqa: BLE001 - the loop must not die on one bad poll
                self.consecutive_failures += 1
                self.last_error = str(exc)
                self._record_failure(exc)
                backoff = min(30.0, interval * 2 ** min(self.consecutive_failures, 5))
                self._sleep(min(backoff, max(interval, 1.0)))
            next_run += interval
            self._sleep(max(0.0, next_run - time.monotonic()))

    def _record_failure(self, exc: Exception) -> None:
        try:
            self.store.append("collection_errors", "collector_loop",
                              {"time": utc_now(), "error": f"{type(exc).__name__}: {exc}",
                               "consecutive_failures": self.consecutive_failures})
        except OSError:
            pass