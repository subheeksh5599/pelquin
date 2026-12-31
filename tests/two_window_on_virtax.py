"""A real VS Code window with `"with"`: the shop on one machine, its database on another. On a real virtax cluster. Ends in PASS or FAIL.

    python3 tests/two_window_on_virtax.py VSCODE    VS Code's program; on a machine without a screen it needs xvfb-run

Both machines are copied when mira's order reaches the line. In the window her discount is put right, a step is taken, taken
back and taken again, and the order ends, over the connection between the two copies.
"""
import os
import shutil
import sys
import threading
import time

from shop_on_virtax import buy, check, gone, inside, run, say, vx  # noqa: I001, it records what is made, so that it can be removed
import two_on_virtax as two
from terminal_on_virtax import COUNT, left
from window import debug_in_a_window, judge

CODE = sys.argv[1] if len(sys.argv) > 1 else os.environ["VSCODE"]
BUY = """
import urllib.error, urllib.request
try: status = urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/checkout?customer=mira&product=desk', method='POST'), timeout=60).status
except urllib.error.HTTPError as e: status = e.code
open('/tmp/mira', 'w').write(str(status))
"""


def main():
    live = two.Live()
    say(f"the shop is open; shop and database are {live.old}")
    before = left()
    seen, over = set(), threading.Event()

    def watch():
        """The names of all machines there are while the window works."""
        while not over.wait(1):
            try:
                seen.update(l.split()[1] for l in vx("machine", "list").splitlines()[1:])
            except Exception as error:
                say(f"  the list of machines was not to be had: {error}")
    side = threading.Thread(target=watch)
    side.start()
    try:
        report = debug_in_a_window(CODE, {"machine": live.shop, "pid": int(live.pid), "with": [live.database]}, two.LINE,
                                   ["vx", "machine", "exec", live.shop, "--", "python", "-c", BUY], back=True,
                                   before=("xvfb-run", "-a") if shutil.which("xvfb-run") else ())
    finally:
        over.set()
        side.join()
    say(f"VS Code {report.get('version')}: " + ", ".join(f"{s['name']} at line {s['line']}" for s in report["steps"]))
    for text in report["messages"]:
        say("  it was told: " + text)
    for step in report["steps"]:
        say(f"  {step['name']}: {step['values']}")
    say(f"machines there were: {sorted(seen)}")
    try:
        judge(report, two.LINE, back=True)
        check("the window went where it should, one step back included, and the order ended in the copies", True)
    except (AssertionError, KeyError) as error:
        check("the window went where it should, one step back included, and the order ended in the copies", False, error)
    copies = {n for n in seen if n.startswith("pelquin-")}
    check("both machines were copied", any(n.endswith("-0") for n in copies) and any(n.endswith("-1") for n in copies), sorted(copies))
    stopped = next((s["values"] for s in report["steps"] if s["name"] == "stopped"), {})
    check("the shop's copy holds its connection to the other machine", f"host={live.old[1]}" in stopped.get("db", ""), stopped.get("db"))
    check("mira's live request got its own answer", inside(live.shop, "cat", "/tmp/mira").strip() == "500")
    check("the live database has no order of mira's", two.sql(live.database, COUNT) == "0", two.sql(live.database, COUNT))
    ended = time.monotonic()  # the adapter goes on removing copies when the window is closed already
    while left() != before and time.monotonic() - ended < 60:
        time.sleep(1)
    check("nothing is left behind", left() == before, f"{before} before, {left()} after {time.monotonic() - ended:.0f} s")
    if left() != before:
        for kind in ("machine", "point", "disk", "network"):
            say(vx(kind, "list"))
    check("Pelquin has left the live shop, which goes on", gone(live.shop) and buy(live.shop, "ada") == 200)


if __name__ == "__main__":
    run(main)
