"""50 requests a second to the live shop, first alone, then with a breakpoint every two seconds.

There is no virtax here. Each stopped request is let go after HOLD seconds, which stands in for the time a capture takes.
"""
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from test_breakpoint import APP, TOTAL, ask, buy

RATE, SECONDS, HOLD = 50, 20, 0.15


def round_of(with_breakpoints):
    took, bad, stops, over = [], [], [], threading.Event()

    def one():
        t = time.perf_counter()
        try:
            status = buy("ada")[0]
        except Exception as error:
            status = type(error).__name__
        took.append(time.perf_counter() - t)
        if status != 200:
            bad.append(status)

    def stopper():
        while not over.wait(2):
            try:
                ask("break", f"{APP}:{TOTAL}")
                ask("wait", "--timeout", "5")
                time.sleep(HOLD)
                ask("release")
                stops.append(1)
            except AssertionError as error:
                if over.is_set() and "no request reached the line" in str(error):  # it was set after the last customer
                    ask("disarm")
                else:
                    bad.append(str(error))
                return

    side = threading.Thread(target=stopper)
    if with_breakpoints:
        side.start()
    with ThreadPoolExecutor(64) as pool:
        start = time.perf_counter()
        for i in range(RATE * SECONDS):
            time.sleep(max(0, start + i / RATE - time.perf_counter()))
            pool.submit(one)
    over.set()
    if with_breakpoints:
        side.join()
    took.sort()
    return {"requests": len(took), "not answered well": len(bad), "stops": len(stops),
            "middle_ms": round(took[len(took) // 2] * 1000, 1), "p99_ms": round(took[int(len(took) * .99)] * 1000, 1),
            "slowest_ms": round(took[-1] * 1000, 1)}


result = {"alone": round_of(False), "with breakpoints": round_of(True)}
print(json.dumps(result, indent=2))
sys.exit(any(r["not answered well"] or r["slowest_ms"] >= 500 for r in result.values()) or not result["with breakpoints"]["stops"])
