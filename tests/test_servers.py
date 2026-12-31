"""Servers as people run them: gunicorn and uvicorn with several processes, not as root, and async. Runs in the shop's container."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
import urllib.request

APPS = '''
import asyncio, os, time

def answer(who):
    text = f"{who} {os.getpid()}"
    return text

def wsgi(environ, start):
    text = answer(environ["PATH_INFO"][1:])
    start("200 OK", [("Content-Type", "text/plain")])
    return [text.encode()]

async def look_up(who):
    await asyncio.sleep(0.01)
    return who.upper()

async def asgi(scope, receive, send):
    if scope["type"] != "http":
        return
    who = scope["path"][1:]
    name = await look_up(who)
    text = f"{name} {os.getpid()}"
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": text.encode()})
'''
os.makedirs("/tmp/servers", exist_ok=True)
os.chmod("/tmp/servers", 0o755)
APP = "/tmp/servers/apps.py"
with open(APP, "w") as f:
    f.write(APPS)
with open("/tmp/servers/slow.py", "w") as f:  # gunicorn's settings: a new process needs a while before it loads the program
    f.write("""import os, time
def post_fork(server, worker):
    end = time.monotonic() + 5
    while os.path.exists("/tmp/servers/slowly") and time.monotonic() < end:
        time.sleep(0.02)
""")
SYNC = next(i for i, l in enumerate(APPS.split("\n"), 1) if 'text = f"{who}' in l)
AWAIT = next(i for i, l in enumerate(APPS.split("\n"), 1) if "await look_up" in l)


def tool(pid, *words, ok=True):
    r = subprocess.run([sys.executable, "-m", "pelquin", str(pid), *map(str, words)], capture_output=True, text=True, cwd="/srv")
    if ok and r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout) if ok else r.stderr.strip()


class Get(threading.Thread):
    def __init__(self, port, who):
        super().__init__(daemon=True)
        self.url, self.text, self.took = f"http://127.0.0.1:{port}/{who}", None, None
        self.start()

    def run(self):
        begun = time.monotonic()
        with urllib.request.urlopen(self.url, timeout=30) as r:
            self.text = r.read().decode()
        self.took = time.monotonic() - begun

    def end(self):
        self.join(20)
        return self.text


class Servers(unittest.TestCase):
    port = 9300

    def serve(self, *words, settle=1.5, **how):
        Servers.port += 1
        words = [w.replace("PORT", str(self.port)) for w in words]
        self.server = subprocess.Popen(words, cwd="/tmp/servers", start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **how)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/warm", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.fail("the server did not open")
        time.sleep(settle)
        return self.server.pid

    def tearDown(self):
        os.killpg(self.server.pid, signal.SIGKILL)
        self.server.wait()

    def stops_once(self, pid, line, processes):
        """Whichever process gets the request, it stops there, and nobody else does."""
        set_ = tool(pid, "break", f"{APP}:{line}", "--if", "who == 'mira'")
        self.assertEqual(set_.get("processes", 1), processes, set_)
        self.assertNotIn("not in", set_)
        self.assertIn("ada", Get(self.port, "ada").end().lower())
        mira = Get(self.port, "mira")
        self.assertEqual(tool(pid, "wait", "--timeout", 10)["state"], "waiting")
        seen = tool(pid, "hold")
        self.assertEqual(seen["values"]["who"], "'mira'")
        return mira, set_

    def test_gunicorn_with_processes(self):
        pid = self.serve("gunicorn", "-w", "3", "-b", "127.0.0.1:PORT", "apps:wsgi")
        for _ in range(4):  # it lands in another process now and then
            mira, _ = self.stops_once(pid, SYNC, 3)
            self.assertEqual([Get(self.port, f"ada{i}").end().split()[0] for i in range(6)], [f"ada{i}" for i in range(6)], "the others serve")
            self.assertIn("text", tool(pid, "step", "over")["values"])
            tool(pid, "step", "run")
            self.assertTrue(mira.end().startswith("mira"))

    def test_a_replaced_process_gets_the_breakpoint_too(self):
        pid = self.serve("gunicorn", "-w", "2", "-b", "127.0.0.1:PORT", "apps:wsgi")
        tool(pid, "break", f"{APP}:{SYNC}", "--if", "who == 'mira'")
        waiting = subprocess.Popen([sys.executable, "-m", "pelquin", str(pid), "wait", "--timeout", "20"], cwd="/srv", stdout=subprocess.PIPE, text=True)
        old = {int(p) for p in tool(pid, "look")["processes"]} - {pid}
        for worker in old:
            os.kill(worker, signal.SIGTERM)
        time.sleep(4)
        self.assertFalse(old & {int(p) for p in tool(pid, "look")["processes"]})
        self.assertLess(self.timed("ada"), 1, "a new process must not stop by itself")
        mira = Get(self.port, "mira")
        self.assertEqual(json.loads(waiting.communicate(timeout=20)[0])["state"], "waiting")
        tool(pid, "release")
        self.assertTrue(mira.end().startswith("mira"))

    def test_a_process_that_is_still_loading_gets_it_when_it_is_done(self):
        pid = self.serve("gunicorn", "-c", "slow.py", "-w", "2", "-b", "127.0.0.1:PORT", "apps:wsgi")
        workers = {int(p) for p in tool(pid, "look")["processes"]} - {pid}
        open("/tmp/servers/slowly", "w").close()
        self.addCleanup(lambda: os.path.exists("/tmp/servers/slowly") and os.unlink("/tmp/servers/slowly"))
        old = max(workers)
        os.kill(old, signal.SIGTERM)
        time.sleep(1.5)
        new = max({int(p) for p in tool(pid, "look")["processes"]} - {pid} - workers)
        set_ = tool(pid, "break", f"{APP}:{SYNC}", "--if", "who == 'mira'")
        self.assertEqual(set_["processes"], 1, "the other one still loads")
        waiting = subprocess.Popen([sys.executable, "-m", "pelquin", str(pid), "wait", "--timeout", "20"], cwd="/srv", stdout=subprocess.PIPE, text=True)
        time.sleep(6)
        self.assertEqual(tool(new, "status")["state"], "armed")
        mira = Get(self.port, "mira")
        self.assertEqual(json.loads(waiting.communicate(timeout=20)[0])["state"], "waiting")
        tool(pid, "release")
        self.assertTrue(mira.end().startswith("mira"))
        self.assertEqual(tool(new, "status")["state"], "idle")

    def timed(self, who):
        get = Get(self.port, who)
        get.end()
        return get.took

    def test_not_as_root(self):
        pid = self.serve("gunicorn", "-w", "2", "--threads", "2", "-b", "127.0.0.1:PORT", "apps:wsgi", user=65534, group=65534, env={**os.environ, "HOME": "/tmp"})
        mira, _ = self.stops_once(pid, SYNC, 2)
        tool(pid, "step", "run")
        self.assertTrue(mira.end().startswith("mira"))

    def test_only_the_workers_are_not_root(self):
        pid = self.serve("gunicorn", "-u", "65534", "-g", "65534", "-w", "2", "-b", "127.0.0.1:PORT", "apps:wsgi")
        mira, _ = self.stops_once(pid, SYNC, 2)
        tool(pid, "step", "run")
        self.assertTrue(mira.end().startswith("mira"))

    def test_uvicorn_with_processes(self):
        pid = self.serve("uvicorn", "--workers", "2", "--port", "PORT", "apps:asgi")
        mira, set_ = self.stops_once(pid, AWAIT, 2)
        self.assertIn("event loop", set_["warning"])
        after = tool(pid, "step", "over")
        self.assertEqual((after["values"]["name"], after["at"]["function"]), ("'MIRA'", "asgi"), "a step goes over an await")
        tool(pid, "step", "run")
        self.assertTrue(mira.end().startswith("MIRA"))

    def test_an_event_loop_is_not_kept_waiting_long(self):
        pid = self.serve("uvicorn", "--port", "PORT", "apps:asgi")
        tool(pid, "break", f"{APP}:{AWAIT}", "--if", "who == 'mira'")
        mira = Get(self.port, "mira")
        time.sleep(0.3)
        self.assertIn(round(self.timed("ada")), (3, 4), "nobody captures here, so it goes on by itself")
        mira.end()

    def test_a_shell_above_the_server(self):
        pid = self.serve("sh", "-c", "gunicorn -w 2 -b 127.0.0.1:PORT apps:wsgi; true")
        mira, _ = self.stops_once(pid, SYNC, 2)
        tool(pid, "step", "run")
        mira.end()

    def test_a_program_that_runs_no_python(self):
        self.server = subprocess.Popen(["sleep", "60"], start_new_session=True)
        time.sleep(0.2)
        self.assertRegex(tool(self.server.pid, "break", f"{APP}:{SYNC}", ok=False), r"runs no Python; these do: .*1 \(python")

    def test_leaving_leaves_nothing(self):
        pid = self.serve("gunicorn", "-w", "2", "-b", "127.0.0.1:PORT", "apps:wsgi")
        mira, _ = self.stops_once(pid, SYNC, 2)
        self.assertIn("still held", tool(pid, "leave", ok=False))
        tool(pid, "step", "run")
        mira.end()
        worker = max(int(p) for p in tool(pid, "look")["processes"])
        threads = len(os.listdir(f"/proc/{worker}/task"))
        tool(pid, "leave")
        time.sleep(0.3)
        names = os.listdir(f"/proc/{worker}/task")
        self.assertEqual(len(names), threads - 1, names)
        self.assertEqual([f for f in os.listdir("/run/pelquin") if f != "code"], [])
        with open("/tmp/servers/ask.py", "w") as f:
            f.write("import sys\nopen('/tmp/servers/said', 'w').write(repr([sys.monitoring.get_tool(0), [m for m in sys.modules if 'pelquin' in m]]))\n")
        sys.remote_exec(worker, "/tmp/servers/ask.py")
        os.kill(worker, signal.SIGWINCH)  # it sleeps, see wake()
        time.sleep(0.5)
        with open("/tmp/servers/said") as f:
            self.assertEqual(f.read(), "[None, []]")
        mira, _ = self.stops_once(pid, SYNC, 2)  # and it can come again
        tool(pid, "step", "run")
        mira.end()


if __name__ == "__main__":
    if sys.argv[1:] in (["1/2"], ["2/2"]):  # two containers do one half each, at the same time
        names = unittest.TestLoader().getTestCaseNames(Servers)
        sys.argv[1:] = [f"Servers.{n}" for n in names[int(sys.argv[1][0]) - 1::2]]
    unittest.main()
