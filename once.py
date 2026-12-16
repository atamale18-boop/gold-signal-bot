import json, time, datetime
import requests
import deriv_signal_bot as b
import strategy
import zone
import stopentry
import track

SYMBOLS = zone.SYMBOLS
STOP_MODE = "same"            # "same": structure on the trading chart, "htf": one timeframe up
TFS = {"H1": 3600, "H2": 7200, "H3": 10800, "H4": 14400}
stopentry.FRESH = 900         # place an order up to 15 minutes after the candle closes
F = "last_sent.json"
try:
    state = json.load(open(F))
except Exception:
    state = {}
sd = track.load()


def tg(text):
    requests.post(f"https://api.telegram.org/bot{b.TG_TOKEN}/sendMessage",
                  json={"chat_id": b.TG_CHAT_ID, "text": text}, timeout=15)


def hhmm(ts):
    utc = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%H:%M")
    eat = datetime.datetime.fromtimestamp(ts, track.EAT).strftime("%H:%M")
    return f"{utc} UTC ({eat} Kampala)"


def fmt_order(name, s, live, sid):
    f = track._p
    buy = s["dir"] == "BUY"
    tf = name.split()[-1]
    return (
        "📌 PENDING ORDER SIGNAL\n\n"
        f"🔖 Signal #{sid}\n"
        f"{'🟢' if buy else '🔴'} {s['dir']} STOP on {b.SYMBOL} ({tf})\n\n"
        f"📍 Place {s['dir']} STOP at: {f(s['entry'])}\n"
        f"🛑 Stop Loss: {f(s['sl'])}\n"
        f"🏁 Take Profit: {f(s['tp1'])} (1:1)\n\n"
        f"🧭 Structure: {'bullish' if buy else 'bearish'}\n"
        f"🧩 Area of benefit: {s['aob']}\n"
        f"🕯 Long-wick rejection candle, closed {hhmm(s['close_t'])}\n"
        f"📈 Live price now: {f(live)}\n\n"
        f"⏳ Valid until {hhmm(s['close_t'] + s['valid_bars'] * s['g'])}.\n"
        f"🚫 Cancel it if price trades {'below' if buy else 'above'} {f(s['sl'])} before it triggers.\n\n"
        "⚠️ Signal only, nothing is executed automatically. This system is still unproven: do not risk real money on it.\n"
        "📋 The result will be tracked and reported."
    )


def update_open():
    live_sigs = [s for s in sd["signals"] if s["status"] in ("open", "pending")]
    for sym in sorted({s["sym"] for s in live_sigs}):
        try:
            b.SYMBOL = sym
            cs = b.get_candles(300)
        except Exception as e:
            print(sym, "tracking fetch error:", e)
            continue
        for sig in [s for s in live_sigs if s["sym"] == sym]:
            was = sig["status"]
            newly, events = track.step(sig, cs, time.time())
            if newly or events or (was != sig["status"] and sig["status"] == "closed"):
                tg(track.message_events(sig, newly, events))
                print("tracked", sig["id"], sig["status"], events, newly)


def run_symbol(sym):
    b.SYMBOL = sym
    strategy._cache.clear()
    last_bar = strategy.candles(300)[-1]["epoch"]
    if time.time() - last_bar > 15 * 60:
        print(sym, ": market closed / stale data")
        return
    live = None
    for tf, g in TFS.items():
        name = f"STOP {tf}"
        try:
            s = stopentry.analyse(g, STOP_MODE)
        except Exception as e:
            print(sym, name, "error:", e)
            continue
        if not s:
            continue
        key = f"{sym}|{name}|{s['dir']}|{s['close_t']}"
        if key in state:
            continue
        if live is None:
            live = b.live_price()
        beyond = live >= s["entry"] if s["dir"] == "BUY" else live <= s["entry"]
        broken = live <= s["sl"] if s["dir"] == "BUY" else live >= s["sl"]
        state[key] = time.time()
        if beyond or broken:
            print(sym, name, ": skipped, price already past the entry or the stop")
            continue
        tg(fmt_order(name, s, live, sd["next_id"]))
        track.record_order(sd, sym, name, s, time.time())
        print(sym, name, ": ORDER", s["dir"], s["aob"])


now = datetime.datetime.fromtimestamp(time.time(), datetime.timezone.utc)
today = now.strftime("%Y-%m-%d")

try:
    update_open()
except Exception as e:
    print("tracking error:", e)

if now.hour >= 6 and state.get("alive") != today:
    tg(f"✅ Bot is alive. Scanning {len(SYMBOLS)} forex pairs on H1, H2, H3 and H4 for your stop-entry setups, every hour.\n"
       "Pairs: " + ", ".join(s[3:] for s in SYMBOLS))
    tg(track.scoreboard(sd, time.time()))
    state["alive"] = today

if now.hour >= 21 and state.get("eod") != today:
    for m in track.daily_report(sd, state.get("eod_ts", time.time() - 24 * 3600), time.time()):
        tg(m)
    state["eod"] = today
    state["eod_ts"] = time.time()

if now.minute < 20:
    for sym in SYMBOLS:
        try:
            run_symbol(sym)
        except Exception as e:
            print(sym, "error:", e)
    print("scan finished:", len(SYMBOLS), "pairs")
else:
    print("outside the hourly scan window (first 20 minutes of each hour)")

json.dump(state, open(F, "w"))
track.save(sd)
