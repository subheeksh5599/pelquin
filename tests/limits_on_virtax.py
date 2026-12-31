"""How far Pelquin goes, on a real virtax cluster. Ends in PASS or FAIL.

A program on one machine has a transaction open in Redis on another, and then calls a payment service on a third. The machine
with Redis has no Python. Both are copied inside that transaction: the copy ends it over the same connection, and the payment
service, which it cannot reach, is faked. Then as many steps as are kept are taken, and taken back. Last, the window of the
terminal debugger is closed while it stands in a copy.
"""
import signal
import subprocess
import sys
import threading
import time

from shop_on_virtax import HERE, buy, check, once_armed, run, say  # noqa: I001, it records what is made, so that it can be removed
import two_on_virtax as two
from terminal_on_virtax import left
from pelquin.dap import Virtax
from pelquin.live import Failed, inside
from pelquin.session import MOST

PAY = r'''
import os, socket, sys, time, urllib.request

def charge(shop):
    with urllib.request.urlopen(f"http://{shop}:9000/", timeout=3) as r:
        return r.status

def say(redis, words, end):
    redis.sendall(words)
    heard = b""
    while not heard.endswith(end):
        heard += redis.recv(1000)
    return heard

def work(redis, shop):
    say(redis, b"MULTI\r\nINCR runs\r\n", b"+QUEUED\r\n")
    total = 0
    for i in range(60):
        total += i
    runs = say(redis, b"EXEC\r\n", b"\r\n")
    runs += b"" if b":" in runs else redis.recv(1000)
    paid = charge(shop)
    return f"runs {int(runs.split(b':')[1])}, paid {paid}"

redis = socket.create_connection((sys.argv[1], 6379))
with open("/tmp/pay.pid", "w") as f:
    f.write(str(os.getpid()))
while True:
    print(work(redis, sys.argv[2]), flush=True)
    time.sleep(0.2)
'''
LINE = next(i for i, l in enumerate(PAY.split("\n"), 1) if "total += i" in l)
WHERE = f"/tmp/pay.py:{LINE}"


def runs(machine):
    return int(inside(machine, "redis-cli", "get", "runs"))


def stop(machine, condition):
    machine.prepare()
    machine.ask("break", WHERE, "--if", condition)
    machine.ask("wait", "--timeout", "20")
    return machine.copy()


def another_database(live, pid):
    machine = Virtax(live.shop, pid, live.copies, "redis", [live.database])
    session, clean = stop(machine, "i == 0")
    try:
        copied = session.here[1]
        before = runs(copied)
        check("the copies stand inside the open Redis transaction", session.view()["values"]["i"] == "0", session.view()["at"])
        alone = session.attempt([None])[0]
        check("without a fake the payment fails, for a copy has no way out", "raised" in alone, alone)
        session.fake("charge", "200")
        end = session.step("out").get("outcome")
        check("the transaction ends over the same connection, and the payment is faked", end == {"returned": repr(f"runs {before + 1}, paid 200")}, end)
        after = runs(copied)  # the program's function has ended, so its loop goes on in the copy and may have added more by now
        check("the copied Redis has it", after > before, f"{before} -> {after}")
        session.back()
        check("a step back takes it out of Redis again", runs(session.here[1]) == before)
        now = runs(live.database)
        time.sleep(2)
        check("the live program goes on, and pays", runs(live.database) > now and "paid 200" in inside(live.shop, "tail", "-n", "1", "/tmp/pay.log"))
    finally:
        clean()
        machine.forget()


def many_steps(live, pid):
    machine = Virtax(live.shop, pid, live.copies, "deep")
    session, clean = stop(machine, "i == 0")
    try:
        def seen():
            v = session.view()
            return v["at"]["line"], v["values"]["i"], v["values"]["total"]
        begun, been = time.monotonic(), []
        for _ in range(MOST):
            been.append(seen())
            session.step("over")
        say(f"{MOST} steps in {time.monotonic() - begun:.0f} s, from {been[0]} to {seen()}")
        try:
            session.step("over")
            check("one step more is refused", False)
        except Failed as refused:
            check("one step more is refused, and says why", str(MOST) in str(refused), refused)
        begun, same = time.monotonic(), 0
        for state in reversed(been):
            session.back()
            same += seen() == state
        check("every one of them can be taken back", same == MOST == len(set(been)), f"{same} of {MOST} in {time.monotonic() - begun:.0f} s")
    finally:
        clean()
        machine.forget()


def closed_window(live):
    p = subprocess.Popen([sys.executable, "-u", "-m", "pelquin.terminal", live.shop, two.WHERE, "--if", "customer == 'mira'", "--pid", live.pid],
                         cwd=f"{HERE}/..", text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    threading.Thread(target=lambda: once_armed(live.shop, live.pid, lambda: buy(live.shop, "mira")), daemon=True).start()
    shown = ""
    while "(copy) " not in shown and (c := p.stdout.read(1)):
        shown += c
    copies = left()
    p.send_signal(signal.SIGHUP)
    p.communicate(timeout=60)
    return copies


def main():
    live = two.Live()
    inside(live.database, "sh", "-c", "apt-get install -y -qq --no-install-recommends redis-server > /tmp/redis.txt 2>&1 || { tail /tmp/redis.txt >&2; exit 1; }")
    inside(live.database, "redis-server", "--bind", "0.0.0.0", "--protected-mode", "no", "--save", "", "--daemonize", "yes")
    inside(live.client, "sh", "-c", "mkdir -p /tmp/pay && cd /tmp/pay && setsid python -m http.server 9000 > /dev/null 2>&1 < /dev/null &")
    inside(live.database, "sh", "-c", "rm -f /usr/local/bin/python* /usr/bin/python*")
    try:
        inside(live.database, "python3", "-V")
        check("the machine with the databases has no Python", False)
    except Failed:
        check("the machine with the databases has no Python", True)
    time.sleep(1)
    two.background(live.shop, "pay", PAY, two.together.address(live.database), live.outside)
    time.sleep(2)
    pid = inside(live.shop, "cat", "/tmp/pay.pid").strip()
    say("the program runs: " + inside(live.shop, "tail", "-n", "1", "/tmp/pay.log").strip())
    before = left()
    another_database(live, pid)
    check("nothing is left behind", left() == before, f"{before} before, {left()} after")
    many_steps(live, pid)
    check("nothing is left behind after many steps", left() == before, f"{before} before, {left()} after")
    during = closed_window(live)
    check("a closed window leaves no copy behind", during != before and left() == before, f"{during} while it stood in a copy, {left()} after")


run(main)
