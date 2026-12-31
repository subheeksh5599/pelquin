"""Servers as people run them, on a real virtax cluster. Ends in PASS or FAIL.

gunicorn with three processes that do not run as root; uvicorn, whose event loop stands still at a breakpoint, and for how
long; a machine with gigabytes in its memory; and what is left after a session is killed.
"""
import json
import signal
import subprocess
import sys
import threading
import time

from shop_on_virtax import HERE, IMAGE, check, gone, in_time, inside, made, run, say, vx  # noqa: I001, it records what is made, so that it can be removed
from terminal_on_virtax import left
from test_servers import APPS, AWAIT, SYNC
from pelquin import together
from pelquin.dap import Virtax

APP = "/srv/apps.py"
LOAD = """
import json, sys, threading, time, urllib.request
url, rate, seconds, mira_at = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
took, wrong, mira = [], [], {}
def get(who):
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(f"{url}/{who}", timeout=30) as r: text = r.read().decode()
    except Exception as e: wrong.append(str(e)); text = str(e)
    t = time.perf_counter() - t
    took.append((t, t0 and time.perf_counter() - t0 - t))
    if who == "mira": mira.update(text=text, ms=round(t * 1000))
t0, threads = time.perf_counter(), []
for i in range(int(rate * seconds)):
    time.sleep(max(0, t0 + i / rate - time.perf_counter()))
    th = threading.Thread(target=get, args=("mira" if i == int(rate * mira_at) else "ada",)); th.start(); threads.append(th)
for th in threads: th.join()
at = lambda a, b: round(max((t for t, when in took if a <= when < b), default=0) * 1000)
print(json.dumps({"requests": len(took), "wrong": wrong[:3], "mira": mira, "before_ms": at(0, mira_at - 1), "from_the_hit_ms": at(mira_at - 1, 1e9), "middle_ms": round(sorted(took)[len(took) // 2][0] * 1000, 1)}))
"""


def machine(name, network, memory, command, cpus="1"):
    boot = made("disk", "from-image", IMAGE, "--name", f"{name}-boot")["id"]
    vx("disk", "wait", boot, timeout=300)
    return made("machine", "create", boot, "--name", name, "--cpus", cpus, "--memory", memory, "--net", f"eth0={network}", "--wait", "--", *command)["id"]


def opened(machine_, port):
    inside(machine_, "python", "-c", f"import time, urllib.request\nfor _ in range(200):\n try: urllib.request.urlopen('http://127.0.0.1:{port}/warm', timeout=2); break\n except OSError: time.sleep(0.1)\nelse: raise SystemExit('it did not open')")


def one_stop(what, server, pid, port, client, copies, line, name, seconds=26, mira_at=14):
    """Sets a breakpoint under load, copies, steps, steps back, and gives back what the live customers saw."""
    result = {}
    url = f"http://{together.address(server)}:{port}"
    backend = Virtax(server, pid, copies, name)
    begun = time.monotonic()
    side = threading.Thread(target=lambda: result.update(json.loads(inside(client, "python", "/tmp/load.py", url, "20", str(seconds), str(mira_at)))))
    side.start()
    clean = None
    try:
        backend.prepare()
        ready = time.monotonic() - begun
        set_ = backend.ask("break", f"{APP}:{line}", "--if", "who == 'mira'")
        say(f"{what}: first capture done after {ready:.1f} s, breakpoint {set_}")
        check(f"{what}: it is set before mira comes", time.monotonic() - begun < mira_at)
        backend.ask("wait", "--timeout", "25")
        session, clean = backend.copy()
        seen = session.view()
        check(f"{what}: the copy stands in mira's request", (seen["values"]["who"], seen["at"]["line"]) == ("'mira'", line), seen["at"])
        after = session.step("over")
        check(f"{what}: a step", after["at"]["line"] > line, after["at"])
        back = session.back()
        check(f"{what}: a step back", (back["at"], back["values"]) == (seen["at"], seen["values"]), back["at"])
        side.join()
    finally:
        if clean:
            clean()
        backend.forget()
    say(f"{what}: the live customers saw {result}")
    check(f"{what}: no live request failed, and mira got the right answer", not result["wrong"] and result["mira"]["text"].lower().startswith("mira"), result["wrong"])
    in_time(f"{what}: the slowest live request took under half a second", result["from_the_hit_ms"] < 500, f"{result['from_the_hit_ms']} ms")
    return set_


def big_memory(live, client):
    """How long the captures of a machine with much in its memory hold it up. No copy: there is no room for a second one here."""
    size = 2 << 30
    program = f"import os, http.server\nfull = bytearray({size})\nfor i in range(0, {size}, 1 << 20): full[i:i + (1 << 20)] = os.urandom(1 << 20)\nclass H(http.server.BaseHTTPRequestHandler):\n def do_GET(s): s.send_response(200); s.end_headers(); s.wfile.write(b'ok')\n def log_message(*a): pass\nhttp.server.ThreadingHTTPServer(('', 9400), H).serve_forever()"
    big = machine("big", live, "3G", ("python", "-c", program))
    opened(big, 9400)
    url = f"http://{together.address(big)}:9400"
    for what in ("the first capture", "the second"):
        result = {}
        side = threading.Thread(target=lambda: result.update(json.loads(inside(client, "python", "/tmp/load.py", url, "20", "25", "0"))))
        side.start()
        time.sleep(4)
        begun = time.monotonic()
        point = made("machine", "capture", big, "--name", "big-point")["id"]
        vx("point", "wait", point, timeout=300)
        took = time.monotonic() - begun
        side.join()
        say(f"{size >> 30} GB in memory, {what}: written after {took:.1f} s, slowest live request {result['from_the_hit_ms']} ms, {result['requests']} requests, wrong {result['wrong']}")
        check(f"{size >> 30} GB in memory, {what}: no live request failed", not result["wrong"], result["wrong"])
    vx("machine", "stop", big, "--force", "--wait")
    vx("machine", "remove", big, "--disks", "all")


def killed(server):
    """kill -9 leaves a copy behind. `pelquin clean` finds and removes it, and nothing else; `pelquin leave` cleans the live machine."""
    before = left()
    ask = [sys.executable, "-u", "-m", "pelquin.cli"]
    p = subprocess.Popen([*ask, "debug", server, f"{APP}:{SYNC}", "--pid", gunicorn(server)], cwd=f"{HERE}/..", text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    shown = ""
    while "(copy) " not in shown and (c := p.stdout.read(1)):
        shown += c
        if shown.endswith("takes it back.\n"):
            threading.Thread(target=lambda: inside(server, "python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:9301/mira', timeout=30)"), daemon=True).start()
    p.send_signal(signal.SIGKILL)
    p.wait()
    during = left()
    check("a killed session leaves things behind", during != before, f"{before} before, {during} after")
    r = subprocess.run([*ask, "clean", "--yes"], cwd=f"{HERE}/..", capture_output=True, text=True)
    check("pelquin clean removes them, and only them", r.returncode == 0 and left() == before, f"{left()}; {r.stdout[-400:]}{r.stderr[-300:]}")
    r = subprocess.run([*ask, "leave", server], cwd=f"{HERE}/..", capture_output=True, text=True)
    check("pelquin leave takes it out of the live machine", "Taken out of 4" in r.stdout and gone(server), r.stdout + r.stderr)


def gunicorn(server):
    return inside(server, "cat", "/tmp/gunicorn.pid").strip()


def main():
    live, copies = (made("network", "create", "--name", n)["id"] for n in ("live", "copies"))
    client = machine("client", live, "512M", ("sleep", "infinity"))
    vx("machine", "fs", "write", client, "/tmp/load.py", data=LOAD.encode())
    server = machine("server", live, "1G", ("sleep", "infinity"), "2")
    inside(server, "sh", "-c", "pip install -q --root-user-action=ignore gunicorn uvicorn > /tmp/setup.log 2>&1 || { tail /tmp/setup.log >&2; exit 1; }; mkdir -p /srv")
    vx("machine", "fs", "write", server, APP, data=APPS.encode())
    inside(server, "sh", "-c", "chmod 755 /srv; chmod 644 /srv/apps.py; cd /srv; export PYTHONDONTWRITEBYTECODE=1; "
                               "setsid gunicorn -u 65534 -g 65534 -w 3 -b 0.0.0.0:9301 -p /tmp/gunicorn.pid apps:wsgi > /tmp/g.log 2>&1 < /dev/null & "
                               "cd /srv; setsid uvicorn --host 0.0.0.0 --port 9302 apps:asgi > /tmp/u.log 2>&1 < /dev/null & "
                               "echo $! > /tmp/uvicorn.pid")
    opened(server, 9301)
    opened(server, 9302)
    time.sleep(3)  # until all three workers are there
    parent = gunicorn(server)
    owners = inside(server, "sh", "-c", f"for p in /proc/[0-9]*; do read -r _ _ _ up _ < $p/stat && [ \"$up\" = {parent} ] && stat -c %u $p; done 2> /dev/null; true").split()
    check("gunicorn's three workers do not run as root", owners == ["65534"] * 3, owners)
    r = subprocess.run([sys.executable, "-m", "pelquin.cli", "check", server, "--pid", gunicorn(server)], cwd=f"{HERE}/..", capture_output=True, text=True)
    say("pelquin check says:\n" + r.stdout + r.stderr)
    check("pelquin check finds all there is to need", r.returncode == 0 and r.stdout.count("process ") == 4)
    before = left()
    for i in (1, 2):
        set_ = one_stop(f"gunicorn, round {i}", server, gunicorn(server), 9301, client, copies, SYNC, f"g{i}")
    check("the breakpoint is in all three of its processes", set_.get("processes") == 3, set_)
    set_ = one_stop("uvicorn", server, inside(server, "cat", "/tmp/uvicorn.pid").split()[0], 9302, client, copies, AWAIT, "u")
    check("it warns that the event loop stands still", "warning" in set_)
    check("nothing is left behind", left() == before, f"{before} before, {left()} after")
    killed(server)
    big_memory(live, client)


if __name__ == "__main__":
    run(main)
