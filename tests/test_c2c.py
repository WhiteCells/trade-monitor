import contextlib
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from trade.infrastructure.c2c import C2CClient, C2CError
from trade.infrastructure.config import OkxConfig
from trade.interfaces.cli.commands.c2c import run
from trade.interfaces.cli.main import build_parser, main


def ad(identifier, side="sell", price="6.25", **overrides):
    return {
        "id": identifier, "side": side, "price": price, "availableAmount": "1000",
        "quoteMinAmountPerOrder": "100", "quoteMaxAmountPerOrder": "5000",
        "paymentMethods": ["aliPay"], "baseCurrency": "usdt", "quoteCurrency": "cny",
        "nickName": "测试商家", **overrides,
    }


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
    def __init__(self, value):
        self.value = value
        self.request = None

    def open(self, request, timeout):
        self.request = request
        return Response(self.value)


def client_for(data=None, *, payload=None):
    client = C2CClient(OkxConfig(proxy="", api_key="unused", secret_key="unused", passphrase="unused"))
    client._opener = Opener(payload if payload is not None else {"code": 0, "data": data})
    return client


class C2CClientTests(unittest.TestCase):
    def test_user_directions_and_best_prices_before_limit(self):
        client = client_for({
            "sell": [ad("ask-high", price="6.9"), ad("ask-low", price="6.8")],
            "buy": [ad("bid-low", "buy", "6.6"), ad("bid-high", "buy", "6.7")],
            "tagged": [ad("not-a-regular-quote", price="1")],
        })
        result = client.snapshot(limit=1)
        self.assertEqual(result["quotes"]["buy"][0]["ad_id"], "ask-low")
        self.assertEqual(result["quotes"]["sell"][0]["ad_id"], "bid-high")
        self.assertEqual(result["quotes"]["buy"][0]["merchant_side"], "sell")
        self.assertEqual(result["matched_counts"], {"buy": 2, "sell": 2})

    def test_filters_amount_limits_inventory_and_any_selected_payment(self):
        client = client_for({"sell": [
            ad("exact-min", quoteMinAmountPerOrder="1000"),
            ad("exact-max-and-stock", availableAmount="160", quoteMaxAmountPerOrder="1000",
               paymentMethods=["wxPay"]),
            ad("below-min", quoteMinAmountPerOrder="1000.01"),
            ad("above-max", quoteMaxAmountPerOrder="999.99"),
            ad("short-stock", availableAmount="159.99999999"),
            ad("wrong-payment", paymentMethods=["bank"]),
            ad("sold-out", availableAmount="0"),
        ]})
        result = client.snapshot(side="buy", amount=Decimal("1000"), payments=("aliPay", "wxPay"))
        self.assertEqual([row["ad_id"] for row in result["quotes"]["buy"]], ["exact-min", "exact-max-and-stock"])
        params = parse_qs(urlparse(client._opener.request.full_url).query)
        self.assertEqual(params["side"], ["sell"])
        self.assertEqual(params["quoteMinAmountPerOrder"], ["1000"])
        self.assertEqual(params["paymentMethod"], ["aliPay,wxPay"])
        self.assertFalse(any(key.lower().startswith("ok-access") for key in client._opener.request.headers))
        self.assertNotIn("X-simulated-trading", client._opener.request.headers)

    def test_sell_requests_maker_buy_quotes(self):
        client = client_for({"buy": [ad("bid", "buy")]})
        result = client.snapshot(side="sell")
        self.assertEqual(list(result["quotes"]), ["sell"])
        self.assertEqual(parse_qs(urlparse(client._opener.request.full_url).query)["side"], ["buy"])

    def test_empty_quotes_are_a_valid_snapshot(self):
        result = client_for({"buy": [], "sell": []}).snapshot()
        self.assertEqual(result["quotes"], {"buy": [], "sell": []})

    def test_api_errors_and_invalid_schemas_are_not_reported_as_empty_quotes(self):
        for payload in (
            {"code": 500, "msg": "rate limited"}, {}, {"code": 0, "data": []},
            {"code": 0, "data": {}}, {"code": 0, "data": {"sell": {}}},
        ):
            with self.subTest(payload=payload), self.assertRaises(C2CError):
                client_for(payload=payload).snapshot(side="buy")

    def test_malformed_quotes_fail_explicitly(self):
        for row in (
            ad("nan", price="NaN"), ad("inf", availableAmount="Infinity"),
            ad("negative", price="-1"), ad("bad-range", quoteMaxAmountPerOrder="1"),
            ad("wrong-direction", side="buy"), ad("wrong-currency", baseCurrency="btc"),
            ad("bad-payment", paymentMethods=None), ad("bad-price", price=None),
        ):
            with self.subTest(row=row), self.assertRaises(C2CError):
                client_for({"sell": [row]}).snapshot(side="buy")


class C2CCliTests(unittest.TestCase):
    def test_payment_aliases_and_invalid_arguments(self):
        args = build_parser().parse_args(["c2c", "--amount", "1000.01", "--payment", "支付宝,wechat,aliPay,bank"])
        self.assertEqual(args.amount, Decimal("1000.01"))
        self.assertEqual(args.payment, ("aliPay", "wxPay", "bank"))
        for option, value in (("--amount", "0"), ("--amount", "NaN"), ("--amount", "Infinity"),
                              ("--amount", "-1"), ("--interval", "0"), ("--interval", "nan"),
                              ("--limit", "0"), ("--payment", "all,bank"), ("--payment", "")):
            with self.subTest(option=option, value=value), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    build_parser().parse_args(["c2c", option, value])
                self.assertEqual(error.exception.code, 2)

    def test_once_appends_jsonl_and_cli_routes_to_c2c(self):
        snapshot = client_for({"buy": [], "sell": []}).snapshot()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "quotes" / "snapshots.jsonl"
            with patch("trade.infrastructure.c2c.C2CClient.snapshot", return_value=snapshot), contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(["c2c", "--once", "--json", "--output", str(output)]), 0)
                self.assertEqual(main(["c2c", "--once", "--json", "--output", str(output)]), 0)
            self.assertEqual([json.loads(line) for line in output.read_text().splitlines()], [snapshot, snapshot])
            self.assertEqual(len(stdout.getvalue().splitlines()), 2)

    def test_transient_failure_retries_without_writing_a_stale_snapshot(self):
        args = build_parser().parse_args(["c2c", "--json", "--interval", "2"])
        snapshot = client_for({"buy": [], "sell": []}).snapshot()
        with patch("trade.infrastructure.c2c.C2CClient.snapshot", side_effect=[C2CError("offline"), snapshot]), \
                patch("trade.interfaces.cli.commands.c2c.time.sleep", side_effect=[None, KeyboardInterrupt]) as sleep, \
                contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(run(args, OkxConfig(proxy="")), 0)
        self.assertEqual(len(stdout.getvalue().splitlines()), 1)
        self.assertIn("offline", stderr.getvalue())
        self.assertEqual(sleep.call_args_list[0].args, (2.0,))

    def test_once_failure_has_nonzero_exit_and_no_json_output(self):
        args = build_parser().parse_args(["c2c", "--once", "--json"])
        with patch("trade.infrastructure.c2c.C2CClient.snapshot", side_effect=C2CError("offline")), \
                contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run(args, OkxConfig(proxy="")), 1)
        self.assertEqual(stdout.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
