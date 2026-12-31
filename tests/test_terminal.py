"""The terminal debugger against the real shop in Docker. Run with `python3 tests/test_terminal.py`; it needs Docker.

Nothing is copied here: the one shop is told to "hold". Step back and `try` need copies, and are tested on virtax.
"""
import contextlib
import io
import os
import sys
import threading
import time
from unittest import mock

import test_dap
from test_dap import TOTAL, DockerShop, docker
from pelquin import terminal

SHOP = f"pelquin-terminal-{os.getpid()}"
BUY = """
import urllib.request as u, urllib.error as e
try: print(u.urlopen(u.Request('http://127.0.0.1:8000/checkout?customer=mira&product=desk', method='POST'), timeout=60).read().decode())
except e.HTTPError as x: print(x.read().decode())"""


class Shop(DockerShop):
    def value(self, expression):
        return self.ask("value", expression)["value"]


def debug(lines):
    """Types the lines at the breakpoint and gives back what was shown, and the answer mira got."""
    machine, answer, shown = Shop(SHOP, 1, None, None), [], io.StringIO()

    def customer():
        while machine.ask("status")["state"] != "armed":
            time.sleep(0.1)
        answer.append(docker("exec", SHOP, "python", "-c", BUY).stdout)

    side = threading.Thread(target=customer)
    side.start()
    with contextlib.redirect_stdout(shown), mock.patch("builtins.input", side_effect=[*lines, EOFError]):
        terminal.run(machine, ["break", f"/srv/shop/app.py:{TOTAL}", "--if", "customer == 'mira'"], "a request",
                     lambda path: docker("exec", SHOP, "cat", path).stdout)
    side.join()
    return shown.getvalue(), answer[0]


def main():
    shown, answer = debug(["p price * 2", "nonsense", "p nothing_here", "fake db.fileno = 7", "p db.fileno()", "p delattr(db, 'fileno')", "discount = Decimal('0.15')", "n", "o", "c"])
    for text in (f"-> {TOTAL:4}      total = price", "discount = Decimal('15')", "  Decimal('440')", "NameError", "step over", "db.fileno gives 7 in this copy",
                 "discount = Decimal('0.15')", "total = Decimal('187.00')", "the function returned {'order':", "has run to its end"):
        assert text in shown, (text, shown)
    assert "187.00" in answer, answer
    shown, answer = debug(["o", "q"])
    assert "the function raised CheckViolation" in shown and "CheckViolation" in answer, (shown, answer)
    assert terminal.CHANGE.match("a == 1") is None and terminal.CHANGE.match("total = 'a = b'").groups() == ("total", "'a = b'")
    print("PASS")


if __name__ == "__main__":
    started = docker("run", "-d", "--rm", "--name", SHOP, "--memory", "1g", "--cap-add", "SYS_PTRACE", "--network", "none", "-e", "PYTHONDONTWRITEBYTECODE=1", test_dap.IMAGE)
    if started.returncode:
        sys.exit(started.stderr)
    try:
        for _ in range(100):
            if docker("exec", SHOP, "python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/', timeout=1)").returncode == 0:
                break
            time.sleep(0.1)
        test_dap.ask(SHOP, "break", f"/srv/shop/app.py:{TOTAL}")
        test_dap.ask(SHOP, "disarm")
        main()
    finally:
        docker("stop", "-t", "1", SHOP)
