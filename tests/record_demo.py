"""Records a real session of the terminal debugger on a virtax cluster, as demo/pelquin.cast (asciicast, version 2).

Every character is what the programs wrote, at the time they wrote it. The commands are typed by this script.
"""
import faulthandler
import json
import os
import pty
import re
import select
import subprocess
import threading
import time

from shop_on_virtax import HERE, check, once_armed, run, say  # noqa: I001, it finds pelquin
import two_on_virtax as two
from pelquin.live import vx

OUT = f"{HERE}/../demo/pelquin.cast"
COUNT = '''vx machine exec $DATABASE -- psql -U postgres -h /run/postgresql shop -c "SELECT count(*) FROM orders WHERE customer = 'mira'"'''
ORDER = """import sys, urllib.request as u, urllib.error as e
try: print(u.urlopen(u.Request('http://127.0.0.1:8000/checkout?customer=%s&product=%s' % tuple(sys.argv[1:]), method='POST'), timeout=60).read().decode())
except e.HTTPError as x: print('HTTP', x.code, x.read().decode())
"""
BUY = "vx machine exec $SHOP -- python /order.py mira desk"
TYPED = ["try discount = Decimal('0.15') ; discount = Decimal('1.5') ; discount = 0", "discount = Decimal('0.15')", "n", "b", "n", "o", "q"]


class Cast:
    def __init__(self):
        self.begun, self.events = time.monotonic(), []

    def out(self, text):
        self.events.append([round(time.monotonic() - self.begun, 3), "o", text.replace("\r\n", "\n").replace("\n", "\r\n")])

    def type(self, text):
        for c in text:
            self.out(c)
            time.sleep(0.04)

    def prompt(self, text):
        self.out("\x1b[1;32m$\x1b[0m ")
        time.sleep(0.8)
        self.type(text)
        self.out("\n")

    def command(self, text):
        """Shows a command and runs exactly that."""
        self.prompt(text)
        self.out(subprocess.run(text, shell=True, executable="/bin/bash", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout)


def main():
    faulthandler.dump_traceback_later(300, exit=True)  # say where it is stuck instead of using up the time of a CI job
    live = two.Live()
    shop, pid = live.shop, live.pid
    vx("machine", "fs", "write", shop, "/order.py", data=ORDER.encode())
    os.environ["SHOP"], os.environ["DATABASE"] = shop, live.database
    os.chdir(f"{HERE}/..")
    cast = Cast()
    cast.out("\x1b[2m# A live shop on virtax, with its database on a second machine. Checkout fails for one customer, mira.\x1b[0m\n")
    cast.command(BUY)
    if "HTTP 500" not in cast.events[-1][2]:
        raise SystemExit(f"FAIL: her first order should fail with HTTP 500: {cast.events[-1][2]}")
    debug = f"""python3 -m pelquin.terminal $SHOP {two.WHERE} --if "customer == 'mira'" --with $DATABASE{"" if pid == "1" else f" --pid {pid}"}"""
    cast.out("\x1b[2m# Once the breakpoint is set, she tries again from another terminal. Her answer goes to mira.txt.\x1b[0m\n")
    cast.prompt(debug)
    side = threading.Thread(target=lambda: once_armed(shop, pid, lambda: (time.sleep(2), subprocess.run(BUY + " > mira.txt", shell=True, stdin=subprocess.DEVNULL))))
    side.start()
    screen, inner = pty.openpty()
    program = subprocess.Popen(["bash", "-c", debug], stdin=inner, stdout=inner, stderr=inner, start_new_session=True)
    os.close(inner)
    todo, seen, end = list(TYPED), "", time.monotonic() + 150
    while time.monotonic() < end:
        if select.select([screen], [], [], 0.2)[0]:
            try:
                data = os.read(screen, 65536)
            except OSError:  # the program has ended
                break
            if not data:
                break
            text = data.decode(errors="replace")
            cast.out(text)
            seen += text
        elif seen.endswith("(copy) ") and todo:
            time.sleep(2.5)  # time to read
            seen = ""
            for c in todo.pop(0):
                os.write(screen, c.encode())
                time.sleep(0.04)
                if select.select([screen], [], [], 2)[0]:
                    cast.out(os.read(screen, 100).decode())
            os.write(screen, b"\n")
    say(f"the session ended, {len(todo)} lines not typed; the last it showed: {seen[-200:]!r}")
    try:
        program.wait(60)
    except subprocess.TimeoutExpired:
        program.terminate()
    side.join(60)
    cast.out("\x1b[2m# What the live shop told her meanwhile, and what is in its database:\x1b[0m\n")
    cast.command("cat mira.txt")
    cast.command(COUNT)
    os.unlink("mira.txt")
    with open(OUT, "w") as f:
        f.write(json.dumps({"version": 2, "width": 120, "height": 40, "title": "Pelquin on virtax"}) + "\n")
        f.writelines(json.dumps(e) + "\n" for e in cast.events)
    shown = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", "".join(e[2] for e in cast.events))
    say(f"recorded {cast.events[-1][0]:.0f} s")
    check("the session shows the fix working and every line was typed", not todo and "'total': '187.00'" in shown and "raised CheckViolation" in shown)
    print("===CAST\n" + open(OUT).read() + "===END", flush=True)


run(main)
