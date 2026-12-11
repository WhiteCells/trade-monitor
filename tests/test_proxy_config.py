import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import ProxyHandler

from trade.infrastructure.config import AppConfig, OkxConfig
from trade.infrastructure.okx_client import OkxClient
from trade.infrastructure.transport import Transport, candidate_gateways


class ProxyDefaultTests(unittest.TestCase):
    def test_dataclass_has_no_default_proxy(self):
        self.assertEqual(OkxConfig().proxy, "")

    def test_config_without_proxy_is_direct(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text("[okx]\napi_key = \"k\"\n")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("OKX_PROXY", None)
                config = AppConfig.from_file(path)
            self.assertEqual(config.okx.proxy, "")

    def test_explicit_proxy_in_file_is_used(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text('[okx]\nproxy = "http://127.0.0.1:7890"\n')
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("OKX_PROXY", None)
                config = AppConfig.from_file(path)
            self.assertEqual(config.okx.proxy, "http://127.0.0.1:7890")


def _proxies(opener) -> dict:
    handlers = [handler for handler in opener.handlers if isinstance(handler, ProxyHandler)]
    return handlers[0].proxies if handlers else {}


class TransportTests(unittest.TestCase):
    def test_empty_proxy_leaves_environment_in_charge(self):
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://env-proxy:1234"}, clear=True):
            transport = Transport("")
            opener = transport.opener()
        self.assertEqual(_proxies(opener).get("https"), "http://env-proxy:1234")

    def test_whitespace_proxy_behaves_like_empty(self):
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://env-proxy:1234"}, clear=True):
            opener = Transport("   ").opener()
        self.assertEqual(_proxies(opener).get("https"), "http://env-proxy:1234")

    def test_explicit_none_forces_direct(self):
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://env-proxy:1234"}, clear=True):
            opener = Transport("none").opener()
        self.assertEqual(_proxies(opener), {})

    def test_reachable_proxy_is_used(self):
        with patch("trade.infrastructure.transport.port_open", return_value=True):
            transport = Transport("http://127.0.0.1:7890")
            self.assertTrue(transport.using_proxy)
            self.assertEqual(transport.current_proxy, "http://127.0.0.1:7890")
            opener = transport.opener()
        self.assertEqual(_proxies(opener), {"http": "http://127.0.0.1:7890",
                                            "https": "http://127.0.0.1:7890"})

    def test_unreachable_proxy_falls_back_to_an_alternative_host(self):
        def fake_open(host, port, timeout=1.0):
            return host == "172.17.0.1"

        with patch("trade.infrastructure.transport.port_open", side_effect=fake_open):
            transport = Transport("http://172.23.0.1:7890")
        self.assertEqual(transport.current_proxy, "http://172.17.0.1:7890")
        self.assertEqual(transport.switches, 1)
        self.assertIn("172.17.0.1", transport.last_switch_reason or "")

    def test_unreachable_proxy_without_alternatives_goes_direct(self):
        with patch("trade.infrastructure.transport.port_open", return_value=False), \
                patch.dict(os.environ, {}, clear=True):
            transport = Transport("http://10.0.0.9:7890")
            self.assertFalse(transport.using_proxy)
            self.assertEqual(_proxies(transport.opener()), {})

    def test_failure_forces_a_recheck(self):
        calls = {"n": 0}

        def fake_open(host, port, timeout=1.0):
            calls["n"] += 1
            return calls["n"] > 1

        with patch("trade.infrastructure.transport.port_open", side_effect=fake_open), \
                patch("trade.infrastructure.transport.candidate_gateways", return_value=[]):
            transport = Transport("http://127.0.0.1:7890")
            self.assertFalse(transport.using_proxy)
            transport.mark_failure()
            transport.opener()
        self.assertTrue(transport.using_proxy)

    def test_gateway_candidates_are_unique(self):
        hosts = candidate_gateways(["host.docker.internal"])
        self.assertEqual(hosts[0], "host.docker.internal")
        self.assertEqual(len(hosts), len(set(hosts)))


class ClientOpenerTests(unittest.TestCase):
    def test_client_exposes_the_transport_opener(self):
        client = OkxClient(OkxConfig(proxy="none"))
        self.assertEqual(_proxies(client._opener), {})

    def test_opener_can_be_overridden(self):
        client = OkxClient(OkxConfig(proxy="none"))
        sentinel = object()
        client._opener = sentinel
        self.assertIs(client._opener, sentinel)


if __name__ == "__main__":
    unittest.main()
