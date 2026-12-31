"""A Debug Adapter Protocol server, so that an editor such as VS Code can use Pelquin with its normal buttons.

The editor starts it and talks to it over standard input and output. It sets one breakpoint in the live program. When a
request reaches it, virtax copies the machine, the live request goes on, and the editor is shown the copy. Every step
after that happens in the copy. Python 3.9 or newer is enough here; the program being debugged needs 3.14.
"""
import json
import os
import posixpath
import queue
import re
import select
import shlex
import signal
import sys
import threading
import time
import traceback

from pelquin import live

NAME = "pelquin-%H%M%S"  # what a session calls everything it makes; `pelquin clean` looks for it
ONE = "Pelquin supports one breakpoint at a time, and this is not the first."
TAKEN = "The copy is already made. A new breakpoint needs a new debug session."


FAKE = re.compile(r"\s*fake\s+([^\W\d][\w.]*)\s*=(?!=)\s*(.+?)\s*$", re.S)


class Virtax:
    """The live machine and its copy. The tests put the shop in Docker in the place of this.

    `others` are machines that are captured at the same moment, such as the one with the database.
    """

    def __init__(self, machine, pid, network, name="pelquin", others=()):
        self.machine, self.pid, self.network, self.name = machine, pid, network, name
        self.all = [machine, *others]
        self.first = []                      # the captures taken before anybody waits
        self.quiet = None                    # what can keep several machines quiet while they are captured

    def ask(self, *words):
        return live.pelquin(self.machine, self.pid, *words)

    def prepare(self):
        from pelquin import together
        live.put_in(self.machine)
        self.addresses = [together.address(m) for m in self.all] if self.all[1:] else []
        try:
            self.ask("enter")                # now, while everything it needs is at hand; right after a capture it takes longer
        except live.Failed:
            pass                             # setting the breakpoint tries again, and says why
        self.first = together.prepare(self.all, self.name)
        if self.all[1:]:
            self.quiet = together.get_quiet(self.all)

    def forget(self):
        """Removes the first captures, and takes Pelquin out of the live machine. Called at the end, whether or not a copy was made."""
        for one in self.quiet or []:
            one.end()
        try:
            while self.first:
                live.vx("point", "remove", self.first.pop())
        finally:
            for word in ("disarm", "release", None):  # a request may still stand there, if the copy could not be made
                try:
                    live.leave(self.machine, self.pid)
                    break
                except live.Failed:
                    if not word:
                        raise
                    try:
                        self.ask(word)
                    except live.Failed:
                        pass

    def copy(self):
        """Copies the machines while the request stands at the line, and returns the copy and a way to clean up."""
        from pelquin import together
        from pelquin.session import Session
        points, copies = [], []
        try:
            if self.all[1:]:
                points, _ = together.capture_live(self.all, self.name, self.quiet)
                copies = together.start_copies(points, self.name, self.network)
                together.rejoin(copies, self.addresses)
                session = together.Together(copies, self.pid, self.network, self.name, self.addresses)
            else:
                points = [live.capture(self.machine, self.name)]
                time.sleep(live.SETTLE)
                copies = [live.copy(points[0], self.name, self.network)]
                session = Session(copies[0], self.pid, self.network, self.name)
            state = session.ask("status")
            if state["state"] != "held":
                raise live.Failed(f"the copy does not stand at the line: {state}")
        except Exception:
            self.remove(points, copies)
            raise
        return session, lambda: self.remove(points, copies, session)

    @staticmethod
    def remove(points, copies, session=None):
        """Removes every copy, those of the steps back too: they hold the live system's data."""
        from pelquin.session import remove_machine
        todo = [*([session.close] if session else []), *(lambda c=c: remove_machine(c) for c in copies),
                *(lambda p=p: live.vx("point", "remove", p) for p in points)]
        failed = None
        for one in todo:                     # one that fails does not keep the others
            try:
                one()
            except live.Failed as error:
                failed = error
        if failed:
            raise failed


class Refused(Exception):
    pass


class Adapter:
    def __init__(self, source, sink, backend=Virtax):
        self.source, self.sink, self.make = source, sink, backend
        self.writing = threading.Lock()
        self.sequence = 0
        self.lock = threading.RLock()        # guards what follows
        self.live = None                     # the backend, once attached
        self.network = None                  # the copies' network, if this session made it
        self.maps = []                       # (folder here, folder in the machine)
        self.armed = None                    # (file here, line, condition) of the breakpoint
        self.state = "idle"                  # idle, armed, copying, stopped, running, ended
        self.configured = threading.Event()
        self.closing = threading.Event()
        self.session = self.clean = self.shown = None
        self.waiter = None
        self.work = queue.Queue()            # what the copy is asked, one at a time

    # Messages.

    def send(self, message):
        with self.writing:
            self.sequence += 1
            body = json.dumps({"seq": self.sequence, **message}).encode()
            try:
                self.sink.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
                self.sink.flush()
            except (OSError, ValueError):
                pass                         # the editor is gone; cleaning up goes on

    def event(self, name, **body):
        self.send({"type": "event", "event": name, "body": body})

    def say(self, text, kind="console"):
        self.event("output", category=kind, output=text + "\n")

    def read(self):
        length = None
        while True:
            line = self.source.readline()
            if not line:
                return None
            if line in (b"\r\n", b"\n"):
                if length is None:
                    continue
                body = self.source.read(length)
                return json.loads(body) if len(body) == length else None
            name, _, value = line.partition(b":")
            if name.strip().lower() == b"content-length":
                length = int(value)

    def serve(self):
        threading.Thread(target=self.worker, daemon=True).start()
        try:
            while True:
                asked = self.read()
                if asked is None:
                    break
                if asked.get("type") != "request":
                    continue
                if asked["command"] in ("disconnect", "terminate"):
                    self.close()
                    self.reply(asked, {})
                    if asked["command"] == "disconnect":
                        return
                    self.event("terminated")
                elif asked["command"] in ("view", "variables", "setVariable", "evaluate"):
                    self.work.put(lambda asked=asked: self.answer(asked))
                else:
                    self.answer(asked)
        finally:
            self.close()                     # also when the editor dies without a word

    def worker(self):
        while True:
            self.work.get()()

    def answer(self, asked):
        handler = getattr(self, "on_" + asked["command"], None)
        try:
            if not handler:
                raise Refused(f"Pelquin does not support {asked['command']}")
            body, then = handler(asked.get("arguments") or {}) or ({}, None)
        except Exception as error:
            if not isinstance(error, (Refused, live.Failed)):
                traceback.print_exc()
            self.send({"type": "response", "request_seq": asked["seq"], "command": asked["command"], "success": False,
                       "message": str(error), "body": {"error": {"id": 1, "format": "{e}", "variables": {"e": str(error)},
                                                                 "showUser": True}}})
            return
        self.reply(asked, body)
        if then:
            then()

    def reply(self, asked, body):
        self.send({"type": "response", "request_seq": asked["seq"], "command": asked["command"], "success": True, "body": body})

    # Starting.

    def on_initialize(self, _):
        return {"supportsConfigurationDoneRequest": True, "supportsConditionalBreakpoints": True, "supportsStepBack": True,
                "supportsSetVariable": True, "supportsEvaluateForHovers": True, "supportsTerminateRequest": False}, None

    def on_attach(self, a):
        missing = [k for k in ("machine",) if not a.get(k)]
        if missing:
            raise Refused("the launch configuration needs: " + ", ".join(missing))
        if a.get("envFile"):
            take_environment(a["envFile"])
        self.maps = [(os.path.normpath(os.path.expanduser(m["localRoot"])), posixpath.normpath(m["remoteRoot"]))
                     for m in a.get("pathMappings") or []]
        name = str(a.get("copyName") or time.strftime(NAME))
        network = a.get("network")
        if not network:
            network = self.network = live.made("network", "create", "--name", name)["id"]
        self.live = self.make(str(a["machine"]), int(a.get("pid") or 1), str(network), name, a.get("with") or [])
        self.live.prepare()
        return {}, lambda: self.event("initialized")

    def on_configurationDone(self, _):
        self.configured.set()
        if self.state == "idle":
            self.say("No breakpoint is set, so nothing will stop.")

    # The breakpoint.

    def on_setBreakpoints(self, a):
        file = os.path.normpath(a["source"].get("path") or "")
        wanted = [(file, b["line"], b.get("condition") or None) for b in a.get("breakpoints") or []]
        with self.lock:
            if not self.live:
                raise Refused("attach first")
            if self.state not in ("idle", "armed"):
                return {"breakpoints": [{"verified": w == self.armed, "line": w[1], **({} if w == self.armed else {"message": TAKEN})}
                                        for w in wanted]}, None
            answers = [{"verified": False, "line": w[1], "message": ONE} for w in wanted]
            if self.state == "armed" and self.armed[0] == file and self.armed not in wanted:
                self.take_back()
            if self.state == "armed":
                if self.armed in wanted:
                    answers[wanted.index(self.armed)] = {"verified": True, "line": self.armed[1]}
            elif self.state == "idle" and wanted:
                _, line, condition = wanted[0]
                try:
                    set_ = self.live.ask("break", f"{self.there(file)}:{line}", *(["--if", condition] if condition else []))
                    for text in live.about(set_):
                        self.say(text, "stderr")
                    self.armed, self.state = wanted[0], "armed"
                    self.waiter = threading.Thread(target=self.wait, args=(self.armed,))
                    self.waiter.start()
                    answers[0] = {"verified": True, "line": line}
                except live.Failed as error:
                    answers[0]["message"] = plain(error)
            if len(wanted) > 1 or (wanted and self.armed and self.armed[0] != file):
                self.say(ONE)
            return {"breakpoints": answers}, None

    def take_back(self):
        """Removes the breakpoint. A request that reached it a moment ago is let go."""
        try:
            self.live.ask("disarm")
        except live.Failed:
            if self.live.ask("status")["state"] == "waiting":
                if not self.closing.is_set():
                    return                   # it has just fired: the copy is on its way
                try:
                    self.live.ask("release")
                except live.Failed:          # virtax or the time limit let it go first
                    if self.live.ask("status")["state"] == "waiting":
                        raise
        self.armed, self.state = None, "idle"

    def wait(self, mine):
        """Waits for a request to reach the breakpoint, then has the machine copied."""
        while True:
            try:
                self.live.ask("wait", "--timeout", "20")
                break
            except Exception as error:
                with self.lock:
                    if self.armed is not mine or self.closing.is_set():
                        return
                    try:
                        state = self.live.ask("status")
                    except Exception:
                        state = {"state": "gone", "note": plain(error)}
                    if state["state"] == "armed":
                        if state.get("note"):
                            self.say(state["note"], "stderr")
                        continue
                    if state["state"] == "waiting":
                        continue
                    self.state = "ended"
                    self.say(f"The breakpoint is gone: {state.get('note') or plain(error)}", "stderr")
                self.event("terminated")
                return
        with self.lock:
            if self.armed is not mine or self.closing.is_set():
                return
            self.state = "copying"
        self.say("A request reached the breakpoint. Copying the machine; the live request goes on.")
        try:
            session, clean = self.live.copy()
        except Exception as error:
            with self.lock:
                self.state = "ended"
            self.say(f"The machine could not be copied, and the live request goes on: {error}", "stderr")
            self.event("terminated")
            return
        with self.lock:
            self.session, self.clean = session, clean
        try:
            view = session.view()
        except Exception as error:
            self.say(f"The copy does not answer: {error}", "stderr")
            self.event("terminated")
            return
        self.configured.wait()
        if not self.closing.is_set():
            self.stopped(view, "breakpoint")

    def there(self, path):
        for here, there in self.maps:
            if path == here or path.startswith(here.rstrip(os.sep) + os.sep):
                return posixpath.join(there, *os.path.relpath(path, here).split(os.sep)) if path != here else there
        return path

    def here(self, path):
        for here, there in self.maps:
            if path == there or path.startswith(there.rstrip("/") + "/"):
                return os.path.join(here, *posixpath.relpath(path, there).split("/")) if path != there else here
        return path

    # The copy.

    def stopped(self, view, reason):
        with self.lock:
            self.shown, self.state = view, "stopped"
        self.event("stopped", reason=reason, threadId=1, allThreadsStopped=True)

    def need_stop(self):
        if self.state != "stopped":
            raise Refused("no request is stopped yet")

    def on_threads(self, _):
        return {"threads": [{"id": 1, "name": "the stopped request (copy)" if self.shown else "live program"}]}, None

    def on_stackTrace(self, a):
        self.need_stop()
        frames = []
        for i, f in enumerate(self.shown["stack"], 1):
            path = self.here(f["file"])
            source = {"name": posixpath.basename(f["file"])}
            source.update({"path": path} if os.path.exists(path) else {"origin": f"in the machine: {f['file']}"})
            frames.append({"id": i, "name": f["function"], "line": f["line"], "column": 1, "source": source})
        first = a.get("startFrame") or 0
        return {"stackFrames": frames[first:first + (a.get("levels") or len(frames))], "totalFrames": len(frames)}, None

    def on_scopes(self, a):
        self.need_stop()
        if a["frameId"] != 1:                # Pelquin reads the values of the innermost function only
            return {"scopes": []}, None
        return {"scopes": [{"name": "Locals", "presentationHint": "locals", "variablesReference": 1, "expensive": False}]}, None

    def on_variables(self, a):
        self.need_stop()
        if a["variablesReference"] != 1:
            return {"variables": []}, None
        return {"variables": [{"name": k, "value": v, "evaluateName": k, "variablesReference": 0}
                              for k, v in self.shown["values"].items()]}, None

    def on_setVariable(self, a):
        self.need_stop()
        self.shown = self.session.change(a["name"], a["value"])
        return {"value": self.shown["values"][a["name"]], "variablesReference": 0}, None

    def on_evaluate(self, a):
        self.need_stop()
        if a.get("frameId", 1) != 1:
            raise Refused("Pelquin works things out in the innermost function only")
        if a.get("context") == "repl" and (fake := FAKE.match(a["expression"])):
            gives = self.session.fake(*fake.groups())["gives"]
            return {"result": f"{fake[1]} gives {gives} in this copy", "variablesReference": 0}, None
        return {"result": self.session.value(a["expression"])["value"], "variablesReference": 0}, None

    def move(self, reason, action, body):
        with self.lock:
            self.need_stop()
            self.state = "running"

        def go():
            try:
                view = action()
            except Exception as error:
                self.say(plain(error), "stderr")
                if not self.closing.is_set():
                    try:
                        self.stopped(self.session.view(), "pause")
                    except Exception:
                        self.event("terminated")
                return
            if self.closing.is_set():
                return
            if view["state"] == "finished":
                self.state = "ended"
                self.say("The request ran to its end in the copy.")
                self.event("terminated")
            else:
                self.stopped(view, reason)
        return body, lambda: self.work.put(go)

    def on_next(self, _):
        return self.move("step", lambda: self.session.step("over"), {})

    def on_stepIn(self, _):
        return self.move("step", lambda: self.session.step("into"), {})

    def on_stepOut(self, _):
        return self.move("step", lambda: self.session.step("out"), {})

    def on_continue(self, _):
        return self.move("breakpoint", lambda: self.session.step("run"), {"allThreadsContinued": True})

    def on_stepBack(self, _):
        def back():
            self.session.back()
            return self.session.view()
        return self.move("step", back, {})

    # The end.

    def close(self):
        """Takes the breakpoint back if it has not fired, lets a waiting live request go, and removes the copy."""
        if self.closing.is_set():
            return
        self.closing.set()
        self.configured.set()
        with self.lock:
            if self.state == "armed":
                try:
                    self.take_back()
                except Exception as error:
                    self.say(f"The breakpoint could not be taken back: {plain(error)}", "stderr")
        if self.waiter and self.state != "idle":
            self.waiter.join()               # a copy that is being made is finished first, so that it can be removed
        if self.clean:
            try:
                self.clean()
            except Exception as error:
                self.say(f"The copy could not be removed: {plain(error)}", "stderr")
        if self.live:
            try:
                self.live.forget()
            except Exception as error:
                self.say(f"Something was left in the live machine: {plain(error)}", "stderr")
        if self.network:
            try:
                live.vx("network", "remove", self.network)
            except Exception as error:
                self.say(f"The copies' network could not be removed: {plain(error)}", "stderr")


def plain(error):
    text = str(error).strip()
    return text.rsplit("\n", 1)[-1] if text else type(error).__name__


def take_environment(path):
    """Reads VIRTAX_API and VIRTAX_API_KEY from a file of `export NAME=value` lines, so that no key is in launch.json."""
    try:
        with open(os.path.expanduser(path)) as f:
            words = shlex.split(f.read(), comments=True)
    except OSError as error:
        raise Refused(f"cannot read envFile: {error}") from None
    for word in words:
        name, equals, value = word.partition("=")
        if equals and name in ("VIRTAX_API", "VIRTAX_API_KEY"):
            os.environ[name] = value


def main(backend=Virtax):
    sink, sys.stdout = sys.stdout.buffer, sys.stderr   # nothing else may write among the messages
    adapter = Adapter(sys.stdin.buffer, sink, backend)

    def killed(*_):                                    # an editor in a hurry kills the adapter: clean up all the same
        if not adapter.closing.is_set():
            raise SystemExit

    signal.signal(signal.SIGTERM, killed)
    try:
        adapter.serve()
        end = time.monotonic() + 2                     # let the editor hang up first, or it reports a broken connection
        while (left := end - time.monotonic()) > 0 and select.select([0], [], [], left)[0] and os.read(0, 65536):
            pass
    finally:
        sys.stderr.flush()
        os._exit(0)                                    # do not wait for a `wait` that is still running in the machine


if __name__ == "__main__":
    main()
