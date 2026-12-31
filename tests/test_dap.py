"""Speaks the Debug Adapter Protocol to pelquin/dap.py as an editor would, against the real shop in Docker.

There is no virtax here, so nothing is copied: the one shop is told to "hold", and is then debugged as a copy would be.
Step back needs a copy and is not tested here. Run it with `python3 tests/test_dap.py`; it needs Docker.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, ROOT)
IMAGE = os.environ.get("PELQUIN_IMAGE", "pelquin-shop:dev")
APP = os.path.join(ROOT, "shop", "app.py")
SOURCE = open(APP).read().split("\n")
TOTAL = next(i for i, l in enumerate(SOURCE, 1) if "total = price" in l)
CALL = next(i for i, l in enumerate(SOURCE, 1) if "status, answer = 200, checkout" in l)


def docker(*words):
    return subprocess.run(["docker", *words], capture_output=True, text=True, stdin=subprocess.DEVNULL)


def ask(shop, *words):
    from pelquin.live import Failed
    r = docker("exec", "-w", "/srv", shop, "python", "-m", "pelquin", "1", *map(str, words))
    if r.returncode:
        raise Failed(r.stderr.strip())
    return json.loads(r.stdout)


class DockerShop:
    """Stands where dap.Virtax stands. The shop in the container is both the live program and its own copy."""

    def __init__(self, machine, pid, network, name, others=()):
        self.machine = machine

    def ask(self, *words):
        return ask(self.machine, *words)

    def prepare(self):
        self.ask("status") if docker("exec", self.machine, "test", "-e", "/run/pelquin/1/sock").returncode == 0 else None

    def forget(self):
        pass

    def copy(self):
        self.ask("hold")
        return self, self.close

    def view(self):
        return self.ask("view")

    def value(self, expression):
        return self.ask("value", expression)

    def fake(self, name, expression):
        return self.ask("fake", name, expression)

    def change(self, name, expression):
        return self.ask("change", name, expression)

    def step(self, kind):
        return self.ask("step", kind)

    def close(self):
        if self.ask("status")["state"] == "held":
            self.ask("step", "run")


class Editor:
    def __init__(self, *adapter):
        adapter = adapter or (sys.executable, os.path.realpath(__file__), "--adapter")
        self.p = subprocess.Popen(adapter, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.seq, self.answers, self.events, self.output = 0, queue.Queue(), queue.Queue(), []
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        while True:
            head = self.p.stdout.readline()
            if not head:
                return
            assert head.startswith(b"Content-Length: "), head
            self.p.stdout.readline()
            m = json.loads(self.p.stdout.read(int(head.split(b":")[1])))
            if m["type"] == "response":
                self.answers.put(m)
            elif m["event"] == "output":
                self.output.append(m["body"]["output"])
            else:
                self.events.put(m)

    def tell(self, command, **arguments):
        self.seq += 1
        body = json.dumps({"seq": self.seq, "type": "request", "command": command, "arguments": arguments}).encode()
        self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.p.stdin.flush()
        m = self.answers.get(timeout=40)
        assert (m["request_seq"], m["command"]) == (self.seq, command), m
        return m

    def ok(self, command, **arguments):
        m = self.tell(command, **arguments)
        assert m["success"], m
        return m["body"]

    def expect(self, name):
        m = self.events.get(timeout=40)
        assert m["event"] == name, (m, self.output)
        return m["body"]

    def begin(self, shop, *breakpoints, file=APP, pid=1, network="none"):
        offered = self.ok("initialize", adapterID="pelquin")
        self.ok("attach", machine=shop, pid=pid, network=network, pathMappings=[{"localRoot": os.path.join(ROOT, "shop"), "remoteRoot": "/srv/shop"}])
        self.expect("initialized")
        set_ = self.ok("setBreakpoints", source={"path": file}, breakpoints=list(breakpoints))["breakpoints"]
        self.ok("configurationDone")
        return offered, set_

    def where(self):
        top = self.ok("stackTrace", threadId=1)["stackFrames"][0]
        return top["name"], top["line"]

    def values(self):
        scope, = self.ok("scopes", frameId=1)["scopes"]
        return {v["name"]: v["value"] for v in self.ok("variables", variablesReference=scope["variablesReference"])["variables"]}

    def go(self, command):
        self.ok(command, threadId=1)
        self.expect("stopped")
        return self.where()

    def end(self):
        self.ok("disconnect")
        self.p.wait(20)


class Adapter(unittest.TestCase):
    def setUp(self):
        self.editor = Editor()

    def tearDown(self):
        if self.editor.p.poll() is None:
            self.editor.p.stdin.close()
            self.editor.p.wait(40)
        self.editor.p.stdin.close()
        self.editor.p.stdout.close()
        self.assertEqual(ask(SHOP, "status")["state"], "idle", "the shop was left with a breakpoint or a stopped request")

    def buy(self, customer):
        code = ("import urllib.request as u, urllib.error as e\n"
                f"q = u.Request('http://127.0.0.1:8000/checkout?customer={customer}&product=desk', method='POST')\n"
                "try: print(u.urlopen(q, timeout=60).read().decode())\nexcept e.HTTPError as x: print(x.read().decode())")
        p = subprocess.Popen(["docker", "exec", SHOP, "python", "-c", code], stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.communicate)
        return p

    def answer(self, p):
        return json.loads(p.stdout.readline())

    def test_conditional_breakpoint_values_and_a_mended_order(self):
        e = self.editor
        offered, set_ = e.begin(SHOP, {"line": TOTAL, "condition": "customer == 'mira'"})
        for ability in ("supportsStepBack", "supportsConditionalBreakpoints", "supportsSetVariable", "supportsEvaluateForHovers"):
            self.assertTrue(offered[ability])
        self.assertEqual(set_, [{"verified": True, "line": TOTAL}])
        self.assertEqual(self.answer(self.buy("ada"))["total"], "220.00")
        self.assertTrue(e.events.empty(), "ada must not stop")
        mira = self.buy("mira")
        self.assertEqual(e.expect("stopped")["reason"], "breakpoint")
        self.assertEqual(len(e.ok("threads")["threads"]), 1)
        frames = e.ok("stackTrace", threadId=1)["stackFrames"]
        self.assertEqual([(f["name"], f["source"]["path"]) for f in frames], [("checkout", APP), ("do_POST", APP)])
        self.assertEqual(e.values()["discount"], "Decimal('15')")
        self.assertEqual(e.ok("scopes", frameId=2)["scopes"], [])
        self.assertEqual(e.ok("evaluate", expression="price * 2", frameId=1, context="hover")["result"], "Decimal('440')")
        self.assertFalse(e.tell("evaluate", expression="nothing_here", frameId=1)["success"])
        self.assertEqual(e.ok("evaluate", expression="fake db.fileno = 7", frameId=1, context="repl")["result"], "db.fileno gives 7 in this copy")
        self.assertEqual(e.ok("evaluate", expression="db.fileno()", frameId=1, context="repl")["result"], "7")
        self.assertEqual(e.ok("evaluate", expression="delattr(db, 'fileno')", frameId=1, context="repl")["result"], "None")
        self.assertEqual(e.ok("setVariable", variablesReference=1, name="discount", value="Decimal('0.15')")["value"], "Decimal('0.15')")
        self.assertGreater(e.go("next")[1], TOTAL)
        self.assertEqual(e.values()["total"], "Decimal('187.00')")
        e.ok("continue", threadId=1)
        e.expect("terminated")
        self.assertEqual(self.answer(mira)["total"], "187.00")
        e.end()

    def test_step_in_and_out(self):
        e = self.editor
        e.begin(SHOP, {"line": CALL})
        ada = self.buy("ada")
        e.expect("stopped")
        self.assertEqual(e.go("stepIn")[0], "checkout")
        self.assertEqual(e.go("stepOut")[0], "do_POST")
        e.ok("continue", threadId=1)
        e.expect("terminated")
        self.assertEqual(self.answer(ada)["total"], "220.00")
        e.end()

    def test_disconnect_while_armed_takes_the_breakpoint_back(self):
        e = self.editor
        e.begin(SHOP, {"line": TOTAL})
        self.assertEqual(ask(SHOP, "status")["state"], "armed")
        e.end()
        self.assertEqual(ask(SHOP, "status")["state"], "idle")
        self.assertEqual(self.answer(self.buy("ada"))["total"], "220.00")

    def test_an_editor_that_dies_takes_the_breakpoint_with_it(self):
        self.editor.begin(SHOP, {"line": TOTAL})
        self.editor.p.stdin.close()
        self.editor.p.wait(20)
        self.assertEqual(ask(SHOP, "status")["state"], "idle")

    def test_a_killed_adapter_takes_the_breakpoint_with_it(self):
        self.editor.begin(SHOP, {"line": TOTAL})
        self.editor.p.terminate()
        self.editor.p.wait(20)
        self.assertEqual(ask(SHOP, "status")["state"], "idle")

    def test_disconnect_while_stopped_leaves_nobody_waiting(self):
        e = self.editor
        e.begin(SHOP, {"line": TOTAL})
        ada = self.buy("ada")
        e.expect("stopped")
        e.end()
        self.assertEqual(self.answer(ada)["total"], "220.00")

    def test_only_one_breakpoint_and_it_can_be_moved(self):
        e = self.editor
        _, set_ = e.begin(SHOP, {"line": TOTAL}, {"line": CALL})
        self.assertEqual([b["verified"] for b in set_], [True, False])
        self.assertIn("one breakpoint at a time", set_[1]["message"])
        other = e.ok("setBreakpoints", source={"path": "/srv/other.py"}, breakpoints=[{"line": 3}])["breakpoints"]
        self.assertIn("one breakpoint at a time", other[0]["message"])
        moved = e.ok("setBreakpoints", source={"path": APP}, breakpoints=[{"line": CALL}])["breakpoints"]
        self.assertEqual(moved, [{"verified": True, "line": CALL}])
        ada = self.buy("ada")
        e.expect("stopped")
        self.assertEqual(e.where(), ("do_POST", CALL))
        e.end()
        self.answer(ada)

    def test_mistakes_are_explained(self):
        e = self.editor
        _, set_ = e.begin(SHOP, {"line": 1})
        self.assertIn("the next one is", set_[0]["message"])
        self.assertIn("no request is stopped", e.tell("next", threadId=1)["message"])
        self.assertIn("does not support", e.tell("restart")["message"])
        e.end()


if __name__ == "__main__":
    if "--adapter" in sys.argv:
        from pelquin import dap
        dap.main(DockerShop)
    SHOP = f"pelquin-editor-dap-{os.getpid()}"
    built = docker("build", "-q", "-t", IMAGE, ROOT)
    if built.returncode:
        sys.exit(built.stderr)
    started = docker("run", "-d", "--rm", "--name", SHOP, "--memory", "1g", "--cap-add", "SYS_PTRACE", "--network", "none", "-e", "PYTHONDONTWRITEBYTECODE=1", IMAGE)
    if started.returncode:
        sys.exit(started.stderr)
    try:
        for _ in range(100):
            if docker("exec", SHOP, "python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/', timeout=1)").returncode == 0:
                break
            time.sleep(0.1)
        else:
            sys.exit("the shop did not open")
        ask(SHOP, "break", f"/srv/shop/app.py:{TOTAL}")
        ask(SHOP, "disarm")
        result = unittest.main(verbosity=2, exit=False).result
    finally:
        docker("stop", "-t", "1", SHOP)
    sys.exit(not result.wasSuccessful())
