"""Spatial arbitrage: buy a coin on one exchange, sell it on another.

Uses the ask (what you pay when you buy) on the buy side and the bid (what
you get when you sell) on the sell side, and takes both taker fees off.
Withdrawal and network fees are not included: they depend on the coin and
the network you pick. Where the exchanges publish it, the deposit/withdrawal
status is checked too, and pairs that can't transfer are skipped.
"""
from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Callable, Iterable, Mapping

from .models import USD_STABLES, Quote, is_leveraged_token
from .transfers import transfer_route


def net_return(ask: float, buy_fee: float, bid: float, sell_fee: float) -> float:
    """Fraction earned per 1 unit spent: buy at `ask`, sell at `bid`, pay both fees."""
    return bid * (1 - buy_fee) * (1 - sell_fee) / ask - 1


def mark_outliers(quotes: Mapping[str, Quote], outlier_pct: float) -> set[str]:
    """Exchanges whose price is far from the others.

    Usually a different token that shares the ticker, or a market with
    deposits closed. Needs at least three prices to have a meaningful median.
    """
    if len(quotes) < 3:
        return set()
    middle = median(q.mid for q in quotes.values())
    limit = outlier_pct / 100
    return {ex for ex, q in quotes.items() if abs(q.mid / middle - 1) > limit}


def wide_books(quotes: Mapping[str, Quote], max_book_pct: float) -> set[str]:
    """Exchanges whose own bid/ask gap is huge: a nearly empty order book.

    Its ask or bid is usually a single small order far from the real price,
    which makes a fake opportunity.
    """
    limit = max_book_pct / 100
    return {ex for ex, q in quotes.items() if (q.ask - q.bid) / q.mid > limit}


def best_pair(
    quotes: Mapping[str, Quote],
    allowed: Callable[[Quote, Quote], bool] | None = None,
) -> tuple[Quote, Quote, float] | None:
    """The (buy, sell) pair on two different exchanges with the highest net return.

    `allowed(buy, sell)` can rule pairs out, e.g. when the coin can't be transferred.
    """
    best = None
    for buy in quotes.values():
        for sell in quotes.values():
            if buy.exchange == sell.exchange or (allowed and not allowed(buy, sell)):
                continue
            net = net_return(buy.ask, buy.fee, sell.bid, sell.fee)
            if best is None or net > best[2]:
                best = (buy, sell, net)
    return best


def find_spatial(
    quotes: Iterable[Quote],
    quote: str = "USDT",
    min_volume: float = 50_000,
    list_min_volume: float = 10_000,
    outlier_pct: float = 25.0,
    suspicious_pct: float = 15.0,
    max_book_pct: float = 5.0,
    transfers: Mapping[str, Mapping[str, dict]] | None = None,
) -> list[dict]:
    """Rank coins by the best net spread between exchanges.

    min_volume: 24h volume (in `quote`) a market needs to be used for the best pair.
    list_min_volume: markets below this are left out of the result entirely.
    max_book_pct: markets whose own bid/ask gap is wider than this are not used.
    transfers: {exchange: {coin: status}} from transfers.parse_currencies. Pairs
    whose transfer is known to be closed are skipped.
    Coins whose best gross spread is above `suspicious_pct` are flagged: such
    gaps are almost always a ticker clash or closed withdrawals, not free money.
    """
    quotes = list(quotes)
    # OKX and Deepcoin use the same tickers for tokenized shares, but a token can
    # stand for a different number of shares on each (XNFLX: 10x apart).
    stock_tokens = {q.base for q in quotes if q.stock_token}
    by_base: dict[str, dict[str, Quote]] = defaultdict(dict)
    for q in quotes:
        if q.base in USD_STABLES or q.base in stock_tokens or is_leveraged_token(q.base):
            continue
        if q.quote == quote and q.volume_quote >= list_min_volume:
            by_base[q.base][q.exchange] = q

    results = []
    for base, per_exchange in by_base.items():
        if len(per_exchange) < 2:
            continue
        outliers = mark_outliers(per_exchange, outlier_pct)
        wide = wide_books(per_exchange, max_book_pct)
        usable = {
            ex: q for ex, q in per_exchange.items()
            if ex not in outliers and ex not in wide and q.volume_quote >= min_volume
        }
        status = {ex: (transfers or {}).get(ex, {}).get(base) for ex in per_exchange}

        def transferable(buy: Quote, sell: Quote) -> bool:
            return transfer_route(status[buy.exchange], status[sell.exchange])["state"] != "closed"

        pair = best_pair(usable, transferable)
        entry = {
            "base": base,
            "prices": {
                ex: {
                    "bid": q.bid, "ask": q.ask, "volume": round(q.volume_quote), "fee": q.fee,
                    **({"outlier": True} if ex in outliers else {}),
                    **({"wide": True} if ex in wide else {}),
                    **({"transfer": status[ex]} if status[ex] is not None else {}),
                }
                for ex, q in sorted(per_exchange.items())
            },
            "buy": None, "sell": None, "gross_pct": None, "net_pct": None,
            "suspicious": False, "transfer": None,
        }
        if pair:
            buy, sell, net = pair
            gross = sell.bid / buy.ask - 1
            entry.update(
                buy={"exchange": buy.exchange, "price": buy.ask},
                sell={"exchange": sell.exchange, "price": sell.bid},
                gross_pct=gross * 100,
                net_pct=net * 100,
                suspicious=gross * 100 > suspicious_pct,
                transfer=transfer_route(status[buy.exchange], status[sell.exchange]),
            )
        results.append(entry)

    results.sort(key=lambda e: (e["net_pct"] is None, -(e["net_pct"] or 0)))
    return results
