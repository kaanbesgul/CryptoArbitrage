import unittest

from arbitrage.exchanges import ExchangeClient, normalize_tickers

MARKETS = {
    "BTC/USDT": {"base": "BTC", "quote": "USDT", "taker": 0.0008},
    "ETH/USDT": {"base": "ETH", "quote": "USDT"},
    "OLD/USDT": {"base": "OLD", "quote": "USDT"},
    "BAD/USDT": {"base": "BAD", "quote": "USDT"},
}
TICKERS = {
    "BTC/USDT": {"bid": 100.0, "ask": 101.0, "quoteVolume": 5e6},
    "ETH/USDT": {"bid": "10", "ask": "10.1", "quoteVolume": None, "baseVolume": 1000, "last": 10.05},
    "OLD/USDT": {"bid": None, "ask": 2.0},
    "BAD/USDT": {"bid": 3.0, "ask": 2.0},   # crossed book
}


class NormalizeTest(unittest.TestCase):
    def test_keeps_usable_markets_only(self):
        quotes = {q.symbol: q for q in normalize_tickers("x", MARKETS, TICKERS, default_fee=0.002)}
        self.assertEqual(sorted(quotes), ["BTC/USDT", "ETH/USDT"])
        self.assertEqual(quotes["BTC/USDT"].fee, 0.0008)        # market's own fee
        self.assertEqual(quotes["ETH/USDT"].fee, 0.002)         # exchange default
        self.assertAlmostEqual(quotes["ETH/USDT"].volume_quote, 1000 * 10.05)  # from base volume
        self.assertEqual(quotes["ETH/USDT"].bid, 10.0)

    def test_zero_fee_market_stays_zero(self):
        markets = {"BTC/USDC": {"base": "BTC", "quote": "USDC", "taker": 0.0, "maker": 0.0}}
        tickers = {"BTC/USDC": {"bid": 100.0, "ask": 100.1, "quoteVolume": 1e6}}
        (quote,) = normalize_tickers("x", markets, tickers, default_fee=0.002)
        self.assertEqual((quote.fee, quote.maker_fee), (0.0, 0.0))

    def test_maker_fee_from_market_exchange_or_taker(self):
        quotes = {q.symbol: q for q in normalize_tickers(
            "x", {**MARKETS, "BTC/USDT": {**MARKETS["BTC/USDT"], "maker": 0.0002}},
            TICKERS, default_fee=0.002, default_maker_fee=0.0005)}
        self.assertEqual(quotes["BTC/USDT"].maker_fee, 0.0002)   # market's own
        self.assertEqual(quotes["ETH/USDT"].maker_fee, 0.0005)   # exchange default
        (only,) = normalize_tickers("x", {"ETH/USDT": MARKETS["ETH/USDT"]}, TICKERS, default_fee=0.002)
        self.assertEqual(only.maker_fee, 0.002)                   # nothing known: same as taker

    def test_published_fees_replace_outdated_ones(self):
        markets = {
            "BTC/USDT": {"base": "BTC", "quote": "USDT", "taker": 0.0009, "maker": 0.0005},
            "USDT/TRY": {"base": "USDT", "quote": "TRY", "taker": 0.0009, "maker": 0.0005},
        }
        tickers = {s: {"bid": 10.0, "ask": 10.1, "quoteVolume": 1e6} for s in markets}
        quotes = {q.symbol: q for q in normalize_tickers("btcturk", markets, tickers)}
        self.assertEqual((quotes["BTC/USDT"].fee, quotes["BTC/USDT"].maker_fee), (0.0014, 0.0010))
        self.assertEqual((quotes["USDT/TRY"].fee, quotes["USDT/TRY"].maker_fee), (0.0024, 0.0012))
        overridden = normalize_tickers("btcturk", markets, tickers, fee_override=0.0005)
        self.assertTrue(all(q.fee == 0.0005 for q in overridden))

    def test_okx_stock_tokens_are_marked(self):
        markets = {
            "XNFLX/USDT": {"base": "XNFLX", "quote": "USDT", "info": {"instCategory": "3"}},
            "XRP/USDT": {"base": "XRP", "quote": "USDT", "info": {"instCategory": "1"}},
        }
        tickers = {s: {"bid": 1.0, "ask": 1.01, "quoteVolume": 1e6} for s in markets}
        marked = {q.base: q.stock_token for q in normalize_tickers("okx", markets, tickers)}
        self.assertEqual(marked, {"XNFLX": True, "XRP": False})

    def test_fee_override_wins(self):
        quotes = normalize_tickers("x", MARKETS, TICKERS, fee_override=0.0)
        self.assertTrue(all(q.fee == 0.0 for q in quotes))


class FakeApi:
    def __init__(self, _options):
        self.fees = {"trading": {"taker": 0.0015}}
        self.markets = {}
        self.loads = 0

    def load_markets(self, reload=False):
        self.loads += 1
        self.markets = {
            "BTC/USDT": {"base": "BTC", "quote": "USDT", "spot": True, "active": True},
            "ETH/USDT": {"base": "ETH", "quote": "USDT", "spot": True, "active": False},
            "BTC/USDT:USDT": {"base": "BTC", "quote": "USDT", "spot": False, "swap": True},
        }

    def fetch_tickers(self):
        return {s: {"bid": 1.0, "ask": 1.01, "quoteVolume": 1e6} for s in self.markets}

    currencies_calls = 0
    currencies = {"BTC": {"networks": {"BTC": {"deposit": True, "withdraw": False}}}}

    def fetch_currencies(self):
        self.currencies_calls += 1
        if isinstance(self.currencies, Exception):
            raise self.currencies
        return self.currencies


class ClientTest(unittest.TestCase):
    def test_uses_active_spot_markets_and_caches_them(self):
        client = ExchangeClient("fake", factory=FakeApi)
        first = client.fetch_quotes()
        client.fetch_quotes()
        self.assertEqual([q.symbol for q in first], ["BTC/USDT"])
        self.assertEqual(first[0].fee, 0.0015)
        self.assertEqual(client.api.loads, 1)

    def test_bid_ask_from_a_second_endpoint(self):
        class SplitApi(FakeApi):
            def fetch_tickers(self):
                return {"BTC/USDT": {"bid": None, "ask": None, "quoteVolume": 5e6}}

            def fetch_bids_asks(self):
                return {"BTC/USDT": {"bid": 99.0, "ask": 100.0}, "NEW/USDT": {"bid": 1.0, "ask": 1.1}}

        (quote,) = ExchangeClient("xt", factory=SplitApi).fetch_quotes()
        self.assertEqual((quote.bid, quote.ask, quote.volume_quote), (99.0, 100.0, 5e6))

    def test_transfer_status_is_cached(self):
        client = ExchangeClient("fake", factory=FakeApi, transfers_ttl=300)
        self.assertEqual(client.fetch_transfers(), {"BTC": {"dep": ["BTC"], "wd": []}})
        client.fetch_transfers()
        self.assertEqual(client.api.currencies_calls, 1)
        self.assertTrue(client.transfers_published)

    def test_exchange_without_public_status_is_asked_once(self):
        client = ExchangeClient("fake", factory=FakeApi, transfers_ttl=0)
        client.api.currencies = {}
        self.assertIsNone(client.fetch_transfers())
        self.assertIsNone(client.fetch_transfers())
        self.assertEqual(client.api.currencies_calls, 1)
        self.assertFalse(client.transfers_published)

    def test_error_keeps_last_status(self):
        client = ExchangeClient("fake", factory=FakeApi, transfers_ttl=0)
        first = client.fetch_transfers()
        client.api.currencies = TimeoutError("slow")
        with self.assertRaises(TimeoutError):
            client.fetch_transfers()
        self.assertEqual(client.transfers, first)

    def test_unknown_exchange_gives_clear_error(self):
        try:
            import ccxt  # noqa: F401
        except ImportError:
            self.skipTest("ccxt not installed")
        with self.assertRaises(ValueError):
            ExchangeClient("no-such-exchange")


if __name__ == "__main__":
    unittest.main()
