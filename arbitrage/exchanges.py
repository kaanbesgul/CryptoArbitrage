"""Reading spot prices from exchanges through ccxt.

Only public endpoints are used: no API key, no orders, nothing is bought or sold.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, Mapping

from .models import Quote
from .transfers import parse_currencies

log = logging.getLogger(__name__)

# Exchanges that return bid/ask for every spot market in one or two requests
# (checked December 2026). Tried and left out: WEEX and BigONE (big reported
# volume, almost empty order books), Coinbase, WhiteBIT, LBank and Toobit (no
# bulk bid/ask through ccxt without an API key).
DEFAULT_EXCHANGES = (
    "binance", "okx", "bybit", "kucoin", "gate", "htx",
    "bitget", "mexc", "bingx", "kraken", "bitfinex",
    "xt", "cryptocom", "deepcoin", "btcturk",
)

DISPLAY_NAMES = {
    "binance": "Binance", "okx": "OKX", "bybit": "Bybit", "kucoin": "KuCoin",
    "gate": "Gate", "htx": "HTX", "bitget": "Bitget", "mexc": "MEXC",
    "bingx": "BingX", "kraken": "Kraken", "bitfinex": "Bitfinex",
    "xt": "XT", "cryptocom": "Crypto.com", "deepcoin": "Deepcoin", "btcturk": "BtcTurk",
}

# These leave bid/ask out of the tickers and serve them from a second endpoint.
SEPARATE_BID_ASK = frozenset({"xt"})

# Entry-level (taker, maker) fees where ccxt's numbers are out of date, by quote
# currency; "*" is every other quote.
# BtcTurk: https://kripto.btcturk.com/en/help/fees (read December 2026, VAT included)
PUBLISHED_FEES = {
    "btcturk": {"TRY": (0.0024, 0.0012), "*": (0.0014, 0.0010)},
}

# Used when neither the market nor the exchange tells us its taker fee.
DEFAULT_TAKER_FEE = 0.002


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _fee(value) -> float | None:
    """A fee as a fraction. Unlike prices, 0 is valid: some markets are fee-free."""
    try:
        fee = float(value)
    except (TypeError, ValueError):
        return None
    return fee if fee >= 0 else None


def _first(*values):
    return next((v for v in values if v is not None), None)


def _is_stock_token(exchange: str, market: Mapping) -> bool:
    """OKX marks tokenized shares (XNFLX, XTQQQ...) as instrument category 3."""
    return exchange == "okx" and str((market.get("info") or {}).get("instCategory")) == "3"


def normalize_tickers(
    exchange: str,
    markets: Mapping[str, dict],
    tickers: Mapping[str, dict],
    default_fee: float = DEFAULT_TAKER_FEE,
    fee_override: float | None = None,
    default_maker_fee: float | None = None,
) -> list[Quote]:
    """Turn ccxt markets + tickers into Quote objects.

    Markets without a usable bid and ask, or with a crossed book (bid above
    ask, a sign of stale data), are left out.
    """
    quotes = []
    for symbol, market in markets.items():
        ticker = tickers.get(symbol)
        if not ticker:
            continue
        bid, ask = _number(ticker.get("bid")), _number(ticker.get("ask"))
        if bid is None or ask is None or bid > ask:
            continue
        volume = _number(ticker.get("quoteVolume"))
        if volume is None:
            base_volume = _number(ticker.get("baseVolume")) or 0.0
            volume = base_volume * (_number(ticker.get("last")) or (bid + ask) / 2)
        published = PUBLISHED_FEES.get(exchange, {})
        taker, maker = published.get(market["quote"]) or published.get("*") or (None, None)
        fee = _first(fee_override, taker, _fee(market.get("taker")), default_fee)
        maker_fee = _first(maker, _fee(market.get("maker")), default_maker_fee, fee)
        quotes.append(Quote(
            exchange=exchange, symbol=symbol,
            base=market["base"], quote=market["quote"],
            bid=bid, ask=ask, volume_quote=volume, fee=fee, maker_fee=maker_fee,
            stock_token=_is_stock_token(exchange, market),
        ))
    return quotes


class ExchangeClient:
    """One exchange: loads its spot markets (cached) and reads all tickers."""

    def __init__(
        self,
        exchange_id: str,
        fee_override: float | None = None,
        timeout_ms: int = 15_000,
        markets_ttl: float = 3600.0,
        transfers_ttl: float = 300.0,
        factory: Callable[[dict], object] | None = None,
    ):
        if factory is None:
            try:
                import ccxt  # imported here so tests can run without ccxt
            except ImportError:
                raise ValueError("ccxt is not installed for this Python: run  pip install -r requirements.txt") from None
            try:
                factory = getattr(ccxt, exchange_id)
            except AttributeError:
                raise ValueError(f"ccxt does not know an exchange called {exchange_id!r}") from None
        self.id = exchange_id
        self.name = DISPLAY_NAMES.get(exchange_id, exchange_id.capitalize())
        self.fee_override = fee_override
        self.markets_ttl = markets_ttl
        self.api = factory({
            "enableRateLimit": True,
            "timeout": timeout_ms,
            "options": {"defaultType": "spot"},
        })
        self.markets: dict[str, dict] = {}
        self._loaded_at = 0.0
        # Deposit/withdrawal status: None until known, False if the exchange doesn't publish it.
        self.transfers_ttl = transfers_ttl
        self.transfers: dict[str, dict] | None = None
        self.transfers_published: bool | None = None
        self._transfers_at = -transfers_ttl

    @property
    def default_fee(self) -> float:
        fees = getattr(self.api, "fees", None) or {}
        return _first(_fee(fees.get("trading", {}).get("taker")), DEFAULT_TAKER_FEE)

    @property
    def default_maker_fee(self) -> float | None:
        fees = getattr(self.api, "fees", None) or {}
        return _fee(fees.get("trading", {}).get("maker"))

    def ensure_markets(self) -> None:
        stale = time.monotonic() - self._loaded_at > self.markets_ttl
        if self.markets and not stale:
            return
        self.api.load_markets(reload=bool(self.markets))
        self.markets = {
            symbol: market for symbol, market in self.api.markets.items()
            if market.get("spot") and market.get("active") is not False
        }
        self._loaded_at = time.monotonic()
        log.info("%s: %d spot markets", self.name, len(self.markets))

    def fetch_transfers(self) -> dict[str, dict] | None:
        """{coin: {"dep": [...networks], "wd": [...]}}, refreshed every `transfers_ttl` seconds.

        Returns None when the exchange doesn't publish the status without an API key.
        On an error the last known status is kept and the error is raised.
        """
        if self.transfers_published is False:
            return None
        if time.monotonic() - self._transfers_at < self.transfers_ttl:
            return self.transfers
        self._transfers_at = time.monotonic()  # also after an error: retry next period, not every scan
        parsed = parse_currencies(self.api.fetch_currencies())
        if parsed is None:
            if self.transfers_published is None:
                self.transfers_published = False
                log.info("%s: no public deposit/withdrawal status", self.name)
            return self.transfers  # a published exchange returning nothing once: keep the last status
        self.transfers_published = True
        self.transfers = parsed
        return parsed

    def fetch_quotes(self) -> list[Quote]:
        self.ensure_markets()
        tickers = self.api.fetch_tickers()
        if self.id in SEPARATE_BID_ASK:
            book = self.api.fetch_bids_asks()
            tickers = {
                symbol: {**ticker, "bid": book[symbol].get("bid"), "ask": book[symbol].get("ask")}
                for symbol, ticker in tickers.items() if symbol in book
            }
        return normalize_tickers(
            self.id, self.markets, tickers, self.default_fee, self.fee_override, self.default_maker_fee,
        )
