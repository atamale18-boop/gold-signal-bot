import os, sys, time, datetime
os.environ.setdefault("TG_TOKEN", "x")
os.environ.setdefault("TG_CHAT_ID", "1")
import deriv_signal_bot as b
import strategy
import zone


def dec(x):
    return 2 if x >= 1000 else 3 if x >= 20 else 5


def check():
    for sym in zone.SYMBOLS:
        b.SYMBOL = sym
        try:
            n = len(b.get_candles(3600))
            print(f"{sym:11} OK ({n} H1 candles)")
        except Exception as e:
            print(f"{sym:11} NOT AVAILABLE: {e}")


def scan():
    zone.FRESH = 10 ** 9
    found = 0
    print(f"{'Pair':8}{'TF':>3}  {'Dir':5}{'Pattern':15}{'Entry':>10}{'Stop':>10}{'Target':>10}  Candle closed (UTC)")
    for sym in zone.SYMBOLS:
        b.SYMBOL = sym
        strategy._cache.clear()
        try:
            strategy.candles(300), strategy.candles(3600), strategy.candles(14400)
        except Exception as e:
            print(f"{sym[3:]:8} data error: {e}")
            continue
        for name, fn in zone.STRATEGIES.items():
            try:
                s = fn()
            except Exception as e:
                print(sym[3:], name, "error:", e)
                continue
            if s:
                found += 1
                d = dec(s["entry"])
                closed = datetime.datetime.fromtimestamp(s["close_t"], datetime.timezone.utc).strftime("%d %b %H:%M")
                print(f"{sym[3:]:8}{name[-2:]:>3}  {s['dir']:5}{s['pattern']:15}{s['entry']:>10.{d}f}"
                      f"{s['sl']:>10.{d}f}{s['tp1']:>10.{d}f}  {closed}")
    if not found:
        print("No setups on the latest closed candles right now.")
    else:
        print(f"\n{found} setup(s). These are on the latest closed candles, so older ones may already have moved.")


if __name__ == "__main__":
    check() if "--check" in sys.argv else scan()
