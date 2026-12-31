"""A real VS Code window on a real virtax cluster: its own buttons, step back among them. Ends in PASS or FAIL.

    python3 tests/window_on_virtax.py VSCODE    VS Code's program; on a machine without a screen it needs xvfb-run
"""
import os
import shutil
import sys

from shop_on_virtax import check, line_of, made, open_shop, run, say, sql  # noqa: I001, it records what is made, so that it can be removed
from editor_on_virtax import COUNT, left
from window import debug_in_a_window, judge

CODE = sys.argv[1] if len(sys.argv) > 1 else os.environ["VSCODE"]
BUY = "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8000/checkout?customer=mira&product=desk', method='POST'), timeout=60)"


def main():
    shop, pid = open_shop(made("network", "create", "--name", "live")["id"])
    before = left()
    line = line_of("total = price")
    report = debug_in_a_window(CODE, {"machine": shop, "pid": int(pid)}, line, ["vx", "machine", "exec", shop, "--", "python", "-c", BUY], back=True,
                               before=("xvfb-run", "-a") if shutil.which("xvfb-run") else ())
    say(f"VS Code {report.get('version')}: " + ", ".join(f"{s['name']} at line {s['line']}" for s in report["steps"]))
    for text in report["messages"]:
        say("  it was told: " + text)
    judge(report, line, back=True)
    check("the window went where it should, one step back included", True)
    check("the live database has no order of mira's", sql(shop, COUNT) == "0")
    check("nothing is left behind", left() == before, f"{before} before, {left()} after")


if __name__ == "__main__":
    run(main)
