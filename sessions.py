import csv, sys, datetime

SESS = [("Asia 00-07", 0, 7), ("London 07-12", 7, 12), ("Overlap 12-16", 12, 16),
        ("NewYork 16-21", 16, 21), ("Late 21-24", 21, 24)]
args = [a for a in sys.argv[1:] if not a.startswith("--")]
include_synth = "--all" in sys.argv
want = args[0].lower() if args else None


def session_of(h):
    for name, a, b in SESS:
        if a <= h < b:
            return name


rows = []
for r in csv.DictReader(open("trades.csv")):
    if not include_synth and r["market"].startswith("R_"):
        continue
    t = datetime.datetime.strptime(r["time_utc"], "%Y-%m-%d %H:%M")
    rows.append({"m": r["market"], "s": r["strategy"], "t": t,
                 "r": float(r["net_R"]), "sess": session_of(t.hour)})
if not rows:
    print("No trades found. Run backtest.py first."); sys.exit()

tmin, tmax = min(x["t"] for x in rows), max(x["t"] for x in rows)
cut = tmin + (tmax - tmin) * 2 / 3
print(f"Trades from {tmin:%Y-%m-%d} to {tmax:%Y-%m-%d} | split date {cut:%Y-%m-%d}")
print("Markets:", ", ".join(sorted({x['m'] for x in rows})))
print("Times are UTC (Kampala = UTC+3, so add 3 hours)\n")


def st(rs):
    n = len(rs)
    if n == 0:
        return (0, 0.0, 0.0, 0.0, 0.0)
    w = [v for v in rs if v > 0]
    l = [v for v in rs if v <= 0]
    pf = sum(w) / abs(sum(l)) if l and sum(l) != 0 else 9.99
    return (n, 100 * len(w) / n, sum(rs) / n, sum(rs), pf)


flagged = []
strategies = sorted({x["s"] for x in rows})
for strat in strategies:
    if want and want not in strat.lower():
        continue
    sub = [x for x in rows if x["s"] == strat]
    print(strat)
    print(f"{'Session':15}{'Trades':>7}{'Win%':>6}{'AvgR':>7}{'TotR':>8}{'PF':>6}"
          f" |{'1st n':>6}{'AvgR':>7} |{'2nd n':>6}{'AvgR':>7}")
    for name, a, b in SESS + [("ALL", 0, 24)]:
        g = sub if name == "ALL" else [x for x in sub if x["sess"] == name]
        n, win, avg, tot, pf = st([x["r"] for x in g])
        n1, _, a1, _, _ = st([x["r"] for x in g if x["t"] < cut])
        n2, _, a2, _, _ = st([x["r"] for x in g if x["t"] >= cut])
        ok = n >= 100 and a1 > 0.05 and a2 > 0.05
        if ok and name != "ALL":
            flagged.append((strat, name, n, avg, a1, a2))
        print(f"{name:15}{n:>7}{win:>6.0f}{avg:>7.2f}{tot:>8.1f}{pf:>6.2f}"
              f" |{n1:>6}{a1:>7.2f} |{n2:>6}{a2:>7.2f}{'  <--' if ok and name != 'ALL' else ''}")
    print()

print("MARKED <-- : 100+ trades and average above +0.05R in BOTH halves of the period.")
if flagged:
    print("\nCandidates worth a longer test:")
    for s, n_, n, avg, a1, a2 in flagged:
        print(f"  {s} | {n_} | {n} trades | avg {avg:+.2f}R (1st {a1:+.2f}, 2nd {a2:+.2f})")
else:
    print("\nNo strategy/session passed both halves.")
print("\nCaution: with ~25 cells, a few pass by pure luck. A mark means 'test longer', not 'it works'.")