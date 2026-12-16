import deriv_signal_bot as b
import strategy
import zone

# YOUR SYSTEM
# structure -> area of benefit -> liquidity sweep -> long-wick candle touching the AOB
# -> BUY STOP above its high (SELL STOP below its low) -> stop beyond the sweep -> 1:1

FRESH = 300              # the order is placed right after the candle closes
LOOKBACK = zone.LOOKBACK
AOB_TOL_ATR = 0.30       # how close the wick must get to the zone
MIN_SWEEP_ATR = 0.05
MAX_SWEEP_ATR = 0.75
BUFFER_ATR = 0.10        # stop distance beyond the wick extreme
MIN_RISK_ATR = 0.30
MAX_RISK_ATR = 2.00
VALID_BARS = 3           # a pending order lives for this many candles


def wick_candle(c, direction):
    """The rejection wick is longer than the body and longer than the opposite wick."""
    rng = c["high"] - c["low"]
    if rng <= 0:
        return False
    body = abs(c["close"] - c["open"])
    upper = c["high"] - max(c["open"], c["close"])
    lower = min(c["open"], c["close"]) - c["low"]
    return (lower > body and lower > upper) if direction == "BUY" else (upper > body and upper > lower)


def breaker_zones(hist, direction, atr):
    """A failed order block that price later broke through, now acting from the other side."""
    zones = []
    for j in range(3, len(hist) - 1):
        c = hist[j]
        body = c["close"] - c["open"]
        prev = hist[j - 1]
        if direction == "BUY" and -body >= zone.DISP_ATR * atr and prev["close"] > prev["open"]:
            if any(x["close"] > prev["high"] for x in hist[j + 1:]):
                zones.append((prev["low"], prev["high"], "breaker block"))
        if direction == "SELL" and body >= zone.DISP_ATR * atr and prev["close"] < prev["open"]:
            if any(x["close"] < prev["low"] for x in hist[j + 1:]):
                zones.append((prev["low"], prev["high"], "breaker block"))
    return zones


def find_aob(hist, direction, extreme, atr):
    """Returns (kind, edge) where edge is the zone boundary the wick may sweep, or None."""
    tol, reach = AOB_TOL_ATR * atr, MAX_SWEEP_ATR * atr
    for lo, hi, kind in zone.origin_zones(hist, direction, atr) + breaker_zones(hist, direction, atr):
        if direction == "BUY" and lo - reach <= extreme <= hi + tol:
            return kind, lo
        if direction == "SELL" and lo - tol <= extreme <= hi + reach:
            return kind, hi
    levels = [v for _, v in zone.pivots(hist, "low" if direction == "BUY" else "high")]
    for v in levels:
        if sum(1 for w in levels if abs(w - v) <= zone.SR_CLUSTER_ATR * atr) >= 2:
            if direction == "BUY" and v - reach <= extreme <= v + tol:
                return "support", v
            if direction == "SELL" and v - tol <= extreme <= v + reach:
                return "resistance", v
    if zone.has_bos(hist, direction):
        return "BOS", None
    return None


def swept_level(hist, direction, extreme, close, atr, edge):
    """Liquidity: a prior swing point (or the zone edge) the wick pierced before closing back."""
    levels = [v for _, v in zone.pivots(hist, "low" if direction == "BUY" else "high")]
    if edge is not None:
        levels.append(edge)
    best = None
    for lv in levels:
        depth = (lv - extreme) if direction == "BUY" else (extreme - lv)
        if MIN_SWEEP_ATR * atr <= depth <= MAX_SWEEP_ATR * atr and ((close > lv) if direction == "BUY" else (close < lv)):
            if best is None or depth < best[1]:
                best = (lv, depth)
    return best


def analyse(g=3600, mode="same"):
    """mode 'same': structure on the trading chart. mode 'htf': structure one timeframe up."""
    candles = zone.series(g)
    if not candles or len(candles) < 60:
        return None
    m5 = strategy.candles(300)
    c = candles[-1]
    age = (m5[-1]["epoch"] + 300) - (c["epoch"] + g)
    if age < 0 or age > FRESH:
        return None
    atr = b.atr(candles[-100:])
    n = len(candles)
    hist = candles[max(0, n - 1 - LOOKBACK):n - 1]
    for direction in ("BUY", "SELL"):
        if not wick_candle(c, direction):
            continue
        extreme = c["low"] if direction == "BUY" else c["high"]
        aob = find_aob(hist, direction, extreme, atr)
        if not aob:
            continue
        if not swept_level(hist, direction, extreme, c["close"], atr, aob[1]):
            continue
        if mode == "same":
            bias = zone.bias_of(hist, sw=3)
        else:
            higher = zone.series(zone.BIAS_TF[g])
            bias = zone.bias_of(higher) if higher and len(higher) >= 20 else None
        if bias != direction:
            continue
        entry = c["high"] if direction == "BUY" else c["low"]
        sl = extreme - BUFFER_ATR * atr if direction == "BUY" else extreme + BUFFER_ATR * atr
        risk = abs(entry - sl)
        if not (MIN_RISK_ATR * atr <= risk <= MAX_RISK_ATR * atr):
            continue
        tp = entry + risk if direction == "BUY" else entry - risk
        return {"dir": direction, "entry": entry, "sl": sl, "tp1": tp, "tp2": tp, "risk": risk,
                "epoch": m5[-1]["epoch"], "pending": True, "valid_bars": VALID_BARS, "aob": aob[0],
                "pattern": "long-wick rejection", "single": True, "close_t": c["epoch"] + g, "g": g}
    return None
