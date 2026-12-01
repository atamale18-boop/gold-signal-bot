

import datetime as _dt

EAT = _dt.timezone(_dt.timedelta(hours=3))
SHORT = {"EMA 10/23 cross (M5)": "EMA cross", "VWAP + EMA 10/23": "VWAP+EMA",
         "SCALP pullback": "Scalp", "SMC zones + structure": "SMC zones",
         "SMC PRO": "SMC PRO"}


def _pair(sym):
    return sym[3:] if sym.startswith("frx") else sym


def _hhmm(t):
    return _dt.datetime.fromtimestamp(t, EAT).strftime("%H:%M")


def _row(s):
    base = f"#{s['id']} {_pair(s['sym'])} {s['dir']} · {SHORT.get(s['name'], s['name'][:12])} · {_hhmm(s['t'])}"
    if s["status"] == "closed":
        icon = {"SL": "🛑", "TP": "🏆", "EXPIRED": "⏱"}[s["outcome"]]
        return f"{base} → {icon} {net_r(s):+.2f}R"
    return f"{base} → ⏳ open ({s['r']:+.2f}R banked)"


def daily_report(d, since, now):
    sent = [s for s in d["signals"] if s["t"] > since]
    carry = [s for s in d["signals"] if s["t"] <= since
             and s["status"] == "closed" and s.get("closed_t", 0) > since]
    day = _dt.datetime.fromtimestamp(now, EAT).strftime("%a %d %b")
    closed = [s for s in sent if s["status"] == "closed"]
    still_open = [s for s in sent if s["status"] == "open"]
    head = [f"🌙 END-OF-DAY REPORT, {day} (Kampala time)",
            f"Signals sent: {len(sent)} | Closed: {len(closed)} | Still open: {len(still_open)}"]
    if closed:
        head.append(_line("Day result (net of est. spread)", closed))
    if closed:
        head.append("\nBy strategy:")
        for n in sorted({s["name"] for s in closed}):
            g = [s for s in closed if s["name"] == n]
            nets = [net_r(s) for s in g]
            head.append(f"• {SHORT.get(n, n)}: {len(g)} closed | "
                        f"win {100 * sum(v > 0 for v in nets) / len(nets):.0f}% | total {sum(nets):+.1f}R")
    if not sent:
        head.append("\nNo signals were sent in this period.")
    lines = []
    if sent:
        lines.append("\nAll signals:")
        lines += [_row(s) for s in sent]
    if carry:
        lines.append("\nEarlier signals that finished in this period:")
        lines += [_row(s) for s in carry]
    lines.append("\nR = multiples of each trade's risk. Open signals keep being tracked and are reported when they finish.")
    text = "\n".join(head + lines)
    msgs, cur = [], ""
    for ln in text.split("\n"):
        if len(cur) + len(ln) + 1 > 3500:
            msgs.append(cur); cur = ""
        cur += ln + "\n"
    if cur.strip():
        msgs.append(cur)
    return msgs
