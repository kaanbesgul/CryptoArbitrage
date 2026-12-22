"""Deposit and withdrawal status: can a coin really move from one exchange to another?

Only some exchanges publish this without an API key (checked December 2026):
KuCoin, Gate, HTX, Bitget, Bitfinex and XT. For the others the status is unknown.

A coin's status on one exchange looks like
    {"dep": ["BEP20", "TRC20"], "wd": ["TRC20"]}
listing the networks where deposits / withdrawals are open right now. "*"
means open, but the exchange does not say on which network.
"""
from __future__ import annotations

import re
from typing import Mapping

ANY_NETWORK = "*"

# Exchanges spell the same network differently. Map the common variants to one name.
NETWORK_ALIASES = {
    "ETH": "ERC20", "ETHEREUM": "ERC20",
    "TRX": "TRC20", "TRON": "TRC20",
    "BSC": "BEP20", "BNBSMARTCHAIN": "BEP20",
    "ARBONE": "ARBITRUM", "ARB": "ARBITRUM", "ARBITRUMONE": "ARBITRUM",
    "OP": "OPTIMISM",
    "MATIC": "POLYGON", "POL": "POLYGON", "POLYGONPOS": "POLYGON",
    "AVAX": "AVAXC", "AVAXCCHAIN": "AVAXC", "AVAXXCHAIN": "AVAXX",
    "RIPPLE": "XRP", "XRPLEDGER": "XRP",
    "THEOPENNETWORK": "TON",
    "SOLANA": "SOL",
    "POLKADOT": "DOT",
}
# Placeholders some exchanges use instead of a real network.
IGNORED_NETWORKS = {"ITSNOTACHAIN"}


def normalize_network(code: str) -> str:
    key = re.sub(r"[^A-Z0-9]", "", str(code).upper())
    return NETWORK_ALIASES.get(key, key)


def parse_currencies(currencies: Mapping[str, dict] | None) -> dict[str, dict] | None:
    """ccxt fetch_currencies() output -> {coin: {"dep": [...], "wd": [...]}}.

    Coins with no status at all are left out. Returns None when the exchange
    gave no deposit/withdraw flags for any coin (it needs an API key for that).
    """
    statuses = {}
    for code, currency in (currencies or {}).items():
        deposit, withdraw = set(), set()
        known = False
        for network_code, network in (currency.get("networks") or {}).items():
            name = normalize_network(network_code)
            if name in IGNORED_NETWORKS:
                continue
            if network.get("deposit") is not None or network.get("withdraw") is not None:
                known = True
            if network.get("deposit"):
                deposit.add(name)
            if network.get("withdraw"):
                withdraw.add(name)
        if not known:
            # No per-network detail: fall back to the coin-level flags.
            if currency.get("deposit") is None and currency.get("withdraw") is None:
                continue
            if currency.get("deposit"):
                deposit.add(ANY_NETWORK)
            if currency.get("withdraw"):
                withdraw.add(ANY_NETWORK)
        # A coin-level "closed" wins over whatever the networks say.
        if currency.get("deposit") is False:
            deposit.clear()
        if currency.get("withdraw") is False:
            withdraw.clear()
        statuses[code] = {"dep": sorted(deposit), "wd": sorted(withdraw)}
    return statuses or None


def transfer_route(buy: dict | None, sell: dict | None) -> dict:
    """Can a coin bought on one exchange be withdrawn and deposited on the other?

    buy / sell: the coin's status on the buy and sell exchange, None if unknown.
    Returns {"state": "open" | "closed" | "unknown", ...}:
      open:    "networks" lists the networks open on both sides
      closed:  "reason" is "withdraw" (buy side) or "deposit" (sell side)
      unknown: "reason" is "no-data" or "network" (both open, but no network name in common)
    """
    if buy is not None and not buy["wd"]:
        return {"state": "closed", "reason": "withdraw"}
    if sell is not None and not sell["dep"]:
        return {"state": "closed", "reason": "deposit"}
    if buy is None or sell is None:
        return {"state": "unknown", "reason": "no-data"}
    out, into = set(buy["wd"]), set(sell["dep"])
    if ANY_NETWORK in out or ANY_NETWORK in into:
        # Both sides are open, but one does not say on which network.
        return {"state": "open", "networks": []}
    common = sorted(out & into)
    if common:
        return {"state": "open", "networks": common}
    return {"state": "unknown", "reason": "network"}
