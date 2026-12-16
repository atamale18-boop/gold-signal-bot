import json, time
import datetime as _dt

F = "signals.json"
HORIZON = 96
MAX_AGE = 48 * 3600
DEFAULT_COST_R = 0.05
SPREAD_EST = {
    "frxXAUUSD": 0.40, "frxEURUSD": 0.00012, "frxGBPUSD": 0.00018,
    "frxUSDJPY": 0.014, "frxEURJPY": 0.022, "frxAUDUSD": 0.00015,
}
SPREAD_EST.update({
    "frxUSDCHF": 0.00015, "frxUSDCAD": 0.00018, "frxNZDUSD": 0.00018, "frxEURGBP": 0.00015,
    "frxGBPJPY": 0.030, "frxAUDJPY": 0.022, "frxNZDJPY": 0.025, "frxEURCAD": 0.00020,
    "frxGBPCAD": 0.00030, "frxAUDCAD": 0.00020, "frxEURAUD": 0.00025, "frxGBPAUD": 0.00030,
    "frxEURCHF": 0.00020, "frxGBPCHF": 0.00030, "frxAUDNZD": 0.00030,
})
EAT = _dt.timezone(_dt.timedelta(hours=3))
SHORT = {"EMA 10/23 cross (M5)": "EMA cross", "VWAP + EMA 10/23": "VWAP+EMA",
         "SCALP pullback": "Scalp", "SMC zones + structure": "SMC zones",
         "SMC PRO": "SMC PRO"}
ICON = {"TP": "🏆", "BE": "⚖️", "SL": "🛑", "EXPIRED": "⏱", "open": "⏳", "pending": "📌", "cancelled": "🚫"}
MAX_PENDING_AGE = 12 * 3600


def load():
    try:
        d = json.load(open(F))
    except Exception:
        d = {}
    d.setdefault("next_id", 1)
    d.setdefault("signals", [])
    return d


def save(d):
    cutoff = time.time() - 90 * 86400
    d["signals"] = [s for s in d["signals"]
                    if s["status"] in ("open", "pending") or s.get("closed_t", s["t"]) > cutoff]
    json.dump(d, open(F, "w"))


def record(d, sym, name, s, now):
    if "tp3" in s:
        tps, w = [s["tp1"], s["tp2"], s["tp3"]], [0.65, 0.20, 0.15]
    elif s.get("single"):
        tps, w = [s["tp1"]], [1.0]
    else:
        tps, w = [s["tp1"], s["tp2"]], [0.5, 0.5]
    rm = [abs(tp - s["entry"]) / s["risk"] for tp in tps]
    d["signals"].append({
        "id": d["next_id"], "sym": sym, "name": name, "dir": s["dir"],
        "entry": s["entry"], "sl": s["sl"], "risk": s["risk"],
        "tps": tps, "w": w, "rm": rm, "t": now, "done_epoch": s["epoch"],
        "n": 0, "hit": [False] * len(tps), "rem": 1.0, "r": 0.0,
        "last_close": s["entry"], "status": "open"})
    d["next_id"] += 1


def _close(sig, outcome, now):
    sig["status"] = "closed"
    sig["outcome"] = outcome
    sig["closed_t"] = now
    sig["rem"] = 0.0


def update(sig, candles, now):
    dirn = 1 if sig["dir"] == "BUY" else -1
    entry = sig["entry"]
    newly = []
    for c in candles:
        if c["epoch"] <= sig["done_epoch"]:
            continue
        sig["n"] += 1
        sig["done_epoch"] = c["epoch"]
        sig["last_close"] = c["close"]
        be = sig["hit"][0]
        stop = entry if be else sig["sl"]
        if (dirn == 1 and c["low"] <= stop) or (dirn == -1 and c["high"] >= stop):
            if not be:
                sig["r"] -= sig["rem"]
            _close(sig, "BE" if be else "SL", now)
            return newly
        for k, tp in enumerate(sig["tps"]):
            if sig["hit"][k]:
                continue
            if (dirn == 1 and c["high"] >= tp) or (dirn == -1 and c["low"] <= tp):
                sig["hit"][k] = True
                sig["r"] += sig["w"][k] * sig["rm"][k]
                sig["rem"] -= sig["w"][k]
                newly.append(k + 1)
        if sig["rem"] <= 1e-9:
            _close(sig, "TP", now)
            return newly
        touched = (dirn == 1 and c["low"] <= entry) or (dirn == -1 and c["high"] >= entry)
        if 1 in newly and touched:
            _close(sig, "BE", now)
            return newly
        if sig["n"] >= sig.get("horizon", HORIZON):
            sig["r"] += sig["rem"] * dirn * (c["close"] - entry) / sig["risk"]
            _close(sig, "EXPIRED", now)
            return newly
    if sig["status"] == "open" and now - sig["t"] > MAX_AGE:
        sig["r"] += sig["rem"] * dirn * (sig["last_close"] - entry) / sig["risk"]
        _close(sig, "EXPIRED", now)
    return newly


def cost_r(sig):
    sp = SPREAD_EST.get(sig["sym"])
    return sp / sig["risk"] if sp else DEFAULT_COST_R


def net_r(sig):
    return sig["r"] - cost_r(sig)


def message(sig, newly):
    head = f"#{sig['id']} {sig['sym']} {sig['dir']} ({sig['name']})"
    tps = f"TP{','.join(map(str, newly))} hit. " if newly else ""
    res = f"Gross {sig['r']:+.2f}R | after est. spread {net_r(sig):+.2f}R"
    if sig["status"] == "open":
        tip = " Move your stop to breakeven now." if 1 in newly else ""
        return f"🎯 {head}\n{tps}Banked {sig['r']:+.2f}R so far.{tip}"
    o = sig["outcome"]
    if o == "SL":
        return f"🛑 {head}\nStop loss hit.\n{res}"
    if o == "BE":
        return (f"⚖️ {head}\n{tps}Price came back to entry, so the rest closed at breakeven.\n"
                f"Locked profit from the targets. {res}")
    if o == "TP":
        return f"🏆 {head}\n{tps}All targets hit.\n{res}"
    return f"⏱ {head}\nClosed after 8 hours at the market price.\n{res}"


def _line(label, rows):
    if not rows:
        return f"{label}: no closed signals yet"
    nets = [net_r(s) for s in rows]
    win = 100 * sum(1 for v in nets if v > 0) / len(nets)
    return (f"{label}: {len(rows)} closed | win {win:.0f}% | "
            f"avg {sum(nets) / len(nets):+.2f}R | total {sum(nets):+.1f}R")


def scoreboard(d, now):
    closed = [s for s in d["signals"] if s["status"] == "closed"]
    open_n = sum(1 for s in d["signals"] if s["status"] in ("open", "pending"))
    week = [s for s in closed if s["closed_t"] >= now - 7 * 86400]
    lines = ["📊 SCOREBOARD (net of estimated spread)",
             _line("Last 7 days", week), _line("All time", closed), ""]
    names = sorted({s["name"] for s in closed})
    if names:
        lines.append("By strategy (all time):")
        for n in names:
            lines.append("• " + _line(n, [s for s in closed if s["name"] == n]))
    lines.append(f"\nOpen now: {open_n}")
    lines.append("Assumes you entered at the alert price. Judge a strategy only after 100+ closed signals.")
    return "\n".join(lines)


def _pair(sym):
    return sym[3:] if sym.startswith("frx") else sym


def _hhmm(t):
    return _dt.datetime.fromtimestamp(t, EAT).strftime("%H:%M")


def _p(x):
    return f"{x:.2f}" if x >= 1000 else f"{x:.3f}" if x >= 20 else f"{x:.5f}"


def record_order(d, sym, name, s, now):
    """A pending stop order: it only becomes a trade if price reaches the entry."""
    record(d, sym, name, s, now)
    sig = d["signals"][-1]
    g = s["g"]
    sig.update(status="pending", pending=True, g=g, close_t=s["close_t"],
               valid_until=s["close_t"] + s["valid_bars"] * g,
               horizon=96 * g // 3600, aob=s.get("aob", ""))


def _cancel(sig, reason, now):
    sig["status"] = "cancelled"
    sig["reason"] = reason
    sig["closed_t"] = now


def _pending_step(sig, candles, now):
    ev = []
    dirn = 1 if sig["dir"] == "BUY" else -1
    for c in candles:
        if c["epoch"] <= sig["done_epoch"]:
            continue
        if c["epoch"] >= sig["valid_until"]:
            _cancel(sig, "it did not trigger within its validity window", now)
            ev.append("cancelled")
            return ev
        sig["done_epoch"] = c["epoch"]
        sig["last_close"] = c["close"]
        reached = c["high"] >= sig["entry"] if dirn == 1 else c["low"] <= sig["entry"]
        stopped = c["low"] <= sig["sl"] if dirn == 1 else c["high"] >= sig["sl"]
        if stopped and not reached:
            _cancel(sig, "price went through the stop level before the order triggered", now)
            ev.append("cancelled")
            return ev
        if reached:
            sig["status"] = "open"
            sig["trig_t"] = now
            ev.append("triggered")
            if stopped:                                   # both in one candle: assume the stop
                sig["r"] -= sig["rem"]
                _close(sig, "SL", now)
            elif (dirn == 1 and c["high"] >= sig["tps"][0]) or (dirn == -1 and c["low"] <= sig["tps"][0]):
                sig["hit"][0] = True
                sig["r"] += sig["w"][0] * sig["rm"][0]
                _close(sig, "TP", now)
            return ev
    if sig["status"] == "pending" and now - sig["t"] > MAX_PENDING_AGE:
        _cancel(sig, "the market closed before it triggered", now)
        ev.append("cancelled")
    return ev


def step(sig, candles, now):
    """Advance a pending or open signal. Returns (targets hit, events)."""
    events, newly = [], []
    if sig["status"] == "pending":
        events = _pending_step(sig, candles, now)
    if sig["status"] == "open":
        newly = update(sig, candles, now)
    return newly, events


def message_events(sig, newly, events):
    head = f"#{sig['id']} {sig['sym']} {sig['dir']} STOP ({sig['name']})"
    parts = []
    if "triggered" in events:
        parts.append(f"✅ {head}\nOrder triggered at {_p(sig['entry'])}. You are in the trade.\n"
                     f"Stop {_p(sig['sl'])} | Target {_p(sig['tps'][0])}")
    if sig["status"] == "cancelled":
        parts.append(f"🚫 {head}\nOrder cancelled: {sig['reason']}.\nNo trade was taken. Remove the pending order if it is still on your platform.")
    if sig["status"] == "closed":
        if sig["outcome"] == "TP":
            parts.append(f"🏆 {head}\nTarget hit (1:1).\nGross {sig['r']:+.2f}R | after est. spread {net_r(sig):+.2f}R")
        else:
            parts.append(message(sig, newly))
    return "\n\n".join(parts)


def _state(s):
    if s["status"] == "closed":
        return s["outcome"]
    return s["status"] if s["status"] in ("pending", "cancelled") else "open"


def _counts(rows):
    c = {}
    for s in rows:
        c[_state(s)] = c.get(_state(s), 0) + 1
    order = ("TP", "BE", "SL", "EXPIRED", "open", "pending", "cancelled")
    return " ".join(f"{ICON[k]}{c[k]}" for k in order if k in c) or "-"


def _closed_net(rows):
    return sum(net_r(s) for s in rows if s["status"] == "closed")


def _row(s):
    base = f"#{s['id']} {_pair(s['sym'])} {s['dir']} · {SHORT.get(s['name'], s['name'][:12])} · {_hhmm(s['t'])}"
    if s["status"] == "closed":
        return f"{base} → {ICON[s['outcome']]} {net_r(s):+.2f}R"
    if s["status"] == "cancelled":
        return f"{base} → 🚫 never entered"
    if s["status"] == "pending":
        return f"{base} → 📌 waiting for entry"
    return f"{base} → ⏳ in the trade ({s['r']:+.2f}R banked)"


def daily_report(d, since, now):
    sent = [s for s in d["signals"] if s["t"] > since]
    carry = [s for s in d["signals"] if s["t"] <= since
             and s["status"] in ("closed", "cancelled") and s.get("closed_t", 0) > since]
    day = _dt.datetime.fromtimestamp(now, EAT).strftime("%a %d %b")
    closed = [s for s in sent if s["status"] == "closed"]
    entered = [s for s in sent if s["status"] in ("open", "closed")]
    cancelled = [s for s in sent if s["status"] == "cancelled"]
    waiting = [s for s in sent if s["status"] == "pending"]
    lines = [f"🌙 END-OF-DAY REPORT, {day} (Kampala time)",
             f"Orders placed: {len(sent)} | Entered: {len(entered)} | Never entered: {len(cancelled)} | Waiting: {len(waiting)}",
             f"Trades closed: {len(closed)} | Still in the trade: {len(entered) - len(closed)}"]
    if closed:
        lines.append(_line("Result of closed trades (net of est. spread)", closed))
    if not sent:
        lines.append("\nNo orders were placed in this period.")
    else:
        lines.append("🏆 target hit  🛑 stop loss  ⏱ expired  ⏳ in the trade  📌 waiting  🚫 never entered")
        by_strat = {}
        for s in sent:
            by_strat.setdefault(s["name"], []).append(s)
        for n, g in sorted(by_strat.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"\n🧠 {SHORT.get(n, n)}: {len(g)} orders | {_counts(g)} | closed net {_closed_net(g):+.1f}R")
            groups = {}
            for s in g:
                groups.setdefault((s["sym"], s["dir"]), []).append(s)
            for (sym, dr), gg in sorted(groups.items(), key=lambda kv: -len(kv[1])):
                lines.append(f"   • {_pair(sym)} {dr}: {len(gg)} → {_counts(gg)} | {_closed_net(gg):+.1f}R")
        lines.append("\nAll orders:")
        lines += [_row(s) for s in sent]
    if carry:
        lines.append("\nEarlier orders that finished in this period:")
        lines += [_row(s) for s in carry]
    lines.append("\nR = multiples of each trade's risk. Open trades are reported when they finish.")
    text = "\n".join(lines)
    msgs, cur = [], ""
    for ln in text.split("\n"):
        if len(cur) + len(ln) + 1 > 3500:
            msgs.append(cur)
            cur = ""
        cur += ln + "\n"
    if cur.strip():
        msgs.append(cur)
    return msgs
