"""The part of Pelquin that runs inside the program being debugged.

It sets one breakpoint with sys.monitoring. When a request reaches it, only that request's thread waits until virtax has
captured the machine. Then this process is one of two things. In the original the request goes on as if nothing had been.
In a copy the thread stays at the line to be debugged. virtax's guest module says which: it writes "resumed" to the
kernel's log of a machine that was captured, and "carried" to the log of a copy. Outside virtax somebody has to say it, with
"release" or "hold". Without an answer the request goes on by itself, so a live server is never left standing.
"""
import gc
import json
import os
import queue
import re
import select
import socket
import sys
import sysconfig
import threading
import time
import types

TOOL = sys.monitoring.DEBUGGER_ID
EVENTS = sys.monitoring.events
DECIDE_WITHIN = 10.0  # seconds a live request may wait for "release" before it goes on by itself
LIBRARIES = tuple({os.path.realpath(sysconfig.get_path(p)) + os.sep for p in ("stdlib", "platstdlib", "purelib")})
COPIED = "/sys/kernel/virtax/restored"  # changes when a machine is started from a point
SAID = re.compile(rb"virtax[^;]*: (resumed|carried) \d+:")
OWN = os.path.dirname(os.path.realpath(__file__)) + os.sep


class Refused(Exception):
    """Something the person asking can put right."""


def codes_of(path):
    """Every code object that came from the file at `path`."""
    path = os.path.realpath(path)
    found, todo = {}, [o.__code__ for o in gc.get_objects() if isinstance(o, types.FunctionType)]
    while todo:
        code = todo.pop()
        if id(code) in found or os.path.realpath(code.co_filename) != path:
            continue
        found[id(code)] = code
        todo += [c for c in code.co_consts if isinstance(c, types.CodeType)]
    return list(found.values())


def short(value):
    try:
        text = repr(value)
    except Exception as error:
        text = f"<repr failed: {type(error).__name__}>"
    return text if len(text) <= 300 else text[:297] + "..."


def is_program(frame):
    path = os.path.realpath(frame.f_code.co_filename)
    return not path.startswith(LIBRARIES + (OWN,)) and not path.startswith("<")


def above(frame):
    while frame := frame.f_back:
        yield frame


def generation():
    try:
        with open(COPIED) as f:
            return f.read()
    except OSError:
        return None


class Debugger:
    def __init__(self):
        self.lock = threading.Lock()
        self.asks = queue.Queue()    # for the stopped thread: (what, arguments, where the answer goes)
        self.clear()

    def clear(self):
        self.state = "idle"          # idle, armed, waiting (at the line, undecided), held (a copy)
        self.condition = self.code = self.line = self.thread = self.frame = None
        self.note = None
        self.last = None             # the frame whose end is the end of the request
        self.mode = self.anchor = None
        self.born = None             # what virtax said this machine was when the request stopped
        self.answer = None           # where the answer to a running step goes
        self.reached = threading.Event()

    # Asked for from outside, on the listener's thread.

    def do_status(self):
        return {"state": self.state, "note": self.note}

    def do_arm(self, file, line, condition=None):
        with self.lock:
            if self.state != "idle":
                raise Refused(f"a breakpoint is already {self.state}")
            codes = codes_of(file)
            if not codes:
                raise Refused(f"no running code comes from {file}")
            lines = {l: c for c in codes for _, _, l in c.co_lines() if l and l != c.co_firstlineno}
            if line not in lines:
                later = min((l for l in lines if l > line), default=None)
                raise Refused(f"line {line} has no code to stop at" + (f"; the next one is {later}" if later else ""))
            self.clear()
            self.condition = compile(condition, "<condition>", "eval") if condition else None
            self.code, self.line, self.state = lines[line], line, "armed"
            sys.monitoring.register_callback(TOOL, EVENTS.LINE, self.on_line)
            sys.monitoring.set_local_events(TOOL, self.code, EVENTS.LINE)
            sys.monitoring.restart_events()
        return {"function": self.code.co_name, "line": line}

    def do_disarm(self):
        with self.lock:
            if self.state != "armed":
                raise Refused(f"nothing to take back: the state is {self.state}")
            sys.monitoring.set_local_events(TOOL, self.code, 0)
            self.clear()
        return {}

    def do_wait(self, timeout=60):
        if not self.reached.wait(timeout):
            raise Refused("no request reached the line in time" + (f" ({self.note})" if self.note else ""))
        return {"state": self.state}

    def do_release(self):
        return self.ask("release")

    def do_hold(self):
        return self.ask("hold")

    def ask(self, what, timeout=60, **arguments):
        if self.state not in ("waiting", "held"):
            raise Refused(f"no request is stopped: the state is {self.state}")
        answer = queue.Queue()
        self.asks.put((what, arguments, answer))
        try:
            result = answer.get(timeout=timeout)
        except queue.Empty:
            raise Refused("the program is still running and has not stopped again") from None
        if isinstance(result, Exception):
            raise result
        return result

    # On the threads of the program.

    def on_line(self, code, line):
        if self.state == "held":
            return self.while_stepping(sys._getframe(1))
        if code is not self.code or line != self.line:
            return sys.monitoring.DISABLE
        if self.state != "armed":
            return None
        frame = sys._getframe(1)
        if self.condition:
            try:
                if not eval(self.condition, frame.f_globals, frame.f_locals):
                    return None
            except Exception as error:
                self.note = f"the condition failed: {type(error).__name__}: {error}"
                return None
        with self.lock:
            if self.state != "armed":  # another request was faster
                return None
            sys.monitoring.set_local_events(TOOL, self.code, 0)
            self.asks = queue.Queue()
            self.state, self.thread, self.frame = "waiting", threading.get_ident(), frame
            mine = [f for f in (frame, *above(frame)) if is_program(f) and f.f_code.co_name != "<module>"]
            self.last = mine[-1] if mine else frame
        self.listen_to_virtax()
        self.reached.set()
        self.stand(frame)

    def listen_to_virtax(self):
        self.born = generation()
        if self.born is None:
            return
        try:
            log = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
            os.lseek(log, 0, os.SEEK_END)
        except OSError as error:
            self.note = f"cannot read the kernel's log: {error}"
            return
        threading.Thread(target=self.hear, args=(log, self.asks), daemon=True, name="pelquin-hear").start()

    def hear(self, log, asks):
        """Waits for virtax to say what this machine is now, and passes it to the stopped thread."""
        end = time.monotonic() + DECIDE_WITHIN
        with open(log, "rb", buffering=0) as log:
            while (left := end - time.monotonic()) > 0 and self.state == "waiting":
                if not select.select([log], [], [], min(left, 0.5))[0]:
                    continue
                try:
                    said = SAID.search(os.read(log.fileno(), 8192))
                except BlockingIOError:
                    continue
                except BrokenPipeError:  # lines were lost; the next read goes on after them
                    continue
                if said:
                    asks.put(("hold" if said[1] == b"carried" else "release", {}, queue.Queue()))
                    return

    def stand(self, frame):
        """The stopped thread waits here and does what it is asked."""
        self.frame = frame
        if self.answer:
            self.answer.put(self.view())
            self.answer = None
        while True:
            try:
                what, arguments, answer = self.asks.get(timeout=DECIDE_WITHIN if self.state == "waiting" else None)
            except queue.Empty:
                if self.born is not None and generation() != self.born:
                    self.state = "held"
                    continue
                self.clear()
                self.note = "nobody decided in time, so the request went on"
                return
            try:
                if what == "release":
                    if self.state != "waiting":
                        raise Refused("this is a copy; run it on instead")
                    self.clear()
                    answer.put({"state": "idle"})
                    return
                if what == "hold":
                    self.state = "held"
                    answer.put(self.view())
                elif self.state != "held":
                    raise Refused("say first whether this is the original or a copy")
                elif what == "step":
                    self.go(answer, **arguments)
                    return
                else:
                    answer.put(getattr(self, what)(**arguments))
            except Exception as error:
                answer.put(error)

    def view(self):
        stack = [{"function": f.f_code.co_name, "file": f.f_code.co_filename, "line": f.f_lineno}
                 for f in (self.frame, *above(self.frame)) if is_program(f)]
        return {"state": "held", "at": stack[0], "stack": stack,
                "values": {k: short(v) for k, v in self.frame.f_locals.items()}}

    def value(self, expression):
        return {"value": short(eval(expression, self.frame.f_globals, self.frame.f_locals))}

    def change(self, name, expression):
        if name not in self.frame.f_locals:
            raise Refused(f"there is no local value called {name} here")
        self.frame.f_locals[name] = eval(expression, self.frame.f_globals, self.frame.f_locals)
        return self.view()

    def go(self, answer, kind):
        if kind not in ("over", "into", "out", "run"):
            raise Refused(f"no such step: {kind}")
        self.answer, self.mode = answer, kind
        outer = list(above(self.frame))
        self.anchor = outer if kind == "out" else [self.frame, *outer]
        sys.monitoring.register_callback(TOOL, EVENTS.PY_RETURN, self.on_end)
        sys.monitoring.register_callback(TOOL, EVENTS.PY_UNWIND, self.on_end)
        sys.monitoring.set_events(TOOL, EVENTS.LINE | EVENTS.PY_RETURN | EVENTS.PY_UNWIND)
        sys.monitoring.restart_events()

    def while_stepping(self, frame):
        if threading.get_ident() != self.thread or self.mode in (None, "run") or not is_program(frame):
            return
        if self.mode == "into" or any(frame is f for f in self.anchor):
            self.mode = None
            self.stand(frame)

    def on_end(self, code, offset, value):
        if self.last is None or sys._getframe(1) is not self.last or threading.get_ident() != self.thread:
            return
        sys.monitoring.set_events(TOOL, 0)
        answer = self.answer
        self.clear()
        self.note = "the request ran to its end"
        if answer:
            answer.put({"state": "finished"})


debugger = None


def serve(listener):
    while True:
        caller, _ = listener.accept()
        threading.Thread(target=answer_one, args=(caller,), daemon=True, name="pelquin-answer").start()


def answer_one(caller):
    with caller, caller.makefile("rwb") as wire:
        try:
            asked = json.loads(wire.readline())
            what = asked.pop("do")
            if what in ("view", "value", "change", "step"):
                result = debugger.ask(what, **asked)
            else:
                result = getattr(debugger, "do_" + what)(**asked)
        except Exception as error:
            result = {"error": str(error) if isinstance(error, Refused) else f"{type(error).__name__}: {error}"}
        try:
            wire.write(json.dumps(result).encode() + b"\n")
        except OSError:
            pass


def start(path):
    """Called once in the program. A second call changes nothing."""
    global debugger
    if debugger:
        return
    sys.monitoring.use_tool_id(TOOL, "pelquin")
    if os.path.exists(path):
        os.unlink(path)
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(path)
    os.chmod(path, 0o600)
    listener.listen()
    debugger = Debugger()
    threading.Thread(target=serve, args=(listener,), daemon=True, name="pelquin").start()
