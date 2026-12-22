import unittest

from arbitrage.transfers import normalize_network, parse_currencies, transfer_route


def net(deposit, withdraw):
    return {"deposit": deposit, "withdraw": withdraw}


class NormalizeTest(unittest.TestCase):
    def test_same_network_different_spelling(self):
        self.assertEqual(normalize_network("ARBONE"), "ARBITRUM")
        self.assertEqual(normalize_network("AVAXC-CHAIN"), "AVAXC")
        self.assertEqual(normalize_network("AVAXCCHAIN"), "AVAXC")
        self.assertEqual(normalize_network("sui"), "SUI")
        self.assertEqual(normalize_network("Polygon POS"), "POLYGON")   # XT's spelling
        self.assertEqual(normalize_network("The Open Network"), "TON")
        self.assertEqual(normalize_network("TRX"), "TRC20")
        self.assertEqual(normalize_network("ERC20"), "ERC20")


class ParseCurrenciesTest(unittest.TestCase):
    def test_lists_open_networks(self):
        status = parse_currencies({
            "USDT": {"networks": {"TRC20": net(True, True), "ERC20": net(True, False), "ARBONE": net(False, True)}},
        })
        self.assertEqual(status["USDT"], {"dep": ["ERC20", "TRC20"], "wd": ["ARBITRUM", "TRC20"]})

    def test_coin_level_flags_when_no_networks(self):
        status = parse_currencies({"ABC": {"deposit": True, "withdraw": False, "networks": {}}})
        self.assertEqual(status["ABC"], {"dep": ["*"], "wd": []})

    def test_coin_level_closed_wins(self):
        status = parse_currencies({"ABC": {"deposit": True, "withdraw": False,
                                           "networks": {"ERC20": net(True, True)}}})
        self.assertEqual(status["ABC"]["wd"], [])

    def test_placeholder_network_is_ignored(self):
        status = parse_currencies({"ABC": {"deposit": True, "withdraw": True,
                                           "networks": {"ITSNOTACHAIN": net(True, True)}}})
        self.assertEqual(status["ABC"], {"dep": ["*"], "wd": ["*"]})

    def test_no_flags_means_not_published(self):
        # What Binance, OKX, Kraken... return without an API key.
        self.assertIsNone(parse_currencies({}))
        self.assertIsNone(parse_currencies({"BTC": {"networks": {}, "deposit": None, "withdraw": None}}))


class RouteTest(unittest.TestCase):
    def test_open_on_a_common_network(self):
        route = transfer_route({"dep": [], "wd": ["ERC20", "TRC20"]}, {"dep": ["BEP20", "TRC20"], "wd": []})
        self.assertEqual(route, {"state": "open", "networks": ["TRC20"]})

    def test_closed_withdrawal_on_buy_side(self):
        self.assertEqual(transfer_route({"dep": ["ERC20"], "wd": []}, None)["reason"], "withdraw")

    def test_closed_deposit_on_sell_side(self):
        self.assertEqual(transfer_route(None, {"dep": [], "wd": ["ERC20"]})["reason"], "deposit")

    def test_unknown_without_data(self):
        self.assertEqual(transfer_route(None, {"dep": ["ERC20"], "wd": []}),
                         {"state": "unknown", "reason": "no-data"})

    def test_unknown_when_network_names_do_not_match(self):
        route = transfer_route({"dep": [], "wd": ["STATEMINT"]}, {"dep": ["DOT"], "wd": []})
        self.assertEqual(route, {"state": "unknown", "reason": "network"})

    def test_open_without_network_detail(self):
        self.assertEqual(transfer_route({"dep": [], "wd": ["*"]}, {"dep": ["ERC20"], "wd": []}),
                         {"state": "open", "networks": []})


if __name__ == "__main__":
    unittest.main()
