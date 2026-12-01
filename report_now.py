import time
import track

d = track.load()
for m in track.daily_report(d, time.time() - 24 * 3600, time.time()):
    print(m)
    print("=" * 30)
