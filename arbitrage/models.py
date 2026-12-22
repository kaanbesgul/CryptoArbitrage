"""Shared data types."""
from __future__ import annotations

import re
from dataclasses import dataclass

# Coins pegged to the US dollar. They are skipped as "coins to arbitrage"
# against USDT and are worth ~1 USD when converting volumes.
USD_STABLES = frozenset({
    "USDT", "USDC", "FDUSD", "TUSD", "DAI", "USDP", "PYUSD", "USDE", "USDD",
    "BUSD", "USD", "USD1", "RLUSD", "USDS",
})

# BTC3L, ETH5S...: each exchange issues its own leveraged token under the same
# name, so their prices can't be compared and they can't be transferred.
_LEVERAGED = re.compile(r"[A-Z0-9]*[A-Z]{2,}[2-5][LS]")


def is_leveraged_token(coin: str) -> bool:
    return _LEVERAGED.fullmatch(coin) is not None


@dataclass(frozen=True)
class Quote:
    """Top of the order book for one spot market on one exchange."""

    exchange: str
    symbol: str          # unified ccxt symbol, e.g. "ETH/USDT"
    base: str            # "ETH"
    quote: str           # "USDT"
    bid: float           # best price someone pays for the base right now
    ask: float           # best price someone sells the base for right now
    volume_quote: float  # 24h traded volume, in the quote currency
    fee: float           # taker fee as a fraction (0.001 = 0.1 %)
    maker_fee: float | None = None  # fee for a limit order that rests in the book
    stock_token: bool = False       # tokenized share: one token is not one share everywhere

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2
