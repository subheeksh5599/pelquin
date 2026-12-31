"""The terminal debugger as a person uses it, on a real virtax cluster: the command, and lines typed into it. Ends in PASS or FAIL."""
import queue
import subprocess
import sys
import threading
import time
import traceback

from shop_on_virtax import APP, HERE, buy, check, failed, line_of, open_shop, sql  # noqa: I001, it finds pelquin
from pelquin.live import made, pelquin, vx

LINE = line_of("total = price")
COUNT = "SELECT count(*) FROM orders WHERE customer = 'mira'"


def left():
    return [len(vx(kind, "list").strip().splitlines()) - 1 for kind in ("machine", "point", "disk", "network")]


def debug(shop, pid, ask, lines):
    """Runs the command, has mira buy once it is set, types the lines, and gives back what was shown and mira's answer."""
    p = subprocess.Popen([sys.executable, "-m", "pelquin.terminal", shop, *ask, "--pid", pid], cwd=f"{HERE}/..", text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    answer = queue.Queue()

    def customer():
        for _ in range(300):
            try:
                if pelquin(shop, pid, "status")["state"] == "armed":
                    break
            except Exception:  # not in the program yet, or paused for the first capture
                pass
            time.sleep(0.2)
        answer.put(buy(shop, "mira"))
    threading.Thread(target=customer, daemon=True).start()
    shown, _ = p.communicate("".join(line + "\n" for line in lines), timeout=300)
    print("    | " + shown.replace("\n", "\n    | "), flush=True)
    return shown, answer.get(timeout=60), p.returncode


def main():
    live = made("network", "create", "--name", "live")["id"]
    shop, pid = open_shop(live)
    before = left()

    shown, answer, code = debug(shop, pid, [f"{APP}:{LINE}", "--if", "customer == 'mira'"],
                                ["try discount = Decimal('0.15') ; discount = Decimal('1.5') ; discount = 0", "w", "discount = Decimal('0.15')", "n", "b", "o", "q"])
    check("the command ends well", code == 0, code)
    check("mira's live request got its own answer", answer == 500, answer)
    check("without a change the function fails, as it did live", "as it is: raised CheckViolation" in shown)
    tried = {l.split(":")[0].strip(): l for l in shown.splitlines() if l.strip().startswith("discount = ") and ":" in l}
    check("the right discount works", "'total': '187.00'" in tried.get("discount = Decimal('0.15')", ""))
    check("a discount above 1 fails too", "raised CheckViolation" in tried.get("discount = Decimal('1.5')", ""))
    check("no discount works", "'total': '220.00'" in tried.get("discount = 0", ""))
    check("trying changes nothing in the copy one stands in", shown.split("has not changed.")[1].split("(copy)")[1].count("discount = Decimal('15')") == 1)
    check("a step back and then out ends with the order", shown.rstrip().count("the function returned {'order'") == 1)
    check("the live database has no order of mira's", sql(shop, COUNT) == "0", sql(shop, COUNT))
    check("nothing is left behind", left() == before, f"{before} before, {left()} after")

    shown, answer, code = debug(shop, pid, ["--error"], ["q"])
    check("--error stops at the error", code == 0 and "raised CheckViolation" in shown and "total = Decimal('-3080')" in shown)
    check("nothing is left behind after it", left() == before, f"{before} before, {left()} after")
    check("the live shop is not stopped", pelquin(shop, pid, "status")["state"] == "idle" and buy(shop, "ada") == 200)


try:
    main()
except Exception:
    traceback.print_exc()
    failed.append("it broke off")
print("FAIL: " + "; ".join(failed) if failed else "PASS", flush=True)
sys.exit(bool(failed))
