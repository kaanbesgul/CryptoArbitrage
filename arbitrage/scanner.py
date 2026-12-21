"""Fetch every exchange, compute both kinds of arbitrage, write JSON for the web page."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .exchanges import DEFAULT_EXCHANGES, ExchangeClient
from .spatial import find_spatial
from .triangular import find_triangles

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"


@dataclass
class Config:
    exchanges: tuple[str, ...] = DEFAULT_EXCHANGES
    quote: str = "USDT"               # spatial arbitrage compares COIN/USDT markets
    interval: float = 15.0            # seconds between scans
    min_volume: float = 50_000        # USD of 24h volume a market needs to count
    list_min_volume: float = 10_000   # markets below this are left out of the JSON
    outlier_pct: float = 25.0         # price this far from the median = different coin
    suspicious_pct: float = 15.0      # spatial spreads above this get a warning
    max_book_pct: float = 5.0         # a market's own bid/ask gap above this = empty book, not used
    tri_suspicious_pct: float = 3.0   # triangular profits above this get a warning
    tri_top: int = 50                 # cycles kept per exchange
    fee_overrides: dict[str, float] = field(default_factory=dict)
    out_dir: Path = WEB_DIR / "data"
    timeout_ms: int = 15_000
    markets_ttl: float = 3600.0
    transfers_ttl: float = 300.0      # deposit/withdrawal status is refreshed this often


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def compact(value):
    """Round floats to 8 significant digits: 0.021760000000000002 -> 0.02176."""
    if isinstance(value, float):
        return float(f"{value:.8g}")
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [compact(v) for v in value]
    return value


def write_json(path: Path, data) -> None:
    """Write atomically so the page never reads a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(compact(data), separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: the web server is reading the file right now
            time.sleep(0.1 * (attempt + 1))
    os.replace(tmp, path)


class Scanner:
    def __init__(self, config: Config, clients: list[ExchangeClient] | None = None):
        self.config = config
        if clients is None:
            clients = [
                ExchangeClient(
                    ex, fee_override=config.fee_overrides.get(ex),
                    timeout_ms=config.timeout_ms, markets_ttl=config.markets_ttl,
                    transfers_ttl=config.transfers_ttl,
                )
                for ex in config.exchanges
            ]
        self.clients = clients
        self._pool = ThreadPoolExecutor(max_workers=max(1, len(clients)), thread_name_prefix="fetch")

    def _fetch(self, client: ExchangeClient):
        started = time.monotonic()
        try:
            quotes = client.fetch_quotes()
            error = None
        except Exception as exc:  # one broken exchange must not stop the others
            quotes, error = [], f"{type(exc).__name__}: {exc}"[:200]
            log.warning("%s failed: %s", client.name, error)
        transfers = None
        fetch_transfers = getattr(client, "fetch_transfers", None)
        if error is None and fetch_transfers is not None:
            try:
                transfers = fetch_transfers()
            except Exception as exc:  # prices still count without the transfer status
                transfers = getattr(client, "transfers", None)
                log.warning("%s transfer status failed: %s", client.name, f"{type(exc).__name__}: {exc}"[:200])
        status = {
            "id": client.id, "name": client.name, "ok": error is None, "error": error,
            "markets": len(quotes), "latency_ms": round((time.monotonic() - started) * 1000),
            "transfers": transfers is not None,
        }
        return quotes, transfers, status

    def scan_once(self) -> dict:
        cfg = self.config
        started = time.monotonic()
        results = list(self._pool.map(self._fetch, self.clients))
        all_quotes = [q for quotes, _, _ in results for q in quotes]
        statuses = [status for _, _, status in results]
        transfers = {status["id"]: t for _, t, status in results if t is not None}

        spatial = find_spatial(
            all_quotes, quote=cfg.quote, min_volume=cfg.min_volume,
            list_min_volume=cfg.list_min_volume, outlier_pct=cfg.outlier_pct,
            suspicious_pct=cfg.suspicious_pct, max_book_pct=cfg.max_book_pct,
            transfers=transfers,
        )
        triangular = []
        for quotes, _, status in results:
            if not status["ok"]:
                continue
            cycles, checked = find_triangles(
                quotes, min_volume=cfg.min_volume, top=cfg.tri_top,
                suspicious_pct=cfg.tri_suspicious_pct,
            )
            triangular.append({"id": status["id"], "name": status["name"], "checked": checked, "cycles": cycles})

        generated = _now_iso()
        meta = {
            "generated_at": generated,
            "scan_seconds": round(time.monotonic() - started, 2),
            "interval": cfg.interval,
            "exchanges": statuses,
        }
        return {
            "spatial": {
                **meta,
                "quote": cfg.quote,
                "settings": {
                    "min_volume": cfg.min_volume, "list_min_volume": cfg.list_min_volume,
                    "outlier_pct": cfg.outlier_pct, "suspicious_pct": cfg.suspicious_pct,
                    "max_book_pct": cfg.max_book_pct,
                },
                "opportunities": spatial,
            },
            "triangular": {
                **meta,
                "settings": {"min_volume": cfg.min_volume, "suspicious_pct": cfg.tri_suspicious_pct},
                "results": triangular,
            },
        }

    def write(self, result: dict) -> None:
        write_json(self.config.out_dir / "spatial.json", result["spatial"])
        write_json(self.config.out_dir / "triangular.json", result["triangular"])

    def run_forever(self, stop: threading.Event | None = None) -> None:
        """Scan, write, wait, repeat. A loop, not recursion, so it can run for months."""
        stop = stop or threading.Event()
        while not stop.is_set():
            started = time.monotonic()
            try:
                result = self.scan_once()
                self.write(result)
                ok = sum(s["ok"] for s in result["spatial"]["exchanges"])
                top = next((o for o in result["spatial"]["opportunities"] if not o["suspicious"]), None)
                log.info(
                    "scan done in %.1fs, %d/%d exchanges, best: %s",
                    time.monotonic() - started, ok, len(self.clients),
                    f"{top['base']} {top['net_pct']:+.2f}%" if top and top["net_pct"] is not None else "-",
                )
            except Exception:
                log.exception("scan failed, trying again next round")
            stop.wait(max(1.0, self.config.interval - (time.monotonic() - started)))

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
