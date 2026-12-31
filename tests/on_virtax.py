"""Test 1 on a real virtax cluster: a breakpoint in the live shop stops only in a copy.

Needs `vx` pointed at a cluster (ci/cluster.sh makes one) and ends in PASS or FAIL.
"""
import json
import sys
import threading
import traceback

from shop_on_virtax import APP, IMAGE, check, failed, line_of, open_shop as open_the_shop, say, sql
from pelquin.session import remove_machine
from pelquin.live import copy, capture, inside, made, pelquin, stop_in_a_copy, vx  # noqa: F401

ROUNDS = 3
LINE = line_of("total = price")
WHERE = f"{APP}:{LINE}"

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
    if who == "mira": mira.update(status=status, ms=round(t * 1000, 1), began=round(began, 3))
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


def open_shop():
    """The live shop, a machine with its customers, and a network for copies."""
    live_net, copy_net = made("network", "create", "--name", "live")["id"], made("network", "create", "--name", "copies")["id"]
    shop, pid = open_the_shop(live_net)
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
    for i in range(1, ROUNDS + 1):
        result = {}
        side = threading.Thread(target=lambda: result.update(load(34, 18)))
        side.start()
        there = stop_in_a_copy(shop, pid, WHERE, "customer == 'mira'", f"stopped-{i}", copy_net)
        say(f"round {i} of {ROUNDS}: the copy stands at the line: {there}")
        side.join()
        slow = result.pop("slow")
        hit = result["mira"]["began"] - 1
        getting_ready, at_it = (max([ms for began, ms in slow if (began >= hit) == after] or [100]) for after in (False, True))
        say(f"requests while it was captured: {result}")
        say(f"slowest live request (100 means at most 100): {getting_ready} ms around the first capture, {at_it} ms from the breakpoint on")
        check("every live request was answered", result["wrong"] == 0, result["wrong"])
        check("from the breakpoint on, the slowest live request took under half a second", at_it < 500, f"{at_it} ms")
        if i < ROUNDS:
            remove_machine(there["machine"])
            vx("point", "remove", there["point"])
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
