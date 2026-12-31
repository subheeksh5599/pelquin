"""Test 2 on a real virtax cluster: the shop on one machine, its database on another, both captured at one moment.

    python3 tests/two_on_virtax.py [ROUNDS]

Three live machines: the shop, the database, and one that sends 50 requests a second. That one is never captured or paused,
so its clock counts the whole wait: virtax sets the clocks of a paused machine back when it goes on. Every round sets a breakpoint, copies
the two machines at the line, finishes the order in the copies and compares both databases. Every round is reported, the
failed ones too. Needs `vx` pointed at a cluster (ci/cluster.sh makes one) and ends in PASS or FAIL.
"""
import json
import os
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from pelquin import together  # noqa: E402
from pelquin.live import inside, made, pelquin, put_in, vx  # noqa: E402

IMAGE = "docker.io/library/python:3.14-slim"
LINE = next(i for i, l in enumerate(open(f"{ROOT}/shop/app.py"), 1) if "total = price" in l)
WHERE = f"/srv/shop/app.py:{LINE}"
ROUNDS = int(sys.argv[1]) if sys.argv[1:] and sys.argv[1].isdigit() else 20  # other tests import this file, and have words of their own
LAST_START = float(os.environ.get("LAST_START", 720))  # seconds; no round begins after this, so that a CI job can end well
SLOWEST = 500
# With the word "compare" the rounds take turns between the two ways to capture, so that both are timed on the same computer.
TURNS = ["quiet", "paused"] if "compare" in sys.argv[1:] else ["quiet"]
begun = time.monotonic()

LOAD = r'''
import json, sys, threading, time, urllib.error, urllib.request
host, rate, seconds, mira_at = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
took, wrong, mira, worst = [], [], {}, {}
def buy(who):
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://{host}:8000/checkout?customer={who}&product=desk", method="POST"), timeout=30) as r: status = r.status
    except urllib.error.HTTPError as e: status = e.code
    except Exception as e: status = f"{type(e).__name__}: {e}"
    t = time.perf_counter() - t
    if who == "mira": mira.update(status=status, ms=round(t * 1000, 1))
    else:
        took.append(t); worst[int((time.perf_counter() - start - t) * 4)] = max(worst.get(int((time.perf_counter() - start - t) * 4), 0), round(t * 1000))
        if status != 200: wrong.append(status)
start, threads, sent, wall = time.perf_counter(), [], False, time.time()
for i in range(int(rate * seconds)):
    time.sleep(max(0, start + i / rate - time.perf_counter()))
    who = "mira" if not sent and i / rate >= mira_at else "ada"
    sent = sent or who == "mira"
    th = threading.Thread(target=buy, args=(who,)); th.start(); threads.append(th)
for th in threads: th.join()
took.sort()
print(json.dumps({"requests": len(took), "wrong": wrong[:3], "wrong_count": len(wrong), "middle_ms": round(took[len(took)//2]*1000, 1), "p99_ms": round(took[int(len(took)*.99)]*1000, 1), "slowest_ms": round(took[-1]*1000, 1), "mira": mira, "began": wall, "worst_by_quarter": [worst.get(i, 0) for i in range(int(seconds * 4))]}))
'''

# Two programs that count together over one connection, to see whether two copies fit. The shop's machine counts what it
# sent and what was answered, the database's what it received. Taken at one moment, received is sent or one less, and
# answered is received or one less. A machine captured later than the other breaks that.
COUNT = r'''
import mmap, socket, struct, sys, time
f = open("/tmp/count", "w+b"); f.write(bytes(16)); f.flush(); m = mmap.mmap(f.fileno(), 16)
def put(at, n): m[at:at + 8] = struct.pack("<Q", n)
def read(c):
    got = b""
    while len(got) < 8:
        more = c.recv(8 - len(got))
        if not more: raise SystemExit("the connection ended")
        got += more
    return struct.unpack("<Q", got)[0]
if len(sys.argv) == 1:
    c = socket.create_server(("", 7001)).accept()[0]; n = 0
    while True:
        said = read(c)
        if said != n + 1: raise SystemExit(f"{said} after {n}")
        n = said; put(0, n); c.sendall(struct.pack("<Q", n))
c = socket.create_connection((sys.argv[1], 7001)); n = 0
c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
while True:
    n += 1; put(0, n); c.sendall(struct.pack("<Q", n))
    if read(c) != n: raise SystemExit("a wrong answer")
    put(8, n); time.sleep(0.004)
'''
COUNTED = "import struct; print(*struct.unpack('<QQ', open('/tmp/count', 'rb').read(16)))"

# Notes who sends to this machine, and whether a packet carries a mark, for as long as the machine runs.
LISTEN = r'''
import ctypes, json, os, socket, struct, sys
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0800))
# The kernel passes on only what matters, so that listening costs the live machines nothing: packets of anyone but the
# live machines, and everything to port 9, where the marks go.
ours = [struct.unpack("!I", socket.inet_aton(a))[0] for a in sys.argv[1:4]]
code = [(0x20, 0, 0, 26), (0x15, 3, 0, ours[0]), (0x15, 2, 0, ours[1]), (0x15, 1, 0, ours[2]), (6, 0, 0, 65535),
        (0x30, 0, 0, 23), (0x15, 0, 3, 17), (0x28, 0, 0, 36), (0x15, 0, 1, 9), (6, 0, 0, 65535), (6, 0, 0, 0)]
code = b"".join(struct.pack("HBBI", *c) for c in code); keep = ctypes.create_string_buffer(code)
s.setsockopt(socket.SOL_SOCKET, 26, struct.pack("HP", len(code) // 8, ctypes.addressof(keep)))
open("/tmp/heard", "w").write("[]")
seen = {}
while True:
    p, where = s.recvfrom(2048)
    if where[2] == socket.PACKET_OUTGOING or len(p) < 34: continue
    marks = [m for m in ("PELQUIN-COPY", "PELQUIN-LIVE") if m.encode() in p]
    key = socket.inet_ntoa(p[26:30]) + (" " + marks[0] if marks else "")
    if key not in seen:
        seen[key] = 1
        with open("/tmp/heard.new", "w") as f: json.dump(list(seen), f)
        os.replace("/tmp/heard.new", "/tmp/heard")
'''

# In a copy, before it has its old address back: tries hard to reach the live machines.
KNOCK = r'''
import socket, struct, sys
mark, own, *live = sys.argv[1:]
for to in live:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for _ in range(3):
        try: s.sendto(mark.encode(), (to, 9))
        except OSError: pass
    try:  # the same, pretending to be the machine it was copied from
        raw = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_RAW)
        udp = struct.pack("!HHHH", 9, 9, 8 + len(mark), 0) + mark.encode()
        raw.sendto(struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 1, 0, 64, 17, 0, socket.inet_aton(own), socket.inet_aton(to)) + udp, (to, 0))
    except OSError: pass
    for port in (5432, 8000):
        c = socket.socket(); c.settimeout(0.4)
        try: c.connect((to, port)); print("reached", to, port)
        except OSError: pass
'''


def say(text):
    print(f"[{time.monotonic() - begun:6.1f} s] {text}", flush=True)


def sql(machine, text):
    return inside(machine, "psql", "-U", "postgres", "-h", "/run/postgresql", "shop", "-Atc", text).strip()


def counted(machine):
    return [int(n) for n in inside(machine, "python", "-c", COUNTED).split()]


def fits(shop, database):
    (sent, answered), (received, _) = counted(shop), counted(database)
    return received in (sent, sent - 1) and answered in (received, received - 1), (sent, received, answered)


def background(machine, name, script, *words):
    vx("machine", "fs", "write", machine, f"/tmp/{name}.py", data=script.encode())
    inside(machine, "sh", "-c", f'setsid python /tmp/{name}.py "$@" > /tmp/{name}.log 2>&1 < /dev/null &', name, *words)


def make(name, network, packages, command):
    boot = made("disk", "from-image", IMAGE, "--name", f"{name}-boot")["id"]
    vx("disk", "wait", boot, timeout=300)
    machine = made("machine", "create", boot, "--name", name, "--cpus", "1", "--memory", "512M", "--net", f"eth0={network}", "--wait", "--",
                   "sh", "-c", f"while [ ! -e /srv/go ]; do sleep 0.2; done; {command}")["id"]
    if packages:
        inside(machine, "sh", "-c", f"({packages}) > /tmp/setup.log 2>&1 || {{ tail -20 /tmp/setup.log >&2; exit 1; }}")
    inside(machine, "mkdir", "-p", "/srv/shop")
    for file in ("app.py", "schema.sql", "start.sh"):
        with open(f"{ROOT}/shop/{file}", "rb") as f:
            vx("machine", "fs", "write", machine, f"/srv/shop/{file}", data=f.read())
    return machine


class Live:
    def __init__(self):
        self.network = made("network", "create", "--name", "live")["id"]
        self.copies = made("network", "create", "--name", "copies")["id"]
        apt = "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends postgresql"
        self.database, self.client = together.each(make, ("database", "client"), [self.network] * 2, (apt, ""),
                                                   ("exec sh /srv/shop/start.sh database", "exec sleep infinity"))
        at = together.address(self.database)
        self.shop = make("shop", self.network, "pip install -q --root-user-action=ignore 'psycopg[binary]==3.*'",
                         f"export DATABASE='host={at} dbname=shop user=postgres'; exec sh /srv/shop/start.sh shop")
        put_in(self.shop)
        inside(self.database, "touch", "/srv/go")
        inside(self.database, "sh", "-c", f"for i in $(seq 300); do pg_isready -q -h {at} && exit 0; sleep 0.1; done; exit 1")
        inside(self.shop, "touch", "/srv/go")
        inside(self.shop, "python", "-c", "import time, urllib.request\nfor _ in range(300):\n try: urllib.request.urlopen('http://127.0.0.1:8000/', timeout=1); break\n except OSError: time.sleep(0.1)\nelse: raise SystemExit('the shop did not open')")
        self.pid = inside(self.shop, "cat", "/run/shop.pid").strip()
        self.pair = [self.shop, self.database]
        self.old = together.each(together.address, self.pair)
        self.outside = together.address(self.client)
        for machine in (*self.pair, self.client):
            background(machine, "listen", LISTEN, *self.old, self.outside)
        background(self.database, "count", COUNT)
        time.sleep(1)
        background(self.shop, "count", COUNT, self.old[1])
        vx("machine", "fs", "write", self.client, "/tmp/load.py", data=LOAD.encode())
        inside(self.client, "python", "-c", KNOCK, "PELQUIN-LIVE", self.outside, *self.old)
        inside(self.shop, "python", "-c", KNOCK, "PELQUIN-LIVE", self.old[0], self.outside)
        time.sleep(0.5)

    def heard(self):
        return {m: json.loads(inside(m, "cat", "/tmp/heard")) for m in (*self.pair, self.client)}


def one_round(live, n):
    """Everything that is checked, as name: whether it held; and what was measured."""
    held, seen, copies, points, before, quiet = {}, {"way": TURNS[n % len(TURNS)]}, [], [], [], None
    try:
        mira = "SELECT count(*) || ' ' || coalesce(max(total), 0) FROM orders WHERE customer = 'mira'"
        load = {}

        def send():
            load.update(json.loads(inside(live.client, "python", "/tmp/load.py", live.old[0], "50", "16", "7")))
        side = threading.Thread(target=send)
        side.start()
        time.sleep(1.5)
        pelquin(live.shop, live.pid, "enter")
        before = together.prepare(live.pair, f"round{n}")
        quiet = together.get_quiet(live.pair) if seen["way"] == "quiet" else None
        pelquin(live.shop, live.pid, "break", WHERE, "--if", "customer == 'mira'")
        seen["set_at_quarter"] = time.time()
        pelquin(live.shop, live.pid, "wait", "--timeout", "20")
        hit, seen["hit"] = time.perf_counter(), time.time()
        points, seen["held"] = together.capture_live(live.pair, f"round{n}", quiet)
        held["it was captured the way it was meant to be"] = ("quiet_ms" in seen["held"]) == (seen["way"] == "quiet")
        copies = together.start_copies(points, f"round{n}", live.copies)
        shop, database = copies
        held["the two copies are of one moment"], seen["sent, received, answered"] = fits(shop, database)
        knocked = together.each(lambda m, own: inside(m, "python", "-c", KNOCK, "PELQUIN-COPY", own, *live.old, live.outside), copies, live.old)
        held["a copy reaches no live machine before it is set up"] = not any(k.strip() for k in knocked)
        new = together.each(together.address, copies)
        together.rejoin(copies, live.old)
        seen["copies_ready_s"] = round(time.perf_counter() - hit, 2)

        at = pelquin(shop, live.pid, "view")
        held["the copy stands at the line with the right values"] = (at["at"]["line"], at["values"]["discount"]) == (LINE, "Decimal('15')")
        backend = pelquin(shop, live.pid, "value", "db.info.backend_pid")["value"]
        port = pelquin(shop, live.pid, "value", "__import__('socket').socket(fileno=__import__('os').dup(db.fileno())).getsockname()[1]")["value"]
        session = f"SELECT pid, client_addr, client_port, backend_start FROM pg_stat_activity WHERE pid = {backend} AND client_port = {port}"
        there, here = sql(database, session), sql(live.database, session)
        seen["connection"] = there
        held["both databases have the connection the shop held at the capture"] = bool(there) and there == here
        ada = sql(database, "SELECT count(*) FROM orders WHERE customer = 'ada'")
        count_before = counted(shop)[1]
        pelquin(shop, live.pid, "change", "discount", "Decimal('0.15')")
        pelquin(shop, live.pid, "step", "over")
        # The next line writes the order: a query from one copy to the other, on the old connection.
        stepped = pelquin(shop, live.pid, "step", "over")
        held["a query goes over that connection"] = stepped["state"] == "held"
        held["the order ends in the copies"] = pelquin(shop, live.pid, "step", "run")["state"] == "finished"
        held["it was the same connection to the end"] = sql(database, session) == there
        seen["mira's orders in the copy, live"] = [sql(database, mira), sql(live.database, mira)]
        held["the copy's database has the order and the live one does not"] = seen["mira's orders in the copy, live"] == ["1 187.00", "0 0"]
        held["live orders do not reach the copy"] = sql(database, "SELECT count(*) FROM orders WHERE customer = 'ada'") == ada
        for _ in range(50):
            if counted(shop)[1] > count_before + 50:
                break
            time.sleep(0.2)
        held["the other open connection goes on too"] = counted(shop)[1] > count_before + 50 and not (
            inside(shop, "cat", "/tmp/count.log") + inside(database, "cat", "/tmp/count.log")).strip()
        side.join()
        seen["load"] = load
        seen["set_at_quarter"] = round((seen["set_at_quarter"] - load["began"]) * 4, 1)
        seen["hit_at_quarter"] = round((seen.pop("hit") - load.pop("began")) * 4, 1)
        seen["slowest at the capture"] = max(load["worst_by_quarter"][int(seen["hit_at_quarter"]) - 3:])
        seen["slowest at setting the breakpoint"] = max(load["worst_by_quarter"][:int(seen["hit_at_quarter"]) - 3])
        held["every live request was answered"] = load.get("wrong_count") == 0
        held["mira's live request ended as without Pelquin"] = load.get("mira", {}).get("status") == 500
        held[f"the slowest live request took under {SLOWEST} ms"] = max(load["slowest_ms"], load["mira"]["ms"]) < SLOWEST
        held["the live shop is not stopped"] = pelquin(live.shop, live.pid, "status")["state"] == "idle"
        heard = live.heard()
        strangers = [k for who in heard.values() for k in who if "PELQUIN-COPY" in k or k.split()[0] in new]
        held["no live machine heard anything from a copy"] = not strangers
        seen["strangers"] = strangers
    except Exception:
        held["the round came to its end"] = False
        seen["broke off"] = traceback.format_exc()[-900:]
        try:
            pelquin(live.shop, live.pid, "disarm")
        except Exception:
            pass
        time.sleep(12)
    finally:
        for one in quiet or []:
            one.end()
        together.remove(copies, points)
        together.drop_points(before)
    return held, seen


def one_after_the_other(live):
    """The same without the pause. It has to go wrong, or the check of one moment proves nothing."""
    points = []
    for i, m in enumerate(live.pair):
        points.append(together.capture(m, f"apart{i}")["id"])
        vx("point", "wait", points[-1])
        time.sleep(0.5)
    copies = together.start_copies(points, "apart", live.copies)
    try:
        right, seen = fits(*copies)
        return not right, f"sent, received, answered {seen}"
    finally:
        together.remove(copies, points)


def only_held(live, n):
    """Pause, capture and go on, under load and without copies: what that alone costs the live requests."""
    before, way = together.prepare(live.pair, f"held{n}"), TURNS[n % len(TURNS)]
    quiet = together.get_quiet(live.pair) if way == "quiet" else None
    load = {}
    side = threading.Thread(target=lambda: load.update(json.loads(inside(live.client, "python", "/tmp/load.py", live.old[0], "50", "6", "99"))))
    side.start()
    time.sleep(2)
    at = time.time()
    points, steps = together.capture_live(live.pair, f"held{n}", quiet)
    side.join()
    together.drop_points(points + before)
    return {"way": way, "held": steps, "slowest_ms": load["slowest_ms"], "middle_ms": load["middle_ms"], "wrong": load["wrong_count"],
            "at_quarter": round((at - load["began"]) * 4, 1), "worst_by_quarter": load["worst_by_quarter"]}


def killed_while_holding(live):
    """The program that holds the machines is killed. How long until they run again?"""
    script = (f"import os, signal, sys; sys.path.insert(0, {ROOT!r}); from pelquin import together; "
              f"together.capture_together({live.pair!r}, 'killed', lambda: os.kill(os.getpid(), signal.SIGKILL))")
    died = subprocess.run([sys.executable, "-c", script], stdin=subprocess.DEVNULL).returncode
    ended = time.perf_counter()
    while time.perf_counter() - ended < 15:
        if all(made("machine", "get", m)["phase"] == "running" for m in live.pair):
            return died == -9, round(time.perf_counter() - ended, 2)
        time.sleep(0.05)
    return False, "never"


def main():
    live = Live()
    say(f"the shop is open; shop and database are {live.old}")
    heard = live.heard()
    bad = []

    def check(what, right, seen):
        say(f"{'ok  ' if right else 'FAIL'} {what}: {seen}")
        if not right:
            bad.append(what)

    check("a live machine's own mark is heard by all three, so listening works",
          all(any("PELQUIN-LIVE" in k for k in h) for h in heard.values()), list(heard.values()))
    say("load without a breakpoint: " + inside(live.client, "python", "/tmp/load.py", live.old[0], "50", "8", "99").strip())
    for what, control in (("captured one after the other, without a pause, the copies do not fit", one_after_the_other),
                          ("the machines go on when the program that holds them is killed", killed_while_holding)):
        try:
            check(what, *control(live))
        except Exception:
            check(what, False, traceback.format_exc()[-900:])

    for n in range(1, 3 * len(TURNS) + 1):
        say(f"held without copies, {n} of {3 * len(TURNS)}: {only_held(live, n)}")

    results = []
    for n in range(1, ROUNDS + 1):
        if time.monotonic() - begun > LAST_START:
            say(f"no time for round {n}")
            break
        at = time.monotonic()
        held, seen = one_round(live, n)
        wrong = [k for k, v in held.items() if not v]
        results.append((wrong, seen))
        say(f"round {n}: {'ok' if not wrong else 'FAILED: ' + '; '.join(wrong)} ({len(held)} checks, {time.monotonic() - at:.0f} s) {json.dumps(seen)}")
        if n == 1:
            for k, v in held.items():
                say(f"    {'ok  ' if v else 'FAIL'} {k}")
    good = [r for r in results if not r[0]]
    loads = [s["load"] for _, s in results if "load" in s]
    slow = f"the slowest live request took under {SLOWEST} ms"
    for way in TURNS:
        its = [(w, s) for w, s in results if s.get("way") == way and "load" in s]
        if its:
            slowest = sorted(max(s["load"]["slowest_ms"], s["load"]["mira"]["ms"]) for _, s in its)
            at_hit = sorted(s["slowest at the capture"] for _, s in its)
            say(f"{way}: {sum(set(w) <= {slow} for w, _ in its)} of {len(its)} right, {sum(slow not in w for w, _ in its)} under {SLOWEST} ms; slowest live request "
                f"middle {slowest[len(slowest) // 2]} ms, worst {slowest[-1]} ms; at the capture middle {at_hit[len(at_hit) // 2]} ms, worst {at_hit[-1]} ms")
    stood = sorted(s["held"]["going_on_ms"] for _, s in results if "held" in s)
    say(f"rounds: {len(good)} of {len(results)} without a fault; {sum(set(w) <= {slow} for w, _ in results)} of {len(results)} "
        f"right in everything but the time; {sum(slow in w for w, _ in results)} too slow")
    if loads:
        say(f"live requests: {sum(l['requests'] + 1 for l in loads)}, not answered well {sum(l['wrong_count'] for l in loads)}, "
            f"slowest {max(l['slowest_ms'] for l in loads)} ms, slowest at the breakpoint {max(l['mira']['ms'] for l in loads)} ms")
    if stood:
        say(f"stood still, first pause asked to last resume done: middle {stood[len(stood) // 2]} ms, worst {stood[-1]} ms")
    left = made("machine", "list")
    left = [m["name"] for m in (left["machines"] if isinstance(left, dict) else left)]
    check("only the three live machines are left", sorted(left) == ["client", "database", "shop"], left)
    wrong = sum(not set(w) <= {slow} for w, _ in results)
    if wrong or not results:
        bad.append(f"{wrong} of {len(results)} rounds")
    if late := sum(slow in w for w, _ in results):
        say(f"TOO SLOW: in {late} of {len(results)} rounds a live request took {SLOWEST} ms or more. That is reported on its own, not as being wrong.")
    return bad


if __name__ == "__main__":
    try:
        failed = main()
    except Exception:
        traceback.print_exc()
        failed = ["it broke off"]
    print("FAIL: " + "; ".join(failed) if failed else "PASS", flush=True)
    sys.exit(bool(failed))
