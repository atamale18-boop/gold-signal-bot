import deriv_signal_bot as b
import strategy

SYMBOLS = ["frxEURUSD", "frxGBPUSD", "frxUSDJPY", "frxUSDCHF", "frxUSDCAD",
           "frxAUDUSD", "frxNZDUSD", "frxEURGBP", "frxEURJPY", "frxGBPJPY",
           "frxAUDJPY", "frxNZDJPY", "frxEURCAD", "frxGBPCAD", "frxAUDCAD",
           "frxEURAUD", "frxGBPAUD", "frxEURCHF", "frxGBPCHF", "frxAUDNZD"]
ZONE = 0.3
FRESH = 900
LOOKBACK = 150
SW = 3
BIAS_TF = {3600: 14400, 7200: 14400, 10800: 14400, 14400: 86400}


def _p(c):
    o, h, l, cl = c["open"], c["high"], c["low"], c["close"]
    return h - l, abs(cl - o), h - max(o, cl), min(o, cl) - l


def shooting_star(c):
    rng, body, up, lo = _p(c)
    return rng > 0 and up >= 2 * body and up >= 0.6 * rng and lo <= 0.2 * rng


def hammer(c):
    rng, body, up, lo = _p(c)
    return rng > 0 and lo >= 2 * body and lo >= 0.6 * rng and up <= 0.2 * rng


def evening_star(c1, c2, c3, a):
    b1 = c1["close"] - c1["open"]
    mid = (c1["open"] + c1["close"]) / 2
    star = abs(c2["close"] - c2["open"])
    return (b1 >= 0.6 * a and star <= 0.4 * b1 and min(c2["open"], c2["close"]) >= mid
            and c3["close"] < c3["open"] and c3["close"] < mid)


def morning_star(c1, c2, c3, a):
    b1 = c1["open"] - c1["close"]
    mid = (c1["open"] + c1["close"]) / 2
    star = abs(c2["close"] - c2["open"])
    return (b1 >= 0.6 * a and star <= 0.4 * b1 and max(c2["open"], c2["close"]) <= mid
            and c3["close"] > c3["open"] and c3["close"] > mid)


def bear_engulf(c2, c3, a):
    return (c2["close"] > c2["open"] and c3["close"] < c3["open"] and c3["open"] >= c2["close"]
            and c3["close"] <= c2["open"] and c3["open"] - c3["close"] >= 0.3 * a)


def bull_engulf(c2, c3, a):
    return (c2["close"] < c2["open"] and c3["close"] > c3["open"] and c3["open"] <= c2["close"]
            and c3["close"] >= c2["open"] and c3["close"] - c3["open"] >= 0.3 * a)


def pivots(h, kind):
    out, n = [], len(h)
    for p in range(max(SW, n - LOOKBACK), n - 4):
        if p + SW >= n:
            break
        win = h[p - SW:p + SW + 1]
        if kind == "high" and h[p]["high"] == max(x["high"] for x in win):
            out.append((p, h[p]["high"]))
        if kind == "low" and h[p]["low"] == min(x["low"] for x in win):
            out.append((p, h[p]["low"]))
    return out


def bias_of(c, sw=2, n=60):
    c = c[-n:]
    highs, lows, last_h, last_l = [], [], -99, -99
    for p in range(sw, len(c) - sw):
        w = c[p - sw:p + sw + 1]
        if c[p]["high"] == max(x["high"] for x in w):
            if p - last_h <= sw:
                highs[-1] = max(highs[-1], c[p]["high"])
            else:
                highs.append(c[p]["high"])
            last_h = p
        if c[p]["low"] == min(x["low"] for x in w):
            if p - last_l <= sw:
                lows[-1] = min(lows[-1], c[p]["low"])
            else:
                lows.append(c[p]["low"])
            last_l = p
    if len(highs) < 2 or len(lows) < 2:
        return None
    if highs[-1] > highs[-2] and lows[-1] > lows[-2]:
        return "BUY"
    if highs[-1] < highs[-2] and lows[-1] < lows[-2]:
        return "SELL"
    return None


def aggregate(h1, k):
    g = 3600 * k
    out, cur = [], None
    for c in h1:
        e = c["epoch"] - c["epoch"] % g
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
        base = strategy.candles(3600)
        if (base[-1]["epoch"] + 3600) % g:
            return None
        return aggregate(base, g // 3600)
    return strategy.candles(g)


def find_level(h, direction, top, a):
    z = ZONE * a
    c3 = h[-1]
    cands = []
    if direction == "SELL":
        for p, lv in pivots(h, "high"):
            if lv - z <= top <= lv + a and c3["close"] < lv:
                cands.append((abs(top - lv), lv, "liquidity sweep" if top > lv else "zone rejection"))
        for p, lv in pivots(h, "low"):
            if lv - z <= top <= lv + a and c3["close"] < lv and any(x["close"] < lv for x in h[p + 1:-1]):
                cands.append((abs(top - lv), lv, "retest"))
    else:
        for p, lv in pivots(h, "low"):
            if lv - a <= top <= lv + z and c3["close"] > lv:
                cands.append((abs(top - lv), lv, "liquidity sweep" if top < lv else "zone rejection"))
        for p, lv in pivots(h, "high"):
            if lv - a <= top <= lv + z and c3["close"] > lv and any(x["close"] > lv for x in h[p + 1:-1]):
                cands.append((abs(top - lv), lv, "retest"))
    if not cands:
        return None
    cands.sort()
    return cands[0][1], cands[0][2]


def analyse(g=3600):
    h = series(g)
    if not h or len(h) < 60:
        return None
    m5 = strategy.candles(300)
    c1, c2, c3 = h[-3], h[-2], h[-1]
    age = m5[-1]["epoch"] + 300 - (c3["epoch"] + g)
    if age < 0 or age > FRESH:
        return None
    a = b.atr(h[-100:])
    entry = m5[-1]["close"]
    bias = None

    for direction in ("SELL", "BUY"):
        if direction == "SELL":
            names = [("shooting star", shooting_star(c3), (c3,)), ("evening star", evening_star(c1, c2, c3, a), (c2, c3)),
                     ("bearish engulfing", bear_engulf(c2, c3, a), (c2, c3))]
        else:
            names = [("hammer", hammer(c3), (c3,)), ("morning star", morning_star(c1, c2, c3, a), (c2, c3)),
                     ("bullish engulfing", bull_engulf(c2, c3, a), (c2, c3))]
        hit = next(((n, grp) for n, ok, grp in names if ok), None)
        if not hit:
            continue
        pat, grp = hit
        extreme = max(x["high"] for x in grp) if direction == "SELL" else min(x["low"] for x in grp)
        lv = find_level(h, direction, extreme, a)
        if not lv:
            continue
        if bias is None:
            bias = bias_of(series(BIAS_TF[g])) or "NONE"
        if bias != direction:
            continue
        sl = extreme + 0.1 * a if direction == "SELL" else extreme - 0.1 * a
        risk = (sl - entry) if direction == "SELL" else (entry - sl)
        if not (0.3 * a <= risk <= 2.0 * a):
            continue
        s = strategy.build(direction, entry, risk, m5, 1.0, 1.0)
        s.update(pattern=pat, setup=lv[1], bias="bullish" if direction == "BUY" else "bearish",
                 single=True, close_t=c3["epoch"] + g)
        return s
    return None


def h1():
    return analyse(3600)


def h2():
    return analyse(7200)


def h3():
    return analyse(10800)


def h4():
    return analyse(14400)


STRATEGIES = {"Bias H1": h1, "Bias H2": h2, "Bias H3": h3, "Bias H4": h4}
