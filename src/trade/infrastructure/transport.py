"""HTTP opener with connection health checks and proxy fallback.

Docker builds do not always expose the host proxy at a stable address: the
bridge gateway changes when networks are recreated, and a pinned proxy can
start refusing connections after a restart. The opener therefore:

* reuses one opener (and its pooled connections) for speed;
* probes the configured proxy once per cooldown and falls back to a direct
  connection (and back) when it stops answering, logging every switch.
"""

from __future__ import annotations

import logging
import socket
import time
from collections.abc import Iterable
from threading import Lock
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

logger = logging.getLogger("trade.transport")

_DIRECT_WORDS = {"none", "direct", "off"}


def candidate_gateways(explicit: Iterable[str] = ()) -> list[str]:
    """Host addresses worth trying when a proxy is configured but unreachable."""
    hosts: list[str] = [item for item in explicit if item]
    hosts.extend(["host.docker.internal", "172.17.0.1"])
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # reserved TEST-NET address, sends nothing
            hosts.append(probe.getsockname()[0])
    except OSError:
        pass
    return list(dict.fromkeys(hosts))


def port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class Transport:
    """Open URLs with proxy health tracking, shared by all REST clients."""

    def __init__(self, proxy: str = "", *, probe_interval: float = 15.0,
                 alternative_hosts: Iterable[str] = (),
                 clock=time.monotonic, timeout: float = 1.0):
        self.proxy = (proxy or "").strip()
        self.probe_interval = probe_interval
        self._clock = clock
        self._timeout = timeout
        self._lock = Lock()
        self._checked_at = -probe_interval
        self._alternatives = list(alternative_hosts)
        self._direct = build_opener(ProxyHandler({}))
        # Empty configuration keeps urllib's default discovery (HTTP_PROXY /
        # HTTPS_PROXY from the environment); that is the pre-existing contract.
        self._discovery = build_opener()
        self._openers: dict[str, object] = {}
        self.switches = 0
        self.last_switch_reason: str | None = None
        self._current = self.proxy
        if self.proxy and self.proxy.lower() not in _DIRECT_WORDS:
            self._current = self._resolve(self.proxy)

    @property
    def using_proxy(self) -> bool:
        return bool(self._current) and self._current.lower() not in _DIRECT_WORDS

    @property
    def current_proxy(self) -> str:
        """The route in use: a proxy URL, "" (discovery) or a direct word."""
        return self._current

    def _resolve(self, proxy: str) -> str:
        """Return a reachable proxy URL, or "" for a direct connection."""
        parts = urlsplit(proxy)
        host, port = parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)
        if not host:
            return proxy
        if port_open(host, port, self._timeout):
            return proxy
        for alternative in candidate_gateways(self._alternatives):
            if not port_open(alternative, port, 0.5):
                continue
            swapped = parts._replace(netloc=f"{alternative}:{port}").geturl()
            self._record(f"proxy {host}:{port} unreachable; using {alternative}:{port}")
            return swapped
        self._record(f"proxy {host}:{port} unreachable; using a direct connection")
        return ""

    def _record(self, reason: str) -> None:
        if reason != self.last_switch_reason:
            self.switches += 1
            self.last_switch_reason = reason
            logger.warning("transport: %s", reason)

    def opener(self):
        """Return the opener for the current route, re-checking periodically."""
        with self._lock:
            if self.proxy and self.proxy.lower() not in _DIRECT_WORDS:
                now = self._clock()
                if now - self._checked_at >= self.probe_interval:
                    self._checked_at = now
                    resolved = self._resolve(self.proxy)
                    if resolved != self._current:
                        self._current = resolved
            return self._opener_for(self._current)

    def _opener_for(self, proxy: str):
        if not proxy:
            return self._discovery
        if proxy.lower() in _DIRECT_WORDS:
            return self._direct
        opener = self._openers.get(proxy)
        if opener is None:
            opener = build_opener(ProxyHandler({"http": proxy, "https": proxy}))
            self._openers[proxy] = opener
        return opener

    def mark_failure(self) -> None:
        """Force a re-check on the next request after a connection error."""
        with self._lock:
            self._checked_at = -self.probe_interval
