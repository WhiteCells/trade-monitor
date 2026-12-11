import tempfile
import unittest
from pathlib import Path

from trade.infrastructure.config import AppConfig
from trade.interfaces.cli.main import AUTH_HINTS, _error_code, _make_emitter


class ErrorCodeTests(unittest.TestCase):
    def test_extracts_json_code(self):
        message = 'request failed: HTTP 401 {"msg":"bad","code":"50105"}'
        self.assertEqual(_error_code(message), "50105")

    def test_extracts_okx_error_prefix(self):
        self.assertEqual(_error_code("OKX error 50101: APIKey does not match environment"), "50101")

    def test_returns_none_when_absent(self):
        self.assertIsNone(_error_code("connection reset by peer"))


class HintTests(unittest.TestCase):
    def test_known_codes_have_actionable_hints(self):
        for code in ("50101", "50102", "50105", "50111", "50113"):
            self.assertIn(code, AUTH_HINTS)
            self.assertTrue(AUTH_HINTS[code].strip())


class ConfigDefaultsTests(unittest.TestCase):
    def test_defaults_work_without_a_file(self):
        config = AppConfig.from_file(None, with_overrides=False)
        self.assertEqual(config.market.instruments, ("BTC-USDT-SWAP",))
        self.assertFalse(config.okx.configured)

    def test_invalid_port_is_rejected(self):
        with self.assertRaises(ValueError):
            AppConfig.from_mapping({"server": {"port": 70000}})


class EmitterTests(unittest.TestCase):
    def test_writes_timestamped_lines_to_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "logs" / "trade.log"
            emit, handle = _make_emitter(str(path))
            emit("第一行")
            emit("second")
            handle.close()
            lines = path.read_text().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[0].endswith("第一行"))
            stamp = lines[0].split()[0]
            self.assertIn("T", stamp)
            self.assertTrue(stamp.endswith("Z") or "+" in stamp or "-" in stamp[10:])
            self.assertTrue(lines[1].endswith("second"))

    def test_appends_across_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trade.log"
            emit, handle = _make_emitter(str(path))
            emit("run1")
            handle.close()
            emit, handle = _make_emitter(str(path))
            emit("run2")
            handle.close()
            self.assertIn("run1", path.read_text())
            self.assertIn("run2", path.read_text())

    def test_without_path_only_prints(self):
        emit, handle = _make_emitter(None)
        self.assertIsNone(handle)
        emit("no file")


if __name__ == "__main__":
    unittest.main()
