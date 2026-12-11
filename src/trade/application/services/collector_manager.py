"""Own the feature-collection thread used by the HTTP service.

The collector can be reconfigured at runtime (instruments, timeframes, poll
interval) from the admin page without restarting the container: the running
collector instance is swapped under a lock and the old one is stopped cleanly.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from threading import Event, Lock, Thread
from typing import Any

from trade.application.services.features import FeatureCollector
from trade.infrastructure.config import AppConfig
from trade.infrastructure.okx_client import OkxClient


class CollectorManager:
    """Start, stop and hot-reload one FeatureCollector off the request path."""

    def __init__(self, config: AppConfig, *, client: OkxClient | None = None,
                 enabled: bool = True, sleep: Callable[[float], None] = time.sleep):
        self.config = config
        self.enabled = enabled
        self._client = client or OkxClient(config.okx)
        self._sleep = sleep
        self._lock = Lock()
        self._stop = Event()
        self._thread: Thread | None = None
        self._collector = self._build(config)
        self.generation = 1
        self.last_reload_at: str | None = None

    def _build(self, config: AppConfig) -> FeatureCollector:
        return FeatureCollector(
            self._client,
            config.data.root,
            config.instrument_universe(),
            config.market.bars,
            interval=config.data.interval_seconds,
            limit=config.market.candle_limit,
        )

    # ------------------------------------------------------------- lifecycle
    def start(self) -> CollectorManager:
        if not self.enabled:
            return self
        with self._lock:
            if self._thread and self._thread.is_alive():
                return self
            self._stop.clear()
            self._thread = Thread(target=self._run, name="feature-collector", daemon=True)
            self._thread.start()
        return self

    def _run(self) -> None:
        # Wake exactly when the next timeframe falls due, capped at one loop tick
        # so hot-reloads and stop requests are picked up promptly. Sleeping a
        # fixed tick *after* every cycle would make the cadence "cycle time +
        # interval" (2.4s instead of the configured 1s), and waking a tick after
        # the *start* of a cycle still lands just before the fetch becomes due,
        # which wastes every other cycle.
        while not self._stop.is_set():
            with self._lock:
                collector = self._collector
            try:
                collector.run_once()
            except Exception as exc:  # noqa: BLE001 - collection must survive bad cycles
                collector.last_error = f"{type(exc).__name__}: {exc}"
                collector.consecutive_failures += 1
            # Wake exactly when the next key falls due. Capping the wait at the
            # loop tick used to cut the sleep short, so a key that became due
            # *during* the previous cycle was only picked up one cycle later
            # (1.0s -> 1.5s in the dashboard). 5s is just a hot-reload guard.
            wait = min(5.0, collector.next_due_in() + 0.02)
            self._stop.wait(max(0.02, wait))

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=max(1.0, self._collector.loop_tick + 1.0))

    # ---------------------------------------------------------------- reload
    def apply(self, config: AppConfig) -> dict[str, Any]:
        """Swap in a collector built from a new configuration.

        The current cycle finishes on the old instance, then the loop picks up
        the new one. The latest snapshots carry over so the dashboard keeps
        showing data while new timeframes warm up.
        """
        with self._lock:
            previous = self._collector
            replacement = self._build(config)
            replacement._latest.update(previous._latest)
            self._collector = replacement
            self.config = config
            self.generation += 1
            self.last_reload_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            return {
                "generation": self.generation,
                "instruments": list(replacement.instruments),
                "bars": list(replacement.bars),
                "interval_seconds": replacement.interval,
            }

    # -----------------------------------------------------------------状态
    @property
    def collector(self) -> FeatureCollector:
        with self._lock:
            return self._collector

    def status(self) -> dict[str, Any]:
        status = self.collector.status()
        status["running"] = bool(self._thread and self._thread.is_alive())
        status["enabled"] = self.enabled
        status["generation"] = self.generation
        status["last_reload_at"] = self.last_reload_at
        status["instruments_list"] = list(self.collector.instruments)
        status["interval_seconds"] = self.collector.interval
        status["bars_list"] = list(self.collector.bars)
        # Per-timeframe poll schedule so the admin page can explain refresh cadence.
        # Effective cadence per timeframe: the operator interval wins unless the
        # candle itself needs longer than that to change.
        status["schedule"] = {bar: self.collector.poll_interval(bar) for bar in self.collector.bars}
        return status

    def latest_rows(self) -> list[dict[str, Any]]:
        return self.collector.latest_rows()
