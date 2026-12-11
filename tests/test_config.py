import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from trade.infrastructure.config import AppConfig, ConfigError


class ConfigurationTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        config = AppConfig()
        self.assertEqual(config.market.instruments, ("BTC-USDT-SWAP",))
        self.assertEqual(config.server.port, 8000)
        self.assertFalse(config.okx.configured)

    def test_environment_variables_do_not_override_the_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text('[market]\ninstruments = ["BTC-USDT-SWAP"]\n[server]\nport = 9000\n')
            with patch.dict(os.environ, {"TRADE_SERVER_PORT": "9100", "OKX_INST_ID": "eth-usdt-swap"}, clear=False):
                config = AppConfig.from_file(path, with_overrides=False)
            self.assertEqual(config.server.port, 9000)
            self.assertEqual(config.market.instruments, ("BTC-USDT-SWAP",))

    def test_invalid_values_are_rejected(self):
        with self.assertRaises(ConfigError):
            AppConfig.from_mapping({"trade": {"taker_fee_rate": 1.5}})
        with self.assertRaises(ConfigError):
            AppConfig.from_mapping({"market": {"candle_limit": 0}})
        with self.assertRaises(ConfigError):
            AppConfig.from_mapping({"strategy": {"risk_per_trade": 0}})

    def test_missing_explicit_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            AppConfig.from_file("/nonexistent/trade-config.toml")

    def test_redaction_hides_secrets(self):
        config = AppConfig.from_mapping({"okx": {"api_key": "a", "secret_key": "b", "passphrase": "c"}})
        payload = config.as_dict()
        self.assertEqual(payload["okx"]["api_key"], "***")
        self.assertEqual(payload["okx"]["passphrase"], "***")
        self.assertTrue(payload["okx"]["configured"])

    def test_require_credentials_lists_missing_fields(self):
        with self.assertRaises(ConfigError) as context:
            AppConfig().require_credentials()
        self.assertIn("api_key", str(context.exception))

    def test_documented_example_parses(self):
        example = Path("config/config.example.toml")
        if not example.exists():
            self.skipTest("example config not present")
        config = AppConfig.from_file(example)
        self.assertEqual(config.data.root, Path("data"))
        self.assertEqual(config.strategy.version, "v3")
