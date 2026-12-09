import os, sys, json, time, csv, bisect
os.environ.setdefault("TG_TOKEN", "x")
os.environ.setdefault("TG_CHAT_ID", "1")
from websocket import create_connection
import deriv_signal_bot as b
import strategy
import pro
import zone

SYMBOLS = ["frxXAUUSD", "frxEURUSD", "frxGBPUSD", "frxUSDJPY",
           "frxEURJPY", "frxAUDUSD", "R_75", "R_100"]
ZONE_ONLY = '--zone' in sys.argv
sys.argv = [x for x in sys.argv if x != '--zone']
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
if len(sys.argv) > 2:
    SYMBOLS = sys.argv[2:]

COST_R = 0.05
HORIZON = 96
COOLDOWN = 1800
MAX_PRO_PER_DAY = 8
WARM = 300
os.makedirs("data", exist_ok=True)


def fetch(sym, gran, n):
    out, end, first = [], "latest", True
    while len(out) < n:
        ws = create_connection(b.WS_URL, timeout=30)
        try:
            ws.send(json.dumps({
                "ticks_history": sym, "adjust_start_time": 1,
                "count": min(5000, n - len(out)), "end": end,
                "style": "candles", "granularity": gran}))
            data = json.loads(ws.recv())
        finally:
            ws.close()
        if "candles" not in data:
            raise RuntimeError(data.get("error", data))
        cs = data["candles"]
        if first and cs:
            cs = cs[:-1]
            first = False
        if not cs:
            break
        if out and cs[-1]["epoch"] >= out[0]["epoch"]:
            break
        out = cs + out
        end = str(cs[0]["epoch"] - 1)
        time.sleep(0.3)
    seen, res = set(), []
    for x in out:
        if x["epoch"] not in seen:
            seen.add(x["epoch"]); res.append(x)
    res.sort(key=lambda x: x["epoch"])
    return res[-n:]


def load(sym):
    need = {300: DAYS * 288 + WARM, 900: DAYS * 96 + WARM,
            1800: DAYS * 48 + WARM, 3600: DAYS * 24 + WARM,
            14400: DAYS * 6 + WARM, 86400: DAYS + WARM}
    stamp = time.strftime("%Y%m%d")
    data = {}
    for g, n in need.items():
        path = f"data/{sym}_{g}_{n}_{stamp}.json"
        if os.path.exists(path):
            data[g] = json.load(open(path))
        else:
            data[g] = fetch(sym, g, n)
            json.dump(data[g], open(path, "w"))
    return data


def simulate(sym, name, m5, i, s, t):
    d = 1 if s["dir"] == "BUY" else -1
    entry, risk, sl = s["entry"], s["risk"], s["sl"]
    if "tp3" in s:
        tps, w = [s["tp1"], s["tp2"], s["tp3"]], [0.65, 0.20, 0.15]
    else:
        tps, w = [s["tp1"], s["tp2"]], [0.5, 0.5]
    rm = [abs(tp - entry) / risk for tp in tps]
    hit = [False] * len(tps)
    rem, r, stopped = 1.0, 0.0, False
    end = min(i + 1 + HORIZON, len(m5))
    for j in range(i + 1, end):
        c = m5[j]
        if (d == 1 and c["low"] <= sl) or (d == -1 and c["high"] >= sl):
            r -= rem; rem = 0.0; stopped = True
            break
        for k, tp in enumerate(tps):
            if hit[k]:
                continue
            if (d == 1 and c["high"] >= tp) or (d == -1 and c["low"] <= tp):
                hit[k] = True; r += w[k] * rm[k]; rem -= w[k]
        if rem <= 1e-9:
            break
    if rem > 1e-9 and not stopped:
        r += rem * d * (m5[end - 1]["close"] - entry) / risk
    return {"sym": sym, "strategy": name, "dir": s["dir"], "t": t,
            "tp1": hit[0], "r": r - COST_R, "gross": r, "risk": risk}


def replay(sym, data):
    m5 = data[300]
    ctimes = {g: [x["epoch"] + g for x in data[g]] for g in (900, 1800, 3600, 14400, 86400)}
    zl = list(zone.STRATEGIES.items())
    strats = zl if ZONE_ONLY else list(strategy.STRATEGIES.items()) + [("SMC PRO", pro.analyse)] + zl
    last, pro_day, trades = {}, {}, []
    for i in range(WARM, len(m5) - 1):
        t = m5[i]["epoch"] + 300
        views, ok = {300: m5[i - WARM + 1:i + 1]}, True
        for g in (900, 1800, 3600, 14400, 86400):
            k = bisect.bisect_right(ctimes[g], t)
            if k < 60:
                ok = False; break
            views[g] = data[g][max(0, k - 300):k]
        if not ok:
            continue
        strategy._cache.clear()
        strategy._cache.update(views)
        day = time.strftime("%Y-%m-%d", time.gmtime(t))
        for name, fn in strats:
            try:
                s = fn()
            except Exception:
                continue
            if not s:
                continue
            key = (name, s["dir"])
            if t - last.get(key, 0) < COOLDOWN:
                continue
            if name == "SMC PRO":
                if pro_day.get(day, 0) >= MAX_PRO_PER_DAY:
                    continue
                pro_day[day] = pro_day.get(day, 0) + 1
            last[key] = t
            trades.append(simulate(sym, name, m5, i, s, t))
    return trades


def stats(rows):
    rows = sorted(rows, key=lambda x: x["t"])
    n = len(rows)
    rs = [x["r"] for x in rows]
    wins = [v for v in rs if v > 0]
    losses = [v for v in rs if v <= 0]
    pf = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else float("inf")
    cum = peak = dd = 0.0
    for v in rs:
        cum += v; peak = max(peak, cum); dd = max(dd, peak - cum)
    return (n, 100 * sum(1 for x in rows if x["tp1"]) / n, 100 * len(wins) / n,
            sum(rs) / n, sum(rs), pf, dd)


def table(title, groups):
    print("\n" + title)
    print(f"{'':32}{'Trades':>7}{'TP1%':>6}{'Win%':>6}{'AvgR':>7}{'TotR':>8}{'PF':>6}{'MaxDD':>7}")
    items = [(k, stats(v)) for k, v in groups.items() if v]
    items.sort(key=lambda kv: -kv[1][4])
    for k, (n, tp1, win, avg, tot, pf, dd) in items:
        flag = "*" if n < 30 else " "
        pf_s = "inf" if pf == float("inf") else f"{pf:.2f}"
        print(f"{k[:31]:32}{n:>6}{flag}{tp1:>6.0f}{win:>6.0f}{avg:>7.2f}{tot:>8.1f}{pf_s:>6}{dd:>7.1f}")


def group(trades, keyf):
    g = {}
    for x in trades:
        g.setdefault(keyf(x), []).append(x)
    return g


def main():
    print(f"Backtest: {DAYS} days | {len(SYMBOLS)} markets | cost {COST_R}R per trade")
    all_trades = []
    for sym in SYMBOLS:
        t0 = time.time()
        try:
            data = load(sym)
        except Exception as e:
            print(f"{sym}: download error: {e}")
            continue
        tr = replay(sym, data)
        all_trades += tr
        print(f"{sym}: {len(tr)} trades ({time.time() - t0:.0f}s)")
    if not all_trades:
        print("No trades found."); return
    with open("trades.csv", "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["market", "strategy", "dir", "time_utc", "tp1_hit", "net_R", "gross_R", "risk"])
        for x in sorted(all_trades, key=lambda x: x["t"]):
            wr.writerow([x["sym"], x["strategy"], x["dir"],
                         time.strftime("%Y-%m-%d %H:%M", time.gmtime(x["t"])),
                         int(x["tp1"]), round(x["r"], 3), round(x["gross"], 4), x["risk"]])
    table("BY STRATEGY (all markets)", group(all_trades, lambda x: x["strategy"]))
    table("BY MARKET (all strategies)", group(all_trades, lambda x: x["sym"]))
    combo = group(all_trades, lambda x: f"{x['sym']} | {x['strategy']}")
    ranked = sorted(combo.items(), key=lambda kv: -sum(v["r"] for v in kv[1]))
    table("BEST 8 COMBINATIONS", dict(ranked[:8]))
    table("WORST 5 COMBINATIONS", dict(ranked[-5:]))
    print("\n* = fewer than 30 trades, too few to trust")
    print("R = multiples of the trade's risk. Win% counts trades with positive net R.")
    print("Saved every trade to trades.csv")


if __name__ == "__main__":
    main()
    


