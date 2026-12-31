"""`--error --unexpected` on a real virtax cluster. Ends in PASS or FAIL.

A small server meets three errors. Two of them it names in an `except` itself, one of its own and one that comes out of a
library: those must stop nobody. The third is caught only by the `except Exception` around everything, as in most servers:
that one must stop, in a copy, while the live customer gets the usual answer. Then the same without `--unexpected`, where the
first error stops already, so that the first half cannot pass by chance.
"""
from shop_on_virtax import check, gone, inside, made, put_in, run, say, vx  # noqa: I001, it records what is made, so that it can be removed
from servers_on_virtax import machine, opened
from terminal_on_virtax import debug, left
from pelquin.live import pelquin

SERVER = '''
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SHARES = {"ada": 2, "mira": 0}


def shares(who):
    try:
        return SHARES[who]
    except KeyError:
        return 1


def amount(text):
    try:
        return json.loads(text)
    except ValueError:
        return 100


def split(who, text):
    total, parts = amount(text), shares(who)
    return total / parts


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        who, _, text = self.path[1:].partition("/")
        try:
            status, answer = 200, split(who, text or "100")
        except Exception as error:
            status, answer = 500, type(error).__name__
        self.send_response(status)
        self.end_headers()
        self.wfile.write(str(answer).encode())

    def log_message(self, *_):
        pass


ThreadingHTTPServer(("", 8100), Server).serve_forever()
'''
LINE = {what: next(i for i, l in enumerate(SERVER.split("\n"), 1) if what in l) for what in ("return SHARES[who]", "return total / parts")}
GET = """
import sys, urllib.error, urllib.request
try: r = urllib.request.urlopen('http://127.0.0.1:8100/' + sys.argv[1], timeout=60)
except urllib.error.HTTPError as e: r = e
print(r.status, r.read().decode())
"""


def main():
    server = machine("server", made("network", "create", "--name", "live")["id"], "512M",
                     ("sh", "-c", "while [ ! -e /srv/go ]; do sleep 0.2; done; exec python /srv/split.py"))
    inside(server, "mkdir", "-p", "/srv")
    vx("machine", "fs", "write", server, "/srv/split.py", data=SERVER.encode())
    put_in(server)
    inside(server, "touch", "/srv/go")
    opened(server, 8100)
    say("the server is open")
    before = left()

    def get(what):
        return inside(server, "python", "-c", GET, what).strip()

    def customers():
        """Those with an error that is named in an `except`, twice each, whether the breakpoint still waits after them, and mira."""
        named = [get(what) for what in ("guest", "ada/abc", "guest", "ada/abc")]
        return named, pelquin(server, 1, "status")["state"], get("mira")

    shown, (named, state, mira), code = debug(server, "1", ["--error", "--unexpected"], ["p who", "parts = 4", "n", "b", "o", "q"], customers)
    check("the command ends well", code == 0, code)
    check("errors that the program names itself get their usual answers", named == ["200 100.0", "200 50.0"] * 2, named)
    check("and they stop nobody", state == "armed", state)
    check("the live customer with the unexpected one gets the usual answer too", mira == "500 ZeroDivisionError", mira)
    check("the copy stands at the unexpected error", "raised ZeroDivisionError" in shown and f"/srv/split.py, line {LINE['return total / parts']}, in split" in shown)
    check("it is the customer's own request, with its values", "(copy)   'mira'" in shown and "parts = 0" in shown)
    check("a step goes on to where the error is caught", "in do_GET" in shown)
    check("a step back returns to the error", shown.count(f"line {LINE['return total / parts']}, in split") == 2)
    check("nothing is left behind", left() == before, f"{before} before, {left()} after")
    check("Pelquin has left the live server, which goes on", gone(server) and get("ada") == "200 50.0")

    shown, guest, code = debug(server, "1", ["--error"], ["q"], lambda: get("guest"))
    check("without --unexpected the first of them stops already", code == 0 and "raised KeyError" in shown and f"line {LINE['return SHARES[who]']}, in shares" in shown)
    check("and gets the usual answer live", guest == "200 100.0", guest)
    check("nothing is left behind after it", left() == before, f"{before} before, {left()} after")


if __name__ == "__main__":
    run(main)
