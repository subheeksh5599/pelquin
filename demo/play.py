"""Plays a recorded terminal session at the speed it had: python3 demo/play.py demo/pelquin.cast [longest pause in seconds]"""
import json
import sys
import time

with open(sys.argv[1]) as f:
    head, *events = map(json.loads, f)
longest = float(sys.argv[2]) if len(sys.argv) > 2 else None
sys.stdout.write("\x1b[2J\x1b[H")
last = 0
for at, _, text in events:
    pause = at - last
    time.sleep(pause if longest is None else min(pause, longest))
    last = at
    sys.stdout.write(text)
    sys.stdout.flush()
print()
