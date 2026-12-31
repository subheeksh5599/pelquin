"""Where the wait of a live request comes from: the capture itself, or the copy that is made after it.

On a host that is itself a virtual machine, as GitHub's are, virtax does not put a machine's memory back in its
processors' sight after a capture (worker/vmm/src/vm/refill.rs), so the machine is slow for a while after it.
Measures, and passes when the numbers could be taken. The requests are timed from a machine that is never captured.
"""
import threading
import time

from on_virtax import capture, copy, open_shop, run, say, vx


def during(load, seconds, do):
    result = {}
    side = threading.Thread(target=lambda: result.update(load(seconds)))
    side.start()
    time.sleep(3)
    marks = []

    def mark(what):
        marks.append((round(time.time(), 3), what))

    do(mark)
    side.join()
    say(f"  marks {marks}")
    say(f"  requests {result}")


def main():
    shop, pid, load, copy_net = open_shop()
    say(f"nothing else going on: {load(8)}")

    for i in range(3):
        def only(mark):
            mark("capture")
            point = capture(shop, f"only-{i}")
            mark("capture answered")
            vx("point", "wait", point)
            mark("point ready")
        say(f"capture alone, {i + 1} of 3")
        during(load, 12, only)

    for i in range(3):
        def both(mark):
            mark("capture")
            point = capture(shop, f"both-{i}")
            mark("capture answered")
            there = copy(point, f"both-{i}", copy_net)
            mark("copy runs")
            vx("machine", "stop", there, "--force", "--wait")
            vx("machine", "remove", there, "--disks", "all")
            mark("copy removed")
        say(f"capture and copy, {i + 1} of 3")
        during(load, 25, both)


run(main)
