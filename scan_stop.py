import os, datetime
os.environ.setdefault("TG_TOKEN", "x")
os.environ.setdefault("TG_CHAT_ID", "1")
import deriv_signal_bot as b
import strategy
import zone
import stopentry
import track

stopentry.FRESH = 10 ** 9
TFS = {"H1": 3600, "H2": 7200, "H3": 10800, "H4": 14400}
found = 0
print(f"{'Pair':8}{'TF':>3}  {'Side':5}{'Place at':>11}{'Stop':>11}{'Target':>11}  {'Zone':14}Candle closed (UTC)")
for sym in zone.SYMBOLS:
    b.SYMBOL = sym
    strategy._cache.clear()
    try:
        for g in (300, 3600, 14400):
            strategy.candles(g)
    except Exception as e:
        print(f"{sym[3:]:8} data error: {e}")
        continue
    for tf, g in TFS.items():
        s = stopentry.analyse(g, "same")
        if s:
            found += 1
            closed = datetime.datetime.fromtimestamp(s["close_t"], datetime.timezone.utc).strftime("%d %b %H:%M")
            print(f"{sym[3:]:8}{tf:>3}  {s['dir']:5}{track._p(s['entry']):>11}{track._p(s['sl']):>11}{track._p(s['tp1']):>11}  {s['aob']:14}{closed}")
print(f"\n{found} setup(s) on the latest closed candles. Nothing was sent to Telegram." if found else "No setups on the latest closed candles right now. Nothing was sent to Telegram.")
