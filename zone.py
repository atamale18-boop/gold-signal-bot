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


def levels(h1, kind):
    out = []
    n = len(h1)
    for p in range(max(SW, n - LOOKBACK), n - 4):
        if p + SW >= n:
            break
        win = h1[p - SW:p + SW + 1]
        if kind == "high" and h1[p]["high"] == max(x["high"] for x in win):
            out.append(h1[p]["high"])
        if kind == "low" and h1[p]["low"] == min(x["low"] for x in win):
            out.append(h1[p]["low"])
    return out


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


def analyse(g=3600):
    h1 = series(g)
    if not h1 or len(h1) < 60:
        return None
    m5 = strategy.candles(300)
    c1, c2, c3 = h1[-3], h1[-2], h1[-1]
    age = m5[-1]["epoch"] + 300 - (c3["epoch"] + g)
    if age < 0 or age > FRESH:
        return None
    a = b.atr(h1[-100:])
    entry = m5[-1]["close"]
    z = ZONE * a

    single_bear, star_bear = shooting_star(c3), evening_star(c1, c2, c3, a)
    if single_bear or star_bear:
        top = max(x["high"] for x in ((c3,) if single_bear else (c2, c3)))
        near = [lv for lv in levels(h1, "high") if lv - z <= top <= lv + a and c3["close"] < lv]
        if near:
            sl = top + 0.1 * a
            risk = sl - entry
            if 0.3 * a <= risk <= 2.0 * a:
                s = strategy.build("SELL", entry, risk, m5, 1.0, 1.0)
                s.update(pattern="shooting star" if single_bear else "evening star",
                         single=True, close_t=c3["epoch"] + g)
                return s

    single_bull, star_bull = hammer(c3), morning_star(c1, c2, c3, a)
    if single_bull or star_bull:
        low = min(x["low"] for x in ((c3,) if single_bull else (c2, c3)))
        near = [lv for lv in levels(h1, "low") if lv + z >= low >= lv - a and c3["close"] > lv]
        if near:
            sl = low - 0.1 * a
            risk = entry - sl
            if 0.3 * a <= risk <= 2.0 * a:
                s = strategy.build("BUY", entry, risk, m5, 1.0, 1.0)
                s.update(pattern="hammer" if single_bull else "morning star",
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


def d1():
    return analyse(86400)


STRATEGIES = {"Zone H1": h1, "Zone H2": h2, "Zone H3": h3, "Zone H4": h4}
