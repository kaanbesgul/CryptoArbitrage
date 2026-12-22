"""Triangular arbitrage: three trades on one exchange that end in the coin you started with.

Example: USDT -> BTC -> ETH -> USDT. Every leg uses the real side of the book
(ask when buying, bid when selling) and pays the taker fee, so a cycle is
only profitable if it beats three fees.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from .models import USD_STABLES, Quote

# The route is shown starting from the first of these that is in the cycle.
PREFERRED_START = ("USDT", "USDC", "FDUSD", "BTC", "ETH", "BNB")


def usd_prices(quotes: Iterable[Quote]) -> dict[str, float]:
    """Approximate USD value of each asset, from its USDT (else other stablecoin) market.

    National currencies are often only listed the other way round (USDT/TRY), so
    those markets are inverted.
    """
    quotes = list(quotes)
    prices = {coin: 1.0 for coin in USD_STABLES}
    for preferred_only in (True, False):
        for q in quotes:
            if q.base in prices or q.quote not in USD_STABLES:
                continue
            if preferred_only and q.quote != "USDT":
                continue
            prices[q.base] = q.mid
    for preferred_only in (True, False):
        for q in quotes:
            if q.quote in prices or q.base not in USD_STABLES:
                continue
            if preferred_only and q.base != "USDT":
                continue
            prices[q.quote] = 1 / q.mid
    return prices


def best_leg(markets: dict[tuple[str, str], Quote], frm: str, to: str):
    """Best single trade that turns `frm` into `to`.

    Returns (net_rate, gross_rate, side, quote) or None when no market links them.
    """
    options = []
    q = markets.get((to, frm))  # market TO/FROM: buy TO, paying in FROM
    if q:
        options.append(((1 / q.ask) * (1 - q.fee), 1 / q.ask, "buy", q))
    q = markets.get((frm, to))  # market FROM/TO: sell FROM, receive TO
    if q:
        options.append((q.bid * (1 - q.fee), q.bid, "sell", q))
    return max(options, key=lambda option: option[0]) if options else None


def _start_index(path: tuple[str, ...]) -> int:
    def preference(coin: str):
        return (PREFERRED_START.index(coin) if coin in PREFERRED_START else len(PREFERRED_START), coin)
    return min(range(len(path)), key=lambda i: preference(path[i]))


def evaluate_cycle(markets, path: tuple[str, ...], volume_usd) -> dict | None:
    start = _start_index(path)
    path = path[start:] + path[:start]
    net = gross = 1.0
    legs = []
    for frm, to in zip(path, path[1:] + path[:1]):
        leg = best_leg(markets, frm, to)
        if leg is None:
            return None
        net_rate, gross_rate, side, q = leg
        net *= net_rate
        gross *= gross_rate
        legs.append({
            "from": frm, "to": to, "market": q.symbol, "side": side,
            "price": q.ask if side == "buy" else q.bid,
            "bid": q.bid, "ask": q.ask,
            "fee": q.fee, "maker_fee": q.fee if q.maker_fee is None else q.maker_fee,
            "volume_usd": round(volume_usd(q)),
        })
    return {
        "route": list(path) + [path[0]],
        "legs": legs,
        "gross_pct": (gross - 1) * 100,
        "net_pct": (net - 1) * 100,
        "breakeven_fee_pct": breakeven_fee(gross) * 100 if gross > 1 else None,
        "min_volume_usd": min(leg["volume_usd"] for leg in legs),
    }


def breakeven_fee(gross_rate: float, legs: int = 3) -> float:
    """Highest fee per leg (same on every leg) at which the cycle still breaks even.

    gross_rate × (1 − f)^legs = 1  →  f = 1 − gross_rate^(−1/legs)
    """
    return 1 - gross_rate ** (-1 / legs)


def find_triangles(
    quotes: Iterable[Quote],
    min_volume: float = 50_000,
    top: int = 100,
    suspicious_pct: float = 3.0,
) -> tuple[list[dict], int]:
    """Best three-trade cycles on one exchange.

    Only markets with at least `min_volume` USD of 24h volume are used.
    Returns (best cycles sorted by profit before fees, number of cycles checked).
    Kept are the `top` best before fees (the page lets you apply your own fee)
    plus the `top` best after the exchange's fees (zero-fee pairs can rank there
    with a smaller gap), so up to 2 × `top` cycles.
    Cycles above `suspicious_pct` are flagged: on a liquid exchange that
    usually means a stale or halted market.
    """
    quotes = list(quotes)
    usd = usd_prices(quotes)

    def volume_usd(q: Quote) -> float:
        price = usd.get(q.quote)
        return q.volume_quote * price if price else 0.0

    markets = {(q.base, q.quote): q for q in quotes if volume_usd(q) >= min_volume}
    neighbors: dict[str, set[str]] = defaultdict(set)
    for base, quote in markets:
        neighbors[base].add(quote)
        neighbors[quote].add(base)

    # Each triangle is found once, from its lowest-degree corner.
    order = sorted(neighbors, key=lambda coin: (len(neighbors[coin]), coin))
    rank = {coin: i for i, coin in enumerate(order)}
    cycles, checked = [], 0
    for a in order:
        higher = sorted((n for n in neighbors[a] if rank[n] > rank[a]), key=rank.__getitem__)
        for i, b in enumerate(higher):
            for c in higher[i + 1:]:
                if c not in neighbors[b]:
                    continue
                for path in ((a, b, c), (a, c, b)):
                    checked += 1
                    cycle = evaluate_cycle(markets, path, volume_usd)
                    if cycle:
                        cycle["suspicious"] = cycle["net_pct"] > suspicious_pct
                        cycles.append(cycle)

    by_gross = sorted(cycles, key=lambda cycle: (-cycle["gross_pct"], -cycle["net_pct"]))
    by_net = sorted(cycles, key=lambda cycle: -cycle["net_pct"])
    keep = {id(cycle) for cycle in by_gross[:top] + by_net[:top]}
    return [cycle for cycle in by_gross if id(cycle) in keep], checked
