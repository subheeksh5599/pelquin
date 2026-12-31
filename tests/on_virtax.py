"""Test 1 on a real virtax cluster: a breakpoint in the live shop stops only in a copy.

Needs `vx` pointed at a cluster (ci/cluster.sh makes one) and ends in PASS or FAIL.
"""
import json
import os
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from pelquin.live import copy, capture, inside, made, pelquin, put_in, stop_in_a_copy, vx  # noqa: E402

IMAGE = "docker.io/library/python:3.14-slim"
LINE = next(i for i, l in enumerate(open(f"{HERE}/../shop/app.py"), 1) if "total = price" in l)
WHERE = f"/srv/shop/app.py:{LINE}"
begun, failed = time.monotonic(), []


def say(text):
    print(f"[{time.monotonic() - begun:6.1f} s] {text}", flush=True)


def check(what, right, seen=""):
    say(f"{'ok  ' if right else 'FAIL'} {what}" + (f": {seen}" if seen != "" else ""))
    if not right:
        failed.append(what)


# Runs in a machine of its own, because virtax sets the clocks of a captured machine back by the time it was held.
# Requests at a steady pace, and at a given second one from mira, who has the wrong discount.
LOAD = r'''
import json, sys, threading, time, urllib.error, urllib.request
rate, seconds, mira_at, shop = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
took, wrong, mira, slow = [], [], {}, []
def buy(who):
    t, began = time.perf_counter(), time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://{shop}:8000/checkout?customer={who}&product=desk", method="POST"), timeout=30) as r: status = r.status
    except urllib.error.HTTPError as e: status = e.code
    except Exception as e: status = type(e).__name__
    t = time.perf_counter() - t
    if t > 0.1: slow.append([round(began, 3), round(t * 1000)])
    if who == "mira": mira.update(status=status, ms=round(t * 1000, 1))
    else:
        took.append(t)
        if status != 200: wrong.append(status)
start, threads, sent = time.perf_counter(), [], False
for i in range(int(rate * seconds)):
    time.sleep(max(0, start + i / rate - time.perf_counter()))
    who = "mira" if not sent and i / rate >= mira_at else "ada"
    sent = sent or who == "mira"
    th = threading.Thread(target=buy, args=(who,)); th.start(); threads.append(th)
for th in threads: th.join()
took.sort()
print(json.dumps({"requests": len(took), "wrong": len(wrong), "middle_ms": round(took[len(took)//2]*1000, 1), "p99_ms": round(took[int(len(took)*.99)]*1000, 1), "slowest_ms": round(took[-1]*1000, 1), "mira": mira, "slow": sorted(slow)}))
'''


def sql(machine, text):
    return inside(machine, "psql", "-U", "postgres", "-h", "/run/postgresql", "shop", "-Atc", text).strip()


def open_shop():
    """The live shop, a machine with its customers, and a network for copies."""
    live_net, copy_net = made("network", "create", "--name", "live")["id"], made("network", "create", "--name", "copies")["id"]
    boot = made("disk", "from-image", IMAGE, "--name", "shop-boot")["id"]
    vx("disk", "wait", boot, timeout=300)
    say("image is there")
    shop = made("machine", "create", boot, "--name", "shop", "--cpus", "2", "--memory", "1G", "--net", f"eth0={live_net}", "--wait", "--",
                "sh", "-c", "while [ ! -e /srv/go ]; do sleep 0.2; done; exec sh /srv/shop/start.sh")["id"]
    say("machine runs; installing PostgreSQL in it")
    inside(shop, "sh", "-c", "(apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends postgresql "
                             "&& pip install -q --root-user-action=ignore 'psycopg[binary]==3.*' && mkdir -p /srv/shop) > /tmp/setup.log 2>&1 || { tail -20 /tmp/setup.log >&2; exit 1; }")
    for name in ("app.py", "schema.sql", "start.sh"):
        with open(f"{HERE}/../shop/{name}", "rb") as f:
            vx("machine", "fs", "write", shop, f"/srv/shop/{name}", data=f.read())
    put_in(shop)
    inside(shop, "touch", "/srv/go")
    inside(shop, "python", "-c", "import time, urllib.request\nfor _ in range(300):\n try: urllib.request.urlopen('http://127.0.0.1:8000/', timeout=1); break\n except OSError: time.sleep(0.1)\nelse: raise SystemExit('the shop did not open')")
    pid = inside(shop, "cat", "/run/shop.pid").strip()
    say(f"the shop is open, process {pid}")

    disk = made("disk", "from-image", IMAGE, "--name", "customers-boot")["id"]
    vx("disk", "wait", disk, timeout=300)
    customers = made("machine", "create", disk, "--name", "customers", "--cpus", "1", "--memory", "512M", "--net", f"eth0={live_net}", "--wait", "--",
                     "sleep", "infinity")["id"]
    vx("machine", "fs", "write", customers, "/tmp/load.py", data=LOAD.encode())
    address = inside(shop, "python", "-c", "import socket; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(('1.1.1.1', 9)); print(s.getsockname()[0])").strip()

    def load(seconds, mira_at=999):
        return json.loads(inside(customers, "python", "/tmp/load.py", "50", str(seconds), str(mira_at), address))

    return shop, pid, load, copy_net


def main():
    shop, pid, load, copy_net = open_shop()
    say(f"load alone: {load(10)}")
    result = {}
    side = threading.Thread(target=lambda: result.update(load(25, 8)))
    side.start()
    there = stop_in_a_copy(shop, pid, WHERE, "customer == 'mira'", "stopped", copy_net)
    say(f"the copy stands at the line: {there}")
    side.join()
    say(f"load while it was captured: {result}")
    check("every live request was answered", result["wrong"] == 0, result["wrong"])
    check("the slowest live request took under half a second", result["slowest_ms"] < 500, f"{result['slowest_ms']} ms")
    check("mira's live request ended as it does without Pelquin", result["mira"].get("status") == 500, result["mira"])
    check("the live shop is not stopped", pelquin(shop, pid, "status")["state"] == "idle", pelquin(shop, pid, "status"))

    say("kernel log of the live machine: " + inside(shop, "sh", "-c", "dmesg | grep -i virtax | tail -3").strip())
    say("kernel log of the copy: " + inside(there["machine"], "sh", "-c", "dmesg | grep -i virtax | tail -3").strip())
    copied = there["machine"]
    at = pelquin(copied, pid, "view")
    check("the copy stands at the chosen line", at["at"]["line"] == LINE, at["at"])
    check("it shows the wrong discount", at["values"]["discount"] == "Decimal('15')", at["values"]["discount"])
    count = "SELECT count(*) FROM orders WHERE customer = 'mira'"
    pelquin(copied, pid, "change", "discount", "Decimal('0.15')")
    after = pelquin(copied, pid, "step", "over")
    check("a step works out the right total", after["values"].get("total") == "Decimal('187.00')", after["values"].get("total"))
    check("the request runs to its end in the copy", pelquin(copied, pid, "step", "run")["state"] == "finished")
    check("the copy's database has the order", sql(copied, count) == "1", sql(copied, count))
    check("the live database does not", sql(shop, count) == "0", sql(shop, count))
    out = "import socket; socket.create_connection(('1.1.1.1', 443), 4)"
    try:
        inside(copied, "python", "-c", out)
        check("the copy cannot reach the internet", False)
    except Exception:
        inside(shop, "python", "-c", out)
        check("the copy cannot reach the internet, and the live machine can", True)

    again = copy(there["point"], "again", copy_net)
    at = pelquin(again, pid, "view")
    check("going back to the line gives the line and the first value again",
          at["at"]["line"] == LINE and at["values"]["discount"] == "Decimal('15')" and sql(again, count) == "0", at["values"]["discount"])


def run(what):
    try:
        what()
    except Exception:
        traceback.print_exc()
        failed.append("it broke off")
    print("FAIL: " + "; ".join(failed) if failed else "PASS", flush=True)
    sys.exit(bool(failed))


if __name__ == "__main__":
    run(main)
