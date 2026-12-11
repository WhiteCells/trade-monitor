import unittest

from trade.domain.indicators import adx, atr, calculate_snapshot, dmi, ema, macd, rsi, sma, volume_profile, vwap


def candles(values: list[float]) -> list[dict[str, float]]:
    return [{"open": value, "high": value + 1, "low": value - 1, "close": value, "volume": 10.0} for value in values]


class IndicatorTests(unittest.TestCase):
  def test_sma_and_ema_warm_up(self):
    self.assertEqual(sma([1.0, 2.0, 3.0], 2), [None, 1.5, 2.5])
    self.assertEqual(ema([1.0, 2.0, 3.0], 2)[1], 1.5)


  def test_macd_and_rsi_have_expected_shape(self):
    values = [float(i) for i in range(1, 50)]
    self.assertEqual(len(macd(values)["histogram"]), len(values))
    self.assertEqual(rsi(values)[-1], 100.0)


  def test_snapshot_contains_all_indicators(self):
    snapshot = calculate_snapshot(candles([float(i) for i in range(1, 40)]))
    self.assertEqual(set(snapshot), {"ma", "macd", "kdj", "volume", "rsi", "atr", "adx", "dmi", "vwap", "volume_profile"})

  def test_volatility_and_volume_analytics(self):
    rows = candles([float(i) for i in range(1, 40)])
    self.assertIsNotNone(atr(rows)[-1])
    self.assertIsNotNone(adx(rows)[-1])
    self.assertGreater(dmi(rows)["plus_di"][-1], 0)
    self.assertGreater(vwap(rows)["value"], 0)
    profile = volume_profile(rows)
    self.assertEqual(len(profile["bins"]), 24)
    self.assertIsNotNone(profile["poc"])

  def test_partial_turnover_does_not_drop_other_candles_from_vwap(self):
    rows = candles([100.0, 200.0])
    rows[0].update(volume_currency=1.0, volume_quote=100.0)
    self.assertAlmostEqual(vwap(rows)["value"], 150.0)
    self.assertEqual(vwap(rows)["method"], "typical_price_times_candle_volume_estimate")

  def test_volume_profile_uses_one_unit_when_quote_turnover_is_incomplete(self):
    rows = candles([100.0, 200.0])
    rows[0]["volume_quote"] = 1000.0
    result = volume_profile(rows)
    self.assertAlmostEqual(sum(row["volume"] for row in result["bins"]), 20.0)
    self.assertEqual(result["method"], "typical_price_volume_bucket_estimate")


if __name__ == "__main__":
    unittest.main()
