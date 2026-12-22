"""Command line: python -m arbitrage {once,run,serve}"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .exchanges import DEFAULT_EXCHANGES
from .scanner import Config, Scanner


def _fee(text: str) -> tuple[str, float]:
    try:
        exchange, value = text.split("=", 1)
        fee = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected EXCHANGE=FEE like binance=0.00075, got {text!r}") from None
    if not 0 <= fee < 0.05:
        raise argparse.ArgumentTypeError(f"fee {fee} looks wrong: use a fraction, 0.001 means 0.1 %")
    return exchange.strip().lower(), fee


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--exchanges", default=",".join(DEFAULT_EXCHANGES),
                        help="comma separated ccxt ids (default: %(default)s)")
    common.add_argument("--min-volume", type=float, default=Config.min_volume,
                        help="24h USD volume a market needs (default: %(default).0f)")
    common.add_argument("--fee", type=_fee, action="append", default=[], metavar="EXCHANGE=FEE",
                        help="your own taker fee, e.g. binance=0.00075 (repeatable)")
    common.add_argument("--out", type=Path, default=Config.out_dir, help="folder for the JSON files")
    common.add_argument("-v", "--verbose", action="store_true")

    parser = argparse.ArgumentParser(prog="python -m arbitrage", description="Crypto arbitrage scanner (read only).")
    sub = parser.add_subparsers(dest="command", required=True)
    once = sub.add_parser("once", parents=[common], help="scan once, print the best results, write JSON")
    once.add_argument("--top", type=int, default=15, help="rows to print (default: %(default)s)")
    for name, text in (("run", "scan forever and keep the JSON files fresh"),
                       ("serve", "scan forever and serve the web page")):
        p = sub.add_parser(name, parents=[common], help=text)
        p.add_argument("--interval", type=float, default=Config.interval, help="seconds between scans")
        if name == "serve":
            p.add_argument("--host", default="127.0.0.1")
            p.add_argument("--port", type=int, default=8000)
    return parser


def transfer_text(route: dict | None) -> str:
    if not route or route["state"] == "unknown":
        return "?"
    if route["state"] == "closed":
        return "closed (" + route["reason"] + ")"
    return "open " + ",".join(route["networks"][:3])


def print_summary(result: dict, top: int) -> None:
    spatial, triangular = result["spatial"], result["triangular"]
    print(f"\nExchanges ({spatial['scan_seconds']}s):")
    for s in spatial["exchanges"]:
        state = f"{s['markets']} markets, {s['latency_ms']} ms" if s["ok"] else f"ERROR {s['error']}"
        print(f"  {s['name']:<10} {state}")

    print(f"\nSpatial arbitrage, COIN/{spatial['quote']}, after taker fees:")
    print(f"  {'coin':<10} {'buy at':<10} {'ask':>14} {'sell at':<10} {'bid':>14} {'gross':>8} {'net':>8}  transfer")
    rows = [o for o in spatial["opportunities"] if o["net_pct"] is not None and not o["suspicious"]][:top]
    for o in rows:
        print(f"  {o['base']:<10} {o['buy']['exchange']:<10} {o['buy']['price']:>14.8g} "
              f"{o['sell']['exchange']:<10} {o['sell']['price']:>14.8g} "
              f"{o['gross_pct']:>7.2f}% {o['net_pct']:>7.2f}%  {transfer_text(o['transfer'])}")
    flagged = sum(o["suspicious"] for o in spatial["opportunities"])
    if flagged:
        print(f"  (+{flagged} suspicious spreads hidden: likely a ticker clash or closed withdrawals)")

    print("\nTriangular arbitrage, best cycle per exchange, after 3 taker fees:")
    for ex in triangular["results"]:
        best = max((c for c in ex["cycles"] if not c["suspicious"]), key=lambda c: c["net_pct"], default=None)
        if best:
            route = " -> ".join(best["route"])
            breakeven = best["breakeven_fee_pct"]
            limit = f"profitable below {breakeven:.4f}% fee per leg" if breakeven else "loses money at any fee"
            print(f"  {ex['name']:<10} {route:<36} net {best['net_pct']:>7.3f}%  {limit}  ({ex['checked']} cycles checked)")
        else:
            print(f"  {ex['name']:<10} no cycle found")
    print()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S",
    )
    if not args.verbose:
        logging.getLogger("urllib3").setLevel(logging.WARNING)
    exchanges = tuple(e.strip().lower() for e in args.exchanges.split(",") if e.strip())
    config = Config(
        exchanges=exchanges, min_volume=args.min_volume,
        fee_overrides=dict(args.fee), out_dir=args.out,
        interval=getattr(args, "interval", Config.interval),
    )
    try:
        scanner = Scanner(config)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "once":
        result = scanner.scan_once()
        scanner.write(result)
        scanner.close()
        print_summary(result, args.top)
        return 0
    if args.command == "run":
        try:
            scanner.run_forever()
        except KeyboardInterrupt:
            pass
        finally:
            scanner.close()
        return 0

    from .server import serve
    serve(scanner, host=args.host, port=args.port)
    return 0
