import deriv_signal_bot as b
import strategy

# FINAL STRATEGY
# Area of benefit -> liquidity sweep -> rejection -> candle confirmation -> entry -> 1:1
# Every mandatory condition must pass, otherwise the setup is rejected.

SYMBOLS = [
    "frxEURUSD", "frxGBPUSD", "frxUSDJPY", "frxUSDCHF",
    "frxUSDCAD", "frxAUDUSD", "frxNZDUSD", "frxEURGBP",
    "frxEURJPY", "frxGBPJPY", "frxAUDJPY", "frxNZDJPY",
    "frxEURCAD", "frxGBPCAD", "frxAUDCAD", "frxEURAUD",
    "frxGBPAUD", "frxEURCHF", "frxGBPCHF", "frxAUDNZD",
]

LOOKBACK = 180          # candles searched before the pattern
SW = 3                  # candles each side that confirm a swing
FRESH = 900             # signal only within 15 minutes of the candle close
BIAS_TF = {3600: 14400, 7200: 14400, 10800: 14400, 14400: 86400}

# liquidity sweep
MIN_SWEEP_ATR = 0.05    # the pattern must pierce the swing by at least this
MAX_SWEEP_ATR = 0.75    # ...and by no more than this

# area of benefit
AOB_TOL_ATR = 0.30      # how close the sweep must be to a zone
DISP_ATR = 1.00         # a strong departure candle, for order blocks and supply/demand
BASE_BODY_ATR = 0.50    # small-bodied candles that form a base
SR_CLUSTER_ATR = 0.30   # two swings this close together make a support or resistance
BOS_LOOKBACK = 30       # a break of structure must be this recent

# risk (1:1)
SL_BUFFER_ATR = 0.10    # stop distance beyond the sweep extreme
MIN_RISK_ATR = 0.30     # sanity limits on stop size
MAX_RISK_ATR = 2.00

# candle shapes
MAX_BODY_RANGE = 0.25
MAX_OPPOSITE_WICK_RANGE = 0.15
FIRST_CANDLE_MIN_ATR = 0.60
MIDDLE_CANDLE_MAX_FIRST_BODY = 0.40
THIRD_CANDLE_MIN_ATR = 0.30

REASONS = ["no area of benefit", "no liquidity sweep", "sweep not rejected", "no confirmation candle"]


# ----------------------------- candles -----------------------------

def candle_parts(c):
    o, h, l, cl = c["open"], c["high"], c["low"], c["close"]
    return h - l, abs(cl - o), h - max(o, cl), min(o, cl) - l


def hammer(c):
    rng, body, upper, lower = candle_parts(c)
    return (rng > 0 and body <= MAX_BODY_RANGE * rng and lower >= 2.0 * body
            and lower >= 0.60 * rng and upper <= MAX_OPPOSITE_WICK_RANGE * rng
            and c["close"] > c["open"])


def shooting_star(c):
    rng, body, upper, lower = candle_parts(c)
    return (rng > 0 and body <= MAX_BODY_RANGE * rng and upper >= 2.0 * body
            and upper >= 0.60 * rng and lower <= MAX_OPPOSITE_WICK_RANGE * rng
            and c["close"] < c["open"])


def morning_star(c1, c2, c3, atr):
    first = c1["open"] - c1["close"]
    middle = abs(c2["close"] - c2["open"])
    third = c3["close"] - c3["open"]
    mid = (c1["open"] + c1["close"]) / 2
    return (first >= FIRST_CANDLE_MIN_ATR * atr and middle <= MIDDLE_CANDLE_MAX_FIRST_BODY * first
            and max(c2["open"], c2["close"]) <= mid and c3["close"] > c3["open"]
            and third >= THIRD_CANDLE_MIN_ATR * atr and c3["close"] > mid)


def evening_star(c1, c2, c3, atr):
    first = c1["close"] - c1["open"]
    middle = abs(c2["close"] - c2["open"])
    third = c3["open"] - c3["close"]
    mid = (c1["open"] + c1["close"]) / 2
    return (first >= FIRST_CANDLE_MIN_ATR * atr and middle <= MIDDLE_CANDLE_MAX_FIRST_BODY * first
            and min(c2["open"], c2["close"]) >= mid and c3["close"] < c3["open"]
            and third >= THIRD_CANDLE_MIN_ATR * atr and c3["close"] < mid)


# ----------------------------- swings and bias -----------------------------

def pivots(candles, kind, sw=SW):
    out = []
    n = len(candles)
    for p in range(sw, n - sw):
        window = candles[p - sw:p + sw + 1]
        if kind == "high":
            value, best = candles[p]["high"], max(x["high"] for x in window)
        else:
            value, best = candles[p]["low"], min(x["low"] for x in window)
        if value != best:
            continue
        if out and p - out[-1][0] <= sw and out[-1][1] == value:
            continue
        out.append((p, value))
    return out


def bias_of(candles, sw=2, n=100):
    candles = candles[-n:]
    highs, lows = pivots(candles, "high", sw), pivots(candles, "low", sw)
    if len(highs) < 2 or len(lows) < 2:
        return None
    if highs[-1][1] > highs[-2][1] and lows[-1][1] > lows[-2][1]:
        return "BUY"
    if highs[-1][1] < highs[-2][1] and lows[-1][1] < lows[-2][1]:
        return "SELL"
    return None


# ----------------------------- 1. area of benefit -----------------------------

def origin_zones(hist, direction, atr):
    """Order blocks and supply/demand zones: the base a strong move left from."""
    zones = []
    for j in range(3, len(hist)):
        c = hist[j]
        body = c["close"] - c["open"]
        if direction == "BUY" and body >= DISP_ATR * atr:
            prev = hist[j - 1]
            if prev["close"] < prev["open"]:
                zones.append((prev["low"], prev["high"], "order block"))
            base = [x for x in hist[j - 3:j] if abs(x["close"] - x["open"]) <= BASE_BODY_ATR * atr]
            if len(base) >= 2:
                zones.append((min(x["low"] for x in base), max(x["high"] for x in base), "demand zone"))
        if direction == "SELL" and -body >= DISP_ATR * atr:
            prev = hist[j - 1]
            if prev["close"] > prev["open"]:
                zones.append((prev["low"], prev["high"], "order block"))
            base = [x for x in hist[j - 3:j] if abs(x["close"] - x["open"]) <= BASE_BODY_ATR * atr]
            if len(base) >= 2:
                zones.append((min(x["low"] for x in base), max(x["high"] for x in base), "supply zone"))
    return zones


def has_bos(hist, direction):
    """A recent clear break of structure in the trade's direction."""
    n = len(hist)
    for p, level in pivots(hist, "high" if direction == "BUY" else "low"):
        for j in range(p + SW + 1, n):
            close = hist[j]["close"]
            if (direction == "BUY" and close > level) or (direction == "SELL" and close < level):
                if j >= n - BOS_LOOKBACK:
                    return True
                break
    return False


def find_aob(hist, direction, extreme, atr):
    tol = AOB_TOL_ATR * atr
    for lo, hi, kind in origin_zones(hist, direction, atr):
        if lo - tol <= extreme <= hi + tol:
            return kind
    levels = [v for _, v in pivots(hist, "low" if direction == "BUY" else "high")]
    for v in levels:
        if sum(1 for w in levels if abs(w - v) <= SR_CLUSTER_ATR * atr) >= 2:
            if direction == "BUY" and v - MAX_SWEEP_ATR * atr <= extreme <= v + tol:
                return "support"
            if direction == "SELL" and v - tol <= extreme <= v + MAX_SWEEP_ATR * atr:
                return "resistance"
    if has_bos(hist, direction):
        return "BOS"
    return None


# ----------------------------- 2. liquidity sweep -----------------------------

def sweep_levels(hist, direction, extreme, atr):
    out = []
    for _, lv in pivots(hist, "low" if direction == "BUY" else "high"):
        depth = (lv - extreme) if direction == "BUY" else (extreme - lv)
        if MIN_SWEEP_ATR * atr <= depth <= MAX_SWEEP_ATR * atr:
            out.append((abs(depth), lv, depth))
    return sorted(out)


# ----------------------------- timeframes -----------------------------

def aggregate(h1, k):
    group = 3600 * k
    out, cur = [], None
    for c in h1:
        e = c["epoch"] - c["epoch"] % group
        if cur is None or cur["epoch"] != e:
            if cur is not None and cur["n"] == k:
                out.append(cur)
            cur = {"epoch": e, "open": c["open"], "high": c["high"],
                   "low": c["low"], "close": c["close"], "n": 1}
        else:
            cur["high"] = max(cur["high"], c["high"])
            cur["low"] = min(cur["low"], c["low"])
            cur["close"] = c["close"]
            cur["n"] += 1
    if cur is not None and cur["n"] == k:
        out.append(cur)
    return out


def series(g):
    if g in (7200, 10800):
        h1 = strategy.candles(3600)
        if not h1 or (h1[-1]["epoch"] + 3600) % g:
            return None
        return aggregate(h1, g // 3600)
    return strategy.candles(g)


# ----------------------------- the checklist -----------------------------

def evaluate(candles, atr):
    """Returns (setup, reason). setup is None unless ALL four mandatory steps pass."""
    n = len(candles)
    c1, c2, c3 = candles[-3], candles[-2], candles[-1]
    best = 0
    for direction in ("BUY", "SELL"):
        for k in (1, 3):
            start = n - k
            group = candles[start:]
            extreme = min(x["low"] for x in group) if direction == "BUY" else max(x["high"] for x in group)
            hist = candles[max(0, start - LOOKBACK):start]
            if len(hist) < 2 * SW + 2:
                continue
            aob = find_aob(hist, direction, extreme, atr)                       # 1. area of benefit
            if not aob:
                continue
            swept = sweep_levels(hist, direction, extreme, atr)                 # 2. liquidity sweep
            if not swept:
                best = max(best, 1)
                continue
            rejected = [s for s in swept if (c3["close"] > s[1] if direction == "BUY" else c3["close"] < s[1])]
            if not rejected:                                                    # 3. rejection of the swept level
                best = max(best, 2)
                continue
            if direction == "BUY":
                pattern = "hammer" if k == 1 and hammer(c3) else "morning star" if k == 3 and morning_star(c1, c2, c3, atr) else None
            else:
                pattern = "shooting star" if k == 1 and shooting_star(c3) else "evening star" if k == 3 and evening_star(c1, c2, c3, atr) else None
            if not pattern:                                                     # 4. candle confirmation
                best = max(best, 3)
                continue
            _, level, depth = rejected[0]
            return {"direction": direction, "pattern": pattern, "aob": aob, "extreme": extreme,
                    "level": level, "depth": depth}, None
    return None, REASONS[best]


def analyse_ex(g=3600, use_bias=False):
    candles = series(g)
    if not candles:
        return None, ("no candle closed at this hour" if g in (7200, 10800) else "not enough data")
    if len(candles) < 60:
        return None, "not enough data"
    m5 = strategy.candles(300)
    close_time = candles[-1]["epoch"] + g
    age = (m5[-1]["epoch"] + 300) - close_time
    if age < 0 or age > FRESH:
        return None, "candle not fresh"
    atr = b.atr(candles[-100:])
    if not atr or atr <= 0:
        return None, "not enough data"
    setup, reason = evaluate(candles, atr)
    if not setup:
        return None, reason
    d = setup["direction"]
    if use_bias:
        higher = series(BIAS_TF[g])
        if not higher or len(higher) < 20 or bias_of(higher) != d:
            return None, "against the higher timeframe bias"
    entry = m5[-1]["close"]
    if d == "BUY":
        sl = setup["extreme"] - SL_BUFFER_ATR * atr
        risk = entry - sl
    else:
        sl = setup["extreme"] + SL_BUFFER_ATR * atr
        risk = sl - entry
    if risk <= 0 or not (MIN_RISK_ATR * atr <= risk <= MAX_RISK_ATR * atr):
        return None, "stop size out of range"
    s = strategy.build(d, entry, risk, m5, 1.0, 1.0)          # 1:1
    s.update(pattern=setup["pattern"], aob=setup["aob"], setup=setup["aob"] + " + liquidity sweep",
             sweep_level=setup["level"], sweep_depth=setup["depth"],
             bias=("bullish" if d == "BUY" else "bearish") if use_bias else "not required",
             single=True, close_t=close_time)
    return s, None


def analyse(g=3600, use_bias=False):
    return analyse_ex(g, use_bias)[0]


def h1():
    return analyse(3600)


def h2():
    return analyse(7200)


def h3():
    return analyse(10800)


def h4():
    return analyse(14400)


STRATEGIES = {"FINAL H1": h1, "FINAL H2": h2, "FINAL H3": h3, "FINAL H4": h4}
