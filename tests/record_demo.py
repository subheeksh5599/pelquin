"""Records what the demo video shows, on a real virtax cluster, in /tmp/recording. Needs ffmpeg, Xvfb and openbox; $VSCODE is VS Code.

terminal.cast  a session of the terminal debugger (asciicast, version 2). Every character is what the programs wrote, at the
               time they wrote it. The commands are typed by this script.
orders.jsonl   what customers saw meanwhile, a line each second: 20 orders a second, sent from a machine that is never captured
window.mp4     the screen while a real VS Code window debugs another order, on the same live machines
marks.json     when each of them began, and when the window stopped where
"""
import faulthandler
import json
import os
import pty
import re
import select
import subprocess
import shutil
import sys
import tempfile
import threading
import time

from shop_on_virtax import HERE, check, once_armed, run, say  # noqa: I001, it finds pelquin
import two_on_virtax as two
from pelquin.live import inside, vx
from window import debug_in_a_window, judge

OUT = os.environ.get("RECORDING", "/tmp/recording")
SCREEN = ":77"
# Orders from ada and ben. A line each second: how many were answered in it, how many failed, and the longest that one of them took.
ORDERS = """import collections, json, sys, threading, time, urllib.request
host, rate, seen, lock = sys.argv[1], 20, collections.defaultdict(lambda: [0, 0, 0]), threading.Lock()
def buy(who):
    begun = time.perf_counter()
    try: right = urllib.request.urlopen(urllib.request.Request(f"http://{host}:8000/checkout?customer={who}&product=desk", method="POST"), timeout=30).status == 200
    except Exception: right = False
    took = (time.perf_counter() - begun) * 1000
    with lock:
        one = seen[int(time.time())]; one[0 if right else 1] += 1; one[2] = max(one[2], round(took))
def tell():
    second = int(time.time())
    while True:
        time.sleep(max(0, second + 1.05 - time.time()))
        with lock: right, wrong, slowest = seen.pop(second, (0, 0, 0))
        print(json.dumps({"at": second, "answered": right, "failed": wrong, "slowest_ms": slowest}), flush=True)
        second += 1
threading.Thread(target=tell, daemon=True).start()
start = time.perf_counter()
for i in range(10 ** 9):
    time.sleep(max(0, start + i / rate - time.perf_counter()))
    threading.Thread(target=buy, args=(("ada", "ben")[i % 2],), daemon=True).start()
"""
LOOKS = {"editor.minimap.enabled": False, "editor.fontSize": 18, "editor.lineHeight": 30, "debug.openDebug": "openOnDebugBreak", "debug.internalConsoleOptions": "neverOpen",
         "workbench.startupEditor": "none", "workbench.secondarySideBar.defaultVisibility": "hidden", "breadcrumbs.enabled": False, "editor.stickyScroll.enabled": False,
         "debug.toolBarLocation": "docked", "window.commandCenter": False, "window.newWindowDimensions": "maximized", "window.zoomLevel": 1, "window.titleBarStyle": "native",
         "window.menuBarVisibility": "hidden", "telemetry.telemetryLevel": "off", "git.enabled": False, "extensions.ignoreRecommendations": True, "chat.disableAIFeatures": True}
BUY_QUIETLY = "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8000/checkout?customer=mira&product=desk', method='POST'), timeout=60)"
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


def install():
    """Pelquin as a user has it, so that the command in the recording is the real one."""
    home = tempfile.mkdtemp()
    subprocess.run([sys.executable, "-m", "venv", f"{home}/v"], check=True)
    subprocess.run([f"{home}/v/bin/pip", "install", "-q", os.path.realpath(f"{HERE}/..")], check=True)
    os.environ["PATH"] = f"{home}/v/bin:" + os.environ["PATH"]


def film(live):
    """The whole screen, while a real VS Code window with both machines stops, steps, steps back and ends mira's order in the copies."""
    if not shutil.which("Xvfb") or "VSCODE" not in os.environ:
        return say("no Xvfb or no VS Code here, so there is no film")
    os.environ["DISPLAY"] = SCREEN
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    screen = subprocess.Popen(["Xvfb", SCREEN, "-screen", "0", "1920x1080x24"], **quiet)
    time.sleep(1)
    windows = subprocess.Popen(["openbox"], **quiet)
    camera = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-framerate", "10", "-video_size", "1920x1080", "-i", SCREEN,
                               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", f"{OUT}/window.mp4"], stdin=subprocess.PIPE)
    begun = time.time()
    try:
        report = debug_in_a_window(os.environ["VSCODE"], {"machine": live.shop, "pid": int(live.pid), "with": [live.database]}, two.LINE,
                                   ["vx", "machine", "exec", live.shop, "--", "python", "-c", BUY_QUIETLY], back=True, pause=3500, settings=LOOKS, folder=os.path.realpath(f"{HERE}/../shop"))
    finally:
        camera.communicate(b"q", timeout=30)
        windows.terminate()
        screen.terminate()
    say(f"filmed {time.time() - begun:.0f} s: " + ", ".join(f"{s['name']} at line {s['line']}" for s in report["steps"]))
    judge(report, two.LINE, back=not os.environ.get("REHEARSAL"))
    return {"began": begun, "version": report["version"], "steps": report["steps"]}


def main():
    faulthandler.dump_traceback_later(480, exit=True)  # say where it is stuck instead of using up the time of a CI job
    os.makedirs(OUT, exist_ok=True)
    install()
    live = two.Live()
    two.background(live.client, "orders", ORDERS, live.old[0])
    apart = float(inside(live.client, "python", "-c", "import time; print(time.time())")) - time.time()
    time.sleep(3)
    began = time.time()
    shop, pid = live.shop, live.pid
    vx("machine", "fs", "write", shop, "/order.py", data=ORDER.encode())
    os.environ["SHOP"], os.environ["DATABASE"] = shop, live.database
    os.chdir(f"{HERE}/..")
    cast = Cast()
    cast.out("\x1b[2m# A live shop on virtax, with its database on a second machine. Checkout fails for one customer, mira.\x1b[0m\n")
    cast.command(BUY)
    if "HTTP 500" not in cast.events[-1][2]:
        raise SystemExit(f"FAIL: her first order should fail with HTTP 500: {cast.events[-1][2]}")
    debug = f"""pelquin debug $SHOP {two.WHERE} --if "customer == 'mira'" --with $DATABASE{"" if pid == "1" else f" --pid {pid}"}"""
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
    with open(f"{OUT}/terminal.cast", "w") as f:
        f.write(json.dumps({"version": 2, "width": 120, "height": 40, "title": "Pelquin on virtax"}) + "\n")
        f.writelines(json.dumps(e) + "\n" for e in cast.events)
    shown = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", "".join(e[2] for e in cast.events))
    say(f"recorded {cast.events[-1][0]:.0f} s")
    check("the session shows the fix working and every line was typed", not todo and "'total': '187.00'" in shown and ("raised CheckViolation" in shown or bool(os.environ.get("REHEARSAL"))))
    window = film(live)
    time.sleep(2)
    with open(f"{OUT}/orders.jsonl", "w") as f:
        f.write(inside(live.client, "cat", "/tmp/orders.log"))
    with open(f"{OUT}/marks.json", "w") as f:
        json.dump({"terminal_began": began, "client_clock_ahead_s": round(apart, 3), "window": window}, f, indent=1)
    with open(f"{OUT}/orders.jsonl") as f:
        seconds = [json.loads(line) for line in f]
    say(f"{sum(s['answered'] for s in seconds)} orders of others were answered, the slowest after {max(s['slowest_ms'] for s in seconds)} ms")
    check("no order of others failed", not any(s["failed"] for s in seconds))
    check("the live database has no order of mira's", bool(os.environ.get("REHEARSAL")) or two.sql(live.database, "SELECT count(*) FROM orders WHERE customer = 'mira'") == "0")


run(main)
