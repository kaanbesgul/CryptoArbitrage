from arbitrage.models import Quote


def q(exchange, base, quote, bid, ask, volume=1_000_000, fee=0.001):
    return Quote(exchange=exchange, symbol=f"{base}/{quote}", base=base, quote=quote,
                 bid=bid, ask=ask, volume_quote=volume, fee=fee)
