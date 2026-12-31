"""Two things that go wrong late, on a real virtax cluster with the shop and its database on two machines.

    python3 tests/long_on_virtax.py [MINUTES]

A capture that virtax refuses at the breakpoint must cost the live request nothing but time. And a developer who stays at
the line for MINUTES (11) must still be able to finish the order, over the connection that was open at the capture.
Ends in PASS or FAIL.
"""
import queue
import sys
import threading
import time

from shop_on_virtax import buy, check, once_armed, run  # noqa: I001, it records what is made, so that it can be removed
import two_on_virtax as two
from terminal_on_virtax import left
from pelquin import live as virtax, together
from pelquin.dap import Virtax

MINUTES = float(sys.argv[1]) if len(sys.argv) > 1 else 11
COUNT = "SELECT count(*) FROM orders WHERE customer = 'mira'"


def main():
    live = two.Live()
    before = left()
    machine = Virtax(live.shop, live.pid, live.copies, "late", [live.database])
    machine.prepare()
    ready = left()

    def hit():
        """Sets the breakpoint and returns when mira's request stands at it, with the queue her answer comes in."""
        answer = queue.Queue()
        machine.ask("break", two.WHERE, "--if", "customer == 'mira'")
        threading.Thread(target=lambda: answer.put(once_armed(live.shop, live.pid, lambda: buy(live.shop, "mira"))), daemon=True).start()
        machine.ask("wait", "--timeout", "20")
        return answer

    real = together.capture
    together.capture = lambda m, name: real("mch_00000000000000000000" if m == live.database else m, name)
    answer = hit()
    try:
        machine.copy()
        said = None
    except virtax.Failed as error:
        said = str(error)
    finally:
        together.capture = real
    check("a capture that virtax refuses is reported", bool(said), said)
    check("the capture that virtax did take is removed", left() == ready, f"{ready} before, {left()} after")
    check("mira's live request got its own answer all the same", answer.get(timeout=30) == 500)
    check("the live shop goes on", buy(live.shop, "ada") == 200)
    if machine.ask("status")["state"] != "idle":
        try:
            machine.ask("disarm")
        except virtax.Failed:
            pass

    answer = hit()
    session, clean = machine.copy()
    try:
        check("the next breakpoint works", session.view()["at"]["line"] == two.LINE and answer.get(timeout=30) == 500)
        stopped = time.monotonic()
        while time.monotonic() - stopped < MINUTES * 60:
            time.sleep(20)
            print(f"  {(time.monotonic() - stopped) / 60:.1f} minutes at the line, live shop answers {buy(live.shop, 'ada')}", flush=True)
        session.change("discount", "Decimal('0.15')")
        end = session.step("out")
        check(f"after {(time.monotonic() - stopped) / 60:.0f} minutes at the line the order ends, across both copies",
              "187.00" in str(end.get("outcome")), end.get("outcome"))
        check("the live database has no order of mira's", two.sql(live.database, COUNT) == "0")
    finally:
        clean()
        machine.forget()
    check("nothing is left behind", left() == before, f"{before} before, {left()} after")


run(main)
