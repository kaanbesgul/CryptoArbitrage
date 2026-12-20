import unittest

from arbitrage.triangular import best_leg, find_triangles, usd_prices

from .helpers import q

FEE = 0.001


def mispriced_exchange(eth_btc_ask=0.0506):
    return [
        q("x", "BTC", "USDT", 49_990, 50_000, volume=1e9),
        q("x", "ETH", "USDT", 2_600, 2_601, volume=1e8),
        q("x", "ETH", "BTC", 0.0505, eth_btc_ask, volume=100),  # 100 BTC ~ 5M USD
    ]


class FindTrianglesTest(unittest.TestCase):
    def test_finds_profitable_direction_with_real_sides_and_fees(self):
        cycles, checked = find_triangles(mispriced_exchange())
        self.assertEqual(checked, 2)  # one triangle, two directions
        best = cycles[0]
        self.assertEqual(best["route"], ["USDT", "BTC", "ETH", "USDT"])
        self.assertEqual([leg["side"] for leg in best["legs"]], ["buy", "buy", "sell"])
        self.assertEqual([leg["price"] for leg in best["legs"]], [50_000, 0.0506, 2_600])
        gross = 2_600 / (50_000 * 0.0506)
        self.assertAlmostEqual(best["gross_pct"], (gross - 1) * 100)
        self.assertAlmostEqual(best["net_pct"], (gross * (1 - FEE) ** 3 - 1) * 100)
        self.assertFalse(best["suspicious"])
        # The reverse cycle loses money and is ranked below.
        self.assertEqual(cycles[1]["route"], ["USDT", "ETH", "BTC", "USDT"])
        self.assertLess(cycles[1]["net_pct"], 0)

    def test_volume_of_btc_quoted_market_is_converted_to_usd(self):
        best = find_triangles(mispriced_exchange())[0][0]
        eth_btc = next(leg for leg in best["legs"] if leg["market"] == "ETH/BTC")
        self.assertAlmostEqual(eth_btc["volume_usd"], 100 * 49_995, delta=1)
        self.assertEqual(best["min_volume_usd"], eth_btc["volume_usd"])

    def test_thin_leg_removes_the_triangle(self):
        quotes = mispriced_exchange()
        quotes[2] = q("x", "ETH", "BTC", 0.0505, 0.0506, volume=0.5)  # ~25k USD
        cycles, checked = find_triangles(quotes, min_volume=50_000)
        self.assertEqual((cycles, checked), ([], 0))

    def test_flags_too_good_to_be_true(self):
        cycles, _ = find_triangles(mispriced_exchange(), suspicious_pct=2.0)
        self.assertTrue(cycles[0]["suspicious"])

    def test_keeps_top_n(self):
        cycles, _ = find_triangles(mispriced_exchange(), top=1)
        self.assertEqual(len(cycles), 1)

    def test_cycle_without_usdt_starts_at_btc(self):
        quotes = [
            q("x", "BNB", "BTC", 0.0099, 0.01, volume=1000),
            q("x", "SOL", "BTC", 0.0029, 0.003, volume=1000),
            q("x", "SOL", "BNB", 0.29, 0.3, volume=10_000),
            q("x", "BTC", "USDT", 50_000, 50_001, volume=1e9),
            q("x", "BNB", "USDT", 500, 501, volume=1e9),
        ]
        routes = [c["route"] for c in find_triangles(quotes, min_volume=0)[0]]
        self.assertIn(["BTC", "BNB", "SOL", "BTC"], routes)


class HelpersTest(unittest.TestCase):
    def test_usd_prices_prefer_usdt(self):
        prices = usd_prices([q("x", "BTC", "USDC", 60_000, 60_000), q("x", "BTC", "USDT", 50_000, 50_000)])
        self.assertEqual(prices["BTC"], 50_000)
        self.assertEqual(prices["USDC"], 1.0)

    def test_best_leg_sides(self):
        markets = {("BTC", "USDT"): q("x", "BTC", "USDT", 99, 100)}
        self.assertEqual(best_leg(markets, "USDT", "BTC")[2], "buy")
        self.assertAlmostEqual(best_leg(markets, "USDT", "BTC")[0], 0.999 / 100)
        self.assertEqual(best_leg(markets, "BTC", "USDT")[2], "sell")
        self.assertAlmostEqual(best_leg(markets, "BTC", "USDT")[0], 99 * 0.999)
        self.assertIsNone(best_leg(markets, "BTC", "ETH"))


if __name__ == "__main__":
    unittest.main()
