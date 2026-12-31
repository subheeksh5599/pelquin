"""The shop with its database in one virtax machine, and what the tests on virtax share."""
import os
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from pelquin.live import inside, made, put_in, vx  # noqa: E402

IMAGE = "docker.io/library/python:3.14-slim"
APP = "/srv/shop/app.py"
begun, failed = time.monotonic(), []

BUY = """
import sys, urllib.error, urllib.request
try: print(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:8000/checkout?customer={sys.argv[1]}&product=desk', method='POST'), timeout=60).status)
except urllib.error.HTTPError as e: print(e.code)
"""


def say(text):
    print(f"[{time.monotonic() - begun:6.1f} s] {text}", flush=True)


def check(what, right, seen=""):
    say(f"{'ok  ' if right else 'FAIL'} {what}" + (f": {seen}" if seen != "" else ""))
    if not right:
        failed.append(what)


def line_of(text):
    with open(f"{HERE}/../shop/app.py") as f:
        return next(i for i, l in enumerate(f, 1) if text in l)


def sql(machine, text):
    return inside(machine, "psql", "-U", "postgres", "-h", "/run/postgresql", "shop", "-Atc", text).strip()


def buy(machine, customer):
    return int(inside(machine, "python", "-c", BUY, customer))


def open_shop(network):
    """Makes the machine, sets the shop up in it and returns the machine and the shop's process."""
    boot = made("disk", "from-image", IMAGE, "--name", "shop-boot")["id"]
    vx("disk", "wait", boot, timeout=300)
    shop = made("machine", "create", boot, "--name", "shop", "--cpus", "2", "--memory", "1G", "--net", f"eth0={network}", "--wait", "--",
                "sh", "-c", "while [ ! -e /srv/go ]; do sleep 0.2; done; exec sh /srv/shop/start.sh")["id"]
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
    return shop, pid
