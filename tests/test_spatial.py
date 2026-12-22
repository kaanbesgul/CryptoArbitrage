import unittest
from dataclasses import replace

from arbitrage.spatial import best_pair, find_spatial, mark_outliers, net_return

from .helpers import q


class NetReturnTest(unittest.TestCase):
    def test_takes_both_fees(self):
        self.assertAlmostEqual(net_return(100, 0.001, 102, 0.001), 102 * 0.999 * 0.999 / 100 - 1)

    def test_no_spread_loses_the_fees(self):
        self.assertLess(net_return(100, 0.001, 100, 0.001), 0)


class FindSpatialTest(unittest.TestCase):
    def test_buys_at_lowest_ask_sells_at_highest_bid(self):
        result = find_spatial([
            q("a", "SOL", "USDT", 99.9, 100.0),
            q("b", "SOL", "USDT", 101.5, 101.6),
            q("c", "SOL", "USDT", 100.4, 100.5),
        ])
        self.assertEqual(len(result), 1)
        sol = result[0]
        self.assertEqual((sol["buy"]["exchange"], sol["sell"]["exchange"]), ("a", "b"))
        self.assertEqual((sol["buy"]["price"], sol["sell"]["price"]), (100.0, 101.5))
        self.assertAlmostEqual(sol["gross_pct"], 1.5)
        self.assertAlmostEqual(sol["net_pct"], (101.5 * 0.999 * 0.999 / 100 - 1) * 100)
        self.assertFalse(sol["suspicious"])
        self.assertEqual(sorted(sol["prices"]), ["a", "b", "c"])

    def test_uses_bid_and_ask_not_last_price(self):
        # Same mid price everywhere: buying and selling costs the spread, so net < 0.
        result = find_spatial([q("a", "X", "USDT", 9.9, 10.1), q("b", "X", "USDT", 9.9, 10.1)])
        self.assertLess(result[0]["net_pct"], 0)

    def test_leveraged_tokens_are_not_compared(self):
        coins = ["BTC3L", "ETH5S", "1INCH", "SOL", "C3", "W3S"]
        quotes = [q(ex, coin, "USDT", 1.0, 1.01) for ex in "ab" for coin in coins]
        self.assertEqual({o["base"] for o in find_spatial(quotes)}, {"1INCH", "SOL", "C3", "W3S"})

    def test_stock_tokens_are_not_compared(self):
        quotes = [
            replace(q("okx", "XEWY", "USDT", 125.2, 125.3), stock_token=True),
            q("deepcoin", "XEWY", "USDT", 138.0, 138.1),   # same ticker, not marked there
            q("okx", "XRP", "USDT", 1.0, 1.01), q("deepcoin", "XRP", "USDT", 1.0, 1.01),
        ]
        self.assertEqual([o["base"] for o in find_spatial(quotes)], ["XRP"])

    def test_low_volume_market_is_listed_but_not_used(self):
        result = find_spatial([
            q("a", "X", "USDT", 1.00, 1.01, volume=200_000),
            q("b", "X", "USDT", 1.05, 1.06, volume=20_000),   # thin: shown, not traded
            q("c", "X", "USDT", 1.02, 1.03, volume=200_000),
            q("d", "X", "USDT", 1.50, 1.51, volume=500),      # below the list floor: dropped
        ], min_volume=50_000, list_min_volume=10_000)
        x = result[0]
        self.assertEqual(sorted(x["prices"]), ["a", "b", "c"])
        self.assertEqual(x["sell"]["exchange"], "c")

    def test_outlier_price_is_ignored(self):
        quotes = [q(ex, "GMT", "USDT", 0.10, 0.101) for ex in "abc"] + [q("d", "GMT", "USDT", 0.30, 0.301)]
        gmt = find_spatial(quotes)[0]
        self.assertTrue(gmt["prices"]["d"]["outlier"])
        self.assertNotEqual(gmt["sell"]["exchange"], "d")

    def test_nearly_empty_order_book_is_not_used(self):
        # HTX-style dead book: one lonely ask far below the real price.
        result = find_spatial([
            q("a", "CC", "USDT", 0.0583, 0.070),
            q("b", "CC", "USDT", 0.0757, 0.0758),
            q("c", "CC", "USDT", 0.0756, 0.0757),
        ])
        cc = result[0]
        self.assertTrue(cc["prices"]["a"]["wide"])
        self.assertNotIn("wide", cc["prices"]["b"])
        self.assertNotEqual(cc["buy"]["exchange"], "a")
        self.assertLess(cc["net_pct"], 0)

    def test_skips_pair_that_cannot_be_transferred(self):
        quotes = [
            q("a", "X", "USDT", 0.99, 1.00),   # cheapest, but withdrawals closed
            q("b", "X", "USDT", 1.00, 1.01),
            q("c", "X", "USDT", 1.05, 1.06),
        ]
        transfers = {
            "a": {"X": {"dep": ["ERC20"], "wd": []}},
            "c": {"X": {"dep": ["ERC20"], "wd": ["ERC20"]}},
        }
        x = find_spatial(quotes, transfers=transfers)[0]
        self.assertEqual((x["buy"]["exchange"], x["sell"]["exchange"]), ("b", "c"))
        self.assertEqual(x["transfer"], {"state": "unknown", "reason": "no-data"})
        self.assertEqual(x["prices"]["a"]["transfer"], {"dep": ["ERC20"], "wd": []})
        self.assertNotIn("transfer", x["prices"]["b"])

    def test_open_route_lists_the_common_network(self):
        transfers = {
            "a": {"X": {"dep": [], "wd": ["BEP20", "TRC20"]}},
            "b": {"X": {"dep": ["TRC20"], "wd": []}},
        }
        x = find_spatial([q("a", "X", "USDT", 0.99, 1.0), q("b", "X", "USDT", 1.02, 1.03)], transfers=transfers)[0]
        self.assertEqual(x["transfer"], {"state": "open", "networks": ["TRC20"]})

    def test_huge_gap_between_two_exchanges_is_flagged(self):
        result = find_spatial([q("a", "X", "USDT", 1.0, 1.0), q("b", "X", "USDT", 1.3, 1.3)], suspicious_pct=15)
        self.assertTrue(result[0]["suspicious"])

    def test_skips_stablecoins_other_quotes_and_single_exchange_coins(self):
        result = find_spatial([
            q("a", "USDC", "USDT", 0.999, 1.0), q("b", "USDC", "USDT", 1.001, 1.002),
            q("a", "ETH", "BTC", 0.05, 0.0501), q("b", "ETH", "BTC", 0.051, 0.0511),
            q("a", "ONLY", "USDT", 1, 1.01),
        ])
        self.assertEqual(result, [])

    def test_sorted_by_net_and_coins_without_a_pair_last(self):
        result = find_spatial([
            q("a", "LOW", "USDT", 1.0, 1.001), q("b", "LOW", "USDT", 1.002, 1.003),
            q("a", "HIGH", "USDT", 1.0, 1.001), q("b", "HIGH", "USDT", 1.03, 1.031),
            q("a", "THIN", "USDT", 1.0, 1.001, volume=20_000), q("b", "THIN", "USDT", 1.1, 1.101, volume=20_000),
        ])
        self.assertEqual([r["base"] for r in result], ["HIGH", "LOW", "THIN"])
        self.assertIsNone(result[-1]["net_pct"])


class HelpersTest(unittest.TestCase):
    def test_needs_three_prices_for_outliers(self):
        self.assertEqual(mark_outliers({"a": q("a", "X", "USDT", 1, 1), "b": q("b", "X", "USDT", 9, 9)}, 25), set())

    def test_best_pair_never_uses_one_exchange_twice(self):
        self.assertIsNone(best_pair({"a": q("a", "X", "USDT", 1, 1)}))


if __name__ == "__main__":
    unittest.main()
