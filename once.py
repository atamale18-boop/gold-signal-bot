import json, time, datetime
import requests
import deriv_signal_bot as b
import strategy
import zone
import track

SYMBOLS = zone.SYMBOLS
F = "last_sent.json"
try:
    state = json.load(open(F))
except Exception:
    state = {}
sd = track.load()


def tg(text):
    requests.post(f"https://api.telegram.org/bot{b.TG_TOKEN}/sendMessage",
                  json={"chat_id": b.TG_CHAT_ID, "text": text}, timeout=15)


def decimals(x):
    return 2 if x >= 1000 else 3 if x >= 20 else 5


def fmt_zone(name, s, live, sid):
    d = decimals(s["entry"])
    f = lambda v: f"{v:.{d}f}"
    buy = s["dir"] == "BUY"
    tf = name.split()[-1]
    return (
        "🎯 BIAS + ZONE SIGNAL\n\n"
        f"🔖 Signal #{sid}\n"
        f"{'🟢' if buy else '🔴'} Direction: {s['dir']}\n"
        f"📊 Pair: {b.SYMBOL} ({tf})\n\n"
        f"🧭 Bias: {s['bias']} (higher timeframe structure)\n"
        f"🧩 Setup: {s['setup']} + {s['pattern']}\n"
        f"💰 Entry: {f(s['entry'])}\n"
        f"🛑 Stop Loss: {f(s['sl'])} (beyond the wick)\n"
        f"🏁 Take Profit: {f(s['tp1'])} (1:1)\n\n"
        f"📍 Live price: {f(live)}\n"
        f"⏳ Act within 15 minutes of the {tf} candle close.\n\n"
        "⚠️ Signal only. Verify before trading; nothing is executed automatically.\n"
        "📋 The result will be tracked and reported."
    )


def update_open():
    open_sigs = [s for s in sd["signals"] if s["status"] == "open"]
    for sym in sorted({s["sym"] for s in open_sigs}):
        try:
            b.SYMBOL = sym
            cs = b.get_candles(300)
        except Exception as e:
            print(sym, "tracking fetch error:", e)
            continue
        for sig in [s for s in open_sigs if s["sym"] == sym]:
            was_open = sig["status"] == "open"
            newly = track.update(sig, cs, time.time())
            if newly or (was_open and sig["status"] == "closed"):
                tg(track.message(sig, newly))
                print("tracked", sig["id"], sig["status"], newly)


def run_symbol(sym):
    b.SYMBOL = sym
    strategy._cache.clear()
    last_bar = strategy.candles(300)[-1]["epoch"]
    if time.time() - last_bar > 15 * 60:
        print(sym, ": market closed / stale data")
        return
    live = None
    for name, fn in zone.STRATEGIES.items():
        try:
            s = fn()
        except Exception as e:
            print(sym, name, "error:", e)
            continue
        if not s:
            continue
        key = f"{sym}|{name}|{s['dir']}"
        if time.time() - state.get(key, 0) < b.COOLDOWN:
            print(sym, name, ": cooldown")
            continue
        if live is None:
            live = b.live_price()
        if abs(live - s["entry"]) / s["risk"] < 0.3:
            tg(fmt_zone(name, s, live, sd["next_id"]))
            track.record(sd, sym, name, s, time.time())
            state[key] = time.time()
            print(sym, name, ": SENT", s["dir"], s["pattern"])
        else:
            print(sym, name, ": price moved away")


now = datetime.datetime.fromtimestamp(time.time(), datetime.timezone.utc)
today = now.strftime("%Y-%m-%d")

try:
    update_open()
except Exception as e:
    print("tracking error:", e)

if now.hour >= 6 and state.get("alive") != today:
    tg(f"✅ Bot is alive. Scanning {len(SYMBOLS)} forex pairs on H1, H2, H3 and H4 every hour.\n"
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
