import csv, sys, datetime, statistics

SPREAD = {
    "frxXAUUSD": 0.40,
    "frxEURUSD": 0.00012,
    "frxGBPUSD": 0.00018,
    "frxUSDJPY": 0.014,
    "frxEURJPY": 0.022,
    "frxAUDUSD": 0.00015,
}
SPREAD.update({
    "frxUSDCHF": 0.00015, "frxUSDCAD": 0.00018, "frxNZDUSD": 0.00018, "frxEURGBP": 0.00015,
    "frxAUDJPY": 0.022, "frxEURAUD": 0.00025, "frxEURCHF": 0.00020, "frxGBPCHF": 0.00030,
    "frxAUDNZD": 0.00030, "frxEURCAD": 0.00020, "frxGBPCAD": 0.00030, "frxAUDCAD": 0.00020,
    "frxGBPAUD": 0.00030, "frxGBPJPY": 0.030, "frxNZDJPY": 0.025,
})
SESS = [("Asia 00-07", 0, 7), ("London 07-12", 7, 12), ("Overlap 12-16", 12, 16),
        ("NewYork 16-21", 16, 21), ("Late 21-24", 21, 24)]
MULTS = (0.5, 1.0, 1.5, 2.0)

rd = csv.DictReader(open("trades.csv"))
if "gross_R" not in (rd.fieldnames or []):
    print("trades.csv has no gross_R column. Re-run the patched backtest first.")
    sys.exit()
rows = []
for r in rd:
    if r["market"] not in SPREAD:
        continue
    t = datetime.datetime.strptime(r["time_utc"], "%Y-%m-%d %H:%M")
    rows.append({"m": r["market"], "s": r["strategy"], "t": t,
                 "g": float(r["gross_R"]), "risk": float(r["risk"])})
if not rows:
    print("No forex trades found."); sys.exit()


def net(x, mult=1.0):
    return x["g"] - mult * SPREAD[x["m"]] / x["risk"]


def avg(rs):
    return sum(rs) / len(rs) if rs else 0.0


def pf(rs):
    w = sum(v for v in rs if v > 0)
    l = -sum(v for v in rs if v <= 0)
    return w / l if l else 9.99


tmin, tmax = min(x["t"] for x in rows), max(x["t"] for x in rows)
cut = tmin + (tmax - tmin) * 2 / 3
print(f"Forex trades {tmin:%Y-%m-%d} to {tmax:%Y-%m-%d} | split {cut:%Y-%m-%d} | {len(rows)} trades")

print("\nSPREAD ASSUMPTIONS (typical stop size and what the spread costs)")
print(f"{'Market':12}{'Spread':>9}{'Median stop':>13}{'Cost per trade':>16}")
for m in SPREAD:
    g = [x for x in rows if x["m"] == m]
    if not g:
        continue
    med = statistics.median(x["risk"] for x in g)
    cost = avg([SPREAD[m] / x["risk"] for x in g])
    print(f"{m:12}{SPREAD[m]:>9g}{med:>13.5g}{cost:>14.2f} R")

print("\nBY STRATEGY (all forex, spread-adjusted)")
print(f"{'':24}{'Trades':>7}{'Gross':>7}{'Spread':>8}{'Net':>7}{'TotR':>8}{'PF':>6}  Net avg R at spread x:")
print(f"{'':63}" + "".join(f"{m:>6g}x" for m in MULTS))
for s in sorted({x["s"] for x in rows}):
    g = [x for x in rows if x["s"] == s]
    nets = [net(x) for x in g]
    gross = avg([x["g"] for x in g])
    print(f"{s[:23]:24}{len(g):>7}{gross:>7.2f}{gross - avg(nets):>8.2f}{avg(nets):>7.2f}"
          f"{sum(nets):>8.1f}{pf(nets):>6.2f}  " + "".join(f"{avg([net(x, m) for x in g]):>7.2f}" for m in MULTS))

print("\nBY STRATEGY x SESSION (net at 1x spread)   <-- = 100+ trades, net > +0.05R in BOTH halves")
flagged = []
for s in sorted({x["s"] for x in rows}):
    print(s)
    print(f"{'Session':15}{'Trades':>7}{'AvgR':>7}{'TotR':>8}{'PF':>6} |{'1st n':>6}{'AvgR':>7} |{'2nd n':>6}{'AvgR':>7}")
    for name, a, b in SESS:
        g = [x for x in rows if x["s"] == s and a <= x["t"].hour < b]
        g1 = [x for x in g if x["t"] < cut]
        g2 = [x for x in g if x["t"] >= cut]
        n1, n2 = [net(x) for x in g1], [net(x) for x in g2]
        ns = [net(x) for x in g]
        ok = len(g) >= 100 and avg(n1) > 0.05 and avg(n2) > 0.05
        if ok:
            flagged.append((s, name, g))
        print(f"{name:15}{len(g):>7}{avg(ns):>7.2f}{sum(ns):>8.1f}{pf(ns):>6.2f} |{len(g1):>6}{avg(n1):>7.2f}"
              f" |{len(g2):>6}{avg(n2):>7.2f}{'  <--' if ok else ''}")

print("\nSURVIVORS: net average R as the spread gets wider")
if flagged:
    print(f"{'':36}{'Trades':>7}" + "".join(f"{m:>6g}x" for m in MULTS))
    for s, name, g in flagged:
        print(f"{(s + ' | ' + name)[:35]:36}{len(g):>7}" + "".join(f"{avg([net(x, m) for x in g]):>7.2f}" for m in MULTS))
else:
    print("No strategy/session passed both halves with real spreads.")

print("\nBEST STRATEGY x MARKET (200+ trades), net at 1x and 2x spread")
combos = {}
for x in rows:
    combos.setdefault((x["m"], x["s"]), []).append(x)
ranked = sorted([(k, v) for k, v in combos.items() if len(v) >= 200], key=lambda kv: -avg([net(x) for x in kv[1]]))
print(f"{'':38}{'Trades':>7}{'1x':>7}{'2x':>7}")
for (m, s), g in ranked[:6]:
    print(f"{(m + ' | ' + s)[:37]:38}{len(g):>7}{avg([net(x) for x in g]):>7.2f}{avg([net(x, 2) for x in g]):>7.2f}")
print("\nSpreads are my rough estimates, not your broker's exact numbers. Edit SPREAD at the top.")
