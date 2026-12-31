"""Pelquin through its debug adapter, as VS Code uses it, on a real virtax cluster. Ends in PASS or FAIL."""
import queue
import sys
import threading
import traceback

from shop_on_virtax import buy, check, failed, open_shop, say, sql  # noqa: I001, it finds pelquin
from pelquin.live import made, pelquin, vx
from test_dap import TOTAL, Editor

COUNT = "SELECT count(*) FROM orders WHERE customer = 'mira'"


def left():
    """How many machines, points and disks there are."""
    return [len(vx(kind, "list").strip().splitlines()) - 1 for kind in ("machine", "point", "disk")]


def main():
    live, copies = (made("network", "create", "--name", n)["id"] for n in ("live", "copies"))
    shop, pid = open_shop(live)
    before = left()

    editor = Editor(sys.executable, "-m", "pelquin.dap")
    _, breakpoints = editor.begin(shop, {"line": TOTAL, "condition": "customer == 'mira'"}, pid=int(pid), network=copies)
    check("the editor sets the breakpoint", breakpoints == [{"verified": True, "line": TOTAL}], breakpoints)
    check("another customer is not stopped", buy(shop, "ada") == 200 and editor.events.empty())
    answer = queue.Queue()
    threading.Thread(target=lambda: answer.put(buy(shop, "mira")), daemon=True).start()
    editor.expect("stopped")
    check("the live request got its own answer", answer.get(timeout=60) == 500)
    check("the editor stands at the line", editor.where() == ("checkout", TOTAL), editor.where())
    check("it shows the wrong discount", editor.values()["discount"] == "Decimal('15')", editor.values()["discount"])
    editor.ok("setVariable", variablesReference=1, name="discount", value="Decimal('0.15')")
    editor.go("next")
    check("a step works out the right total", editor.values()["total"] == "Decimal('187.00')", editor.values()["total"])
    back = editor.go("stepBack")
    values = editor.values()
    check("a step back returns to the line, before the total was worked out", back == ("checkout", TOTAL) and "total" not in values, back)
    check("the value that was changed before the step is still changed", values["discount"] == "Decimal('0.15')", values["discount"])
    editor.go("next")
    editor.ok("continue", threadId=1)
    editor.expect("terminated")
    check("the live database has no order of mira's", sql(shop, COUNT) == "0", sql(shop, COUNT))
    editor.end()
    check("no copy, point or disk is left", left() == before, f"{before} before, {left()} after")
    if editor.output:
        say("the adapter said: " + " | ".join(t.strip() for t in editor.output))

    editor = Editor(sys.executable, "-m", "pelquin.dap")
    editor.begin(shop, {"line": TOTAL}, pid=int(pid), network=copies)
    editor.end()
    check("closing the editor early takes the breakpoint back", pelquin(shop, pid, "status")["state"] == "idle" and buy(shop, "ada") == 200)


try:
    main()
except Exception:
    traceback.print_exc()
    failed.append("it broke off")
print("FAIL: " + "; ".join(failed) if failed else "PASS", flush=True)
sys.exit(bool(failed))
