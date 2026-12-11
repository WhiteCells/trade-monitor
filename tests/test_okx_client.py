import json
import unittest
from io import BytesIO
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

from trade.infrastructure.config import OkxConfig
from trade.infrastructure.okx_client import OkxApiError, OkxClient


class Response:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.value).encode()


class Opener:
    def __init__(self):
        self.request = None

    def open(self, request, timeout):
        self.request = request
        return Response({"code": "0", "data": []})


class PayloadOpener:
    def __init__(self, value):
        self.value = value
        self.request = None

    def open(self, request, timeout):
        self.request = request
        return Response(self.value)


class ErrorOpener:
    def open(self, request, timeout):
        raise HTTPError(request.full_url, 401, "Unauthorized", {}, BytesIO(b'{"code":"50113","msg":"Invalid signature"}'))


class OkxClientTests(unittest.TestCase):
    def test_request_signs_authenticated_calls_without_demo_header(self):
        opener = Opener()
        client = OkxClient(OkxConfig(api_key="a", secret_key="b", passphrase="p", proxy=""))
        client._opener = opener
        client.request("GET", "/api/v5/account/balance", authenticated=True)
        self.assertNotIn("X-simulated-trading", opener.request.headers)
        self.assertIn("Ok-access-sign", opener.request.headers)

    def test_http_error_includes_response_body(self):
        client = OkxClient(OkxConfig(api_key="a", secret_key="b", passphrase="p", proxy=""))
        client._opener = ErrorOpener()
        with self.assertRaisesRegex(OkxApiError, '"code":"50113"'):
            client.request("GET", "/api/v5/account/balance", authenticated=True)

    def test_recent_trades_are_normalized_and_time_ordered(self):
        opener = PayloadOpener({"code": "0", "data": [
            {"instId": "ZEC-USDT-SWAP", "tradeId": "12", "px": "11.5", "sz": "2", "side": "buy", "ts": "2000"},
            {"instId": "ZEC-USDT-SWAP", "tradeId": "11", "px": "11", "sz": "3", "side": "sell", "ts": "1000"},
        ]})
        client = OkxClient(OkxConfig(proxy=""))
        client._opener = opener
        rows = client.recent_trades("ZEC-USDT-SWAP")
        self.assertEqual([row["trade_id"] for row in rows], ["11", "12"])
        self.assertEqual(rows[0]["size"], 3.0)
        self.assertIn("/api/v5/market/trades?", opener.request.full_url)

    def test_liquidation_query_uses_swap_family(self):
        opener = PayloadOpener({"code": "0", "data": []})
        client = OkxClient(OkxConfig(proxy=""))
        client._opener = opener
        client.liquidation_orders("ZEC-USDT-SWAP")
        self.assertIn("instFamily=ZEC-USDT", opener.request.full_url)

    def test_rate_limit_and_service_errors_are_retryable(self):
        for code in ("50011", "50013", "50004"):
            with self.subTest(code=code):
                client = OkxClient(OkxConfig(proxy=""))
                client._opener = PayloadOpener({"code": code, "msg": "try later"})
                with self.assertRaises(OkxApiError) as raised:
                    client.request("GET", "/api/v5/market/history-candles")
                self.assertTrue(raised.exception.retryable)

    def test_transport_errors_are_retryable_but_auth_errors_are_not(self):
        for error, retryable in (
            (HTTPError("https://www.okx.com", 429, "Too many requests", {}, BytesIO(b"")), True),
            (HTTPError("https://www.okx.com", 503, "Unavailable", {}, BytesIO(b"")), True),
            (HTTPError("https://www.okx.com", 401, "Unauthorized", {}, BytesIO(b"")), False),
            (URLError("connection reset"), True),
            (TimeoutError("timed out"), True),
        ):
            with self.subTest(error=error):
                client = OkxClient(OkxConfig(proxy=""))
                client._opener = Mock()
                client._opener.open.side_effect = error
                with self.assertRaises(OkxApiError) as raised:
                    client.request("GET", "/api/v5/market/history-candles")
                self.assertEqual(raised.exception.retryable, retryable)


if __name__ == "__main__":
    unittest.main()
