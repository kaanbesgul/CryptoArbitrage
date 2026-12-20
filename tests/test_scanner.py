import json
import tempfile
import threading
import unittest
from pathlib import Path

from arbitrage.scanner import Config, Scanner

from .helpers import q


class FakeClient:
    def __init__(self, ex, quotes=None, error=None):
        self.id, self.name, self.quotes, self.error = ex, ex.upper(), quotes or [], error

    def fetch_quotes(self):
        if self.error:
            raise self.error
        return self.quotes


def clients():
    return [
        FakeClient("a", [q("a", "SOL", "USDT", 99.9, 100.0), q("a", "BTC", "USDT", 50_000, 50_001, volume=1e9)]),
        FakeClient("b", [q("b", "SOL", "USDT", 101.0, 101.1), q("b", "BTC", "USDT", 50_010, 50_011, volume=1e9)]),
        FakeClient("down", error=ConnectionError("timeout")),
    ]


class ScannerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config(exchanges=("a", "b", "down"), out_dir=Path(self.tmp.name), interval=0.01)

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_broken_exchange_does_not_stop_the_scan(self):
        scanner = Scanner(self.config, clients=clients())
        result = scanner.scan_once()
        scanner.close()
        status = {s["id"]: s for s in result["spatial"]["exchanges"]}
        self.assertTrue(status["a"]["ok"])
        self.assertFalse(status["down"]["ok"])
        self.assertIn("timeout", status["down"]["error"])
        self.assertEqual(result["spatial"]["opportunities"][0]["base"], "SOL")
        self.assertEqual([r["id"] for r in result["triangular"]["results"]], ["a", "b"])

    def test_writes_json_for_the_page(self):
        scanner = Scanner(self.config, clients=clients())
        scanner.write(scanner.scan_once())
        scanner.close()
        spatial = json.loads((Path(self.tmp.name) / "spatial.json").read_text(encoding="utf-8"))
        triangular = json.loads((Path(self.tmp.name) / "triangular.json").read_text(encoding="utf-8"))
        self.assertIn("generated_at", spatial)
        self.assertEqual(spatial["quote"], "USDT")
        self.assertEqual(spatial["settings"]["suspicious_pct"], 15.0)
        self.assertIn("results", triangular)
        self.assertEqual(list(Path(self.tmp.name).glob("*.tmp")), [])

    def test_run_forever_is_a_loop_that_can_be_stopped(self):
        scanner = Scanner(self.config, clients=clients())
        stop = threading.Event()
        rounds = []
        original = scanner.write

        def write(result):
            original(result)
            rounds.append(1)
            if len(rounds) == 3:
                stop.set()

        scanner.write = write
        thread = threading.Thread(target=scanner.run_forever, args=(stop,))
        thread.start()
        thread.join(timeout=10)
        scanner.close()
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(rounds), 3)


if __name__ == "__main__":
    unittest.main()
