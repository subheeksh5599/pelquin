"""The part of Pelquin that runs inside the program being debugged.

It sets one breakpoint with sys.monitoring. When a request reaches it, only that request's thread waits until virtax has
captured the machine. Then this process is one of two things. In the original the request goes on as if nothing had been.
In a copy the thread stays at the line to be debugged. virtax's guest module says which: it writes "resumed" to the
kernel's log of a machine that was captured, and "carried" to the log of a copy. Outside virtax somebody has to say it, with
"release" or "hold". Without an answer the request goes on by itself, so a live server is never left standing.

It can also stop at an error instead of a line: see do_catch.
"""
import ast
import functools
import gc
import inspect
import json
import linecache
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
LOOP_DECIDE_WITHIN = 4.0  # the same where every other request of the process waits too, because one event loop serves them all
ONE_LOOP = ("this line runs in an event loop, which serves all requests of its process in turn: while virtax captures the machine, "
            "they all wait, not only the one that stopped")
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


@functools.lru_cache(maxsize=None)
def is_program_file(name):
    return not name.startswith("<") and not os.path.realpath(name).startswith(LIBRARIES + (OWN,))


def is_program(frame):
    return is_program_file(frame.f_code.co_filename)


@functools.lru_cache(maxsize=None)
def tries_in(file):
    """The file's try statements that handle something: the first and last line they guard, and the types they name."""
    try:
        tree = ast.parse("".join(linecache.getlines(file)))
    except (SyntaxError, ValueError):
        return []
    return [(n.body[0].lineno, n.body[-1].end_lineno, [h.type for h in n.handlers if h.type])
            for n in ast.walk(tree) if isinstance(n, (ast.Try, ast.TryStar)) and n.handlers]


def named(node, frame):
    """The types an `except` names. Only names and attributes are looked up; nothing is called."""
    if isinstance(node, ast.Tuple):
        return [t for one in node.elts for t in named(one, frame)]
    if isinstance(node, ast.Name):
        found = [space[node.id] for space in (frame.f_locals, frame.f_globals, frame.f_builtins) if node.id in space][:1]
    elif isinstance(node, ast.Attribute):
        found = [getattr(o, node.attr, None) for o in named(node.value, frame)]
    else:
        found = []
    return found


def is_expected(error, frame):
    """Whether the program says itself what to do with this error: an `except` around it names its type.

    `except Exception` and wider do not count: they catch what nobody expected. Goes by the file as it is on the disk.
    """
    for f in (frame, *above(frame)):
        if not is_program(f):
            continue
        for first, last, types_named in tries_in(f.f_code.co_filename):
            if first <= f.f_lineno <= last and f.f_code.co_firstlineno <= first:
                for kind in (k for node in types_named for k in named(node, f)):
                    if isinstance(kind, type) and kind not in (Exception, BaseException) and isinstance(error, kind):
                        return True
    return False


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
        self.log = None              # the kernel's log, opened by somebody who may
        self.lock = threading.Lock()
        self.seen = set()            # errors that have stopped a request: (type, file, line)
        self.asks = queue.Queue()    # for the stopped thread: (what, arguments, where the answer goes)
        self.clear()

    def clear(self):
        self.state = "idle"          # idle, armed, waiting (at the line, undecided), held (a copy)
        self.condition = self.code = self.line = self.thread = self.frame = None
        self.unexpected = False
        self.kind = self.error = None  # the type of error to stop at, and the one a request stopped at
        self.note = None
        self.last = None             # the frame whose end is the end of the request
        self.mode = self.anchor = None
        self.left = self.outcome = None  # the frame a step started in, and how it ended if it has
        self.born = None             # what virtax said this machine was when the request stopped
        self.answer = None           # where the answer to a running step goes
        self.reached = threading.Event()
        self.patience = DECIDE_WITHIN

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
        in_a_loop = self.code.co_flags & (inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR)
        return {"function": self.code.co_name, "line": line, **({"warning": ONE_LOOP} if in_a_loop else {})}

    def do_catch(self, kind=None, again=False, condition=None, unexpected=False):
        """Stops the first request in which an error reaches the program's own code, at the line it reaches first.

        An error raised inside a library counts from the moment it comes out into the program. Python does not know yet
        whether somebody will handle it, so an error that the program expects and handles counts too; `kind`, the name
        of a type or of one it derives from, narrows it. `condition` is an expression that must be true at the line, where
        the error is called `error`. `unexpected` leaves out errors that an `except` around them names, see is_expected.
        Without `kind`, only kinds of Exception count. An error that has already stopped a request does not stop another, unless `again` forgets those.
        """
        with self.lock:
            if self.state != "idle":
                raise Refused(f"a breakpoint is already {self.state}")
            self.clear()
            if again:
                self.seen.clear()
            self.condition = compile(condition, "<condition>", "eval") if condition else None
            self.kind, self.unexpected, self.state = kind, unexpected, "armed"
            sys.monitoring.register_callback(TOOL, EVENTS.RAISE, self.on_error)
            sys.monitoring.set_events(TOOL, EVENTS.RAISE)
        return {"catching": kind or "any error"}

    def do_disarm(self):
        with self.lock:
            if self.state != "armed":
                raise Refused(f"nothing to take back: the state is {self.state}")
            self.stop_watching()
            self.clear()
        return {}

    def do_leave(self):
        """Takes everything back that start() did. A new breakpoint brings Pelquin in again."""
        with self.lock:
            if self.state != "idle":
                raise Refused(f"a breakpoint is still {self.state}")
            forget()
        return {}

    def do_wait(self, timeout=60):
        if not self.reached.wait(timeout):
            raise Refused("no request reached the line in time" + (f" ({self.note})" if self.note else ""))
        return {"state": self.state}

    def do_release(self):
        return self.ask("release")

    def do_hold(self):
        return self.ask("hold")

    def stop_watching(self):
        if self.code:
            sys.monitoring.set_local_events(TOOL, self.code, 0)
        else:
            sys.monitoring.set_events(TOOL, 0)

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
        if self.meets(frame):
            self.stop_at(frame)

    def meets(self, frame, **more):
        if not self.condition:
            return True
        try:
            return eval(self.condition, frame.f_globals, {**frame.f_locals, **more} if more else frame.f_locals)
        except Exception as error:
            self.note = f"the condition failed: {type(error).__name__}: {error}"
            return False

    def on_error(self, code, offset, error):
        """Called for every error in every frame it passes through, so it leaves early when it can."""
        if self.state != "armed" or not self.wanted(error):
            return
        frame = sys._getframe(1)
        place = (type(error), code.co_filename, frame.f_lineno)
        if place in self.seen or not is_program(frame):
            return
        came = error.__traceback__  # the frames it has passed, this one first
        while came and (came := came.tb_next):
            if is_program(came.tb_frame):  # it was seen further in, where it reached the program
                return
        if self.unexpected and is_expected(error, frame):
            return
        if self.meets(frame, error=error):
            self.stop_at(frame, error, place)

    def wanted(self, error):
        if self.kind is None:
            return isinstance(error, Exception)
        return any(self.kind in (t.__name__, f"{t.__module__}.{t.__qualname__}") for t in type(error).__mro__)

    def stop_at(self, frame, error=None, place=None):
        with self.lock:
            if self.state != "armed":  # another request was faster
                return
            self.stop_watching()
            if place:
                self.seen.add(place)
            self.asks = queue.Queue()
            self.state, self.thread, self.frame, self.error = "waiting", threading.get_ident(), frame, error
            mine = [f for f in (frame, *above(frame)) if is_program(f) and f.f_code.co_name != "<module>"]
            self.last = mine[-1] if mine else frame
            loops = sys.modules.get("asyncio.events")  # not imported here: that takes a while, and a program without it has no loop
            if loops and loops._get_running_loop() is not None:
                self.patience, self.note = LOOP_DECIDE_WITHIN, ONE_LOOP
        self.listen_to_virtax()
        self.reached.set()
        self.stand(frame)

    def listen_to_virtax(self):
        self.born = generation()
        if self.born is None:
            return
        try:
            log = os.dup(self.log) if self.log is not None else os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
            os.lseek(log, 0, os.SEEK_END)
        except OSError as error:
            self.note = f"cannot read the kernel's log: {error}"
            return
        threading.Thread(target=self.hear, args=(log, self.asks), daemon=True, name="pelquin-hear").start()

    def hear(self, log, asks):
        """Waits for virtax to say what this machine is now, and passes it to the stopped thread."""
        end = time.monotonic() + self.patience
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
                what, arguments, answer = self.asks.get(timeout=self.patience if self.state == "waiting" else None)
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
        seen = {"state": "held", "at": stack[0], "stack": stack,
                "values": {k: short(v) for k, v in self.frame.f_locals.items()}}
        if self.outcome:
            seen["outcome"] = self.outcome  # of the function that the last step started in
        if self.error:
            seen["raised"] = {"type": type(self.error).__name__, "text": str(self.error)}
        return seen

    def value(self, expression):
        return {"value": short(eval(expression, self.frame.f_globals, self.frame.f_locals))}

    def change(self, name, expression):
        if name not in self.frame.f_locals:
            raise Refused(f"there is no local value called {name} here")
        self.frame.f_locals[name] = eval(expression, self.frame.f_globals, self.frame.f_locals)
        return self.view()

    def fake(self, name, expression):
        """From now on every call of the function `name` gives this value, and does nothing else. Only in this copy."""
        where, _, last = name.rpartition(".")
        result = eval(expression, self.frame.f_globals, self.frame.f_locals)

        def stand_in(*_, **__):
            return result
        if where:
            owner = eval(where, self.frame.f_globals, self.frame.f_locals)
            if not callable(getattr(owner, last, None)):
                raise Refused(f"there is no function called {name} here")
            setattr(owner, last, stand_in)
        elif callable(self.frame.f_locals.get(name)) and self.frame.f_locals is not self.frame.f_globals:
            self.frame.f_locals[name] = stand_in
        elif callable(self.frame.f_globals.get(name)):
            self.frame.f_globals[name] = stand_in
        else:
            raise Refused(f"there is no function called {name} here")
        return {"fake": name, "gives": short(result)}

    def go(self, answer, kind):
        if kind not in ("over", "into", "out", "run"):
            raise Refused(f"no such step: {kind}")
        self.answer, self.mode, self.error = answer, kind, None
        self.left, self.outcome = self.frame, None
        outer = list(above(self.frame))
        self.anchor = outer if kind == "out" else [self.frame, *outer]
        sys.monitoring.register_callback(TOOL, EVENTS.LINE, self.on_line)  # not there yet if it stopped at an error
        sys.monitoring.register_callback(TOOL, EVENTS.PY_RETURN, self.on_end)
        sys.monitoring.register_callback(TOOL, EVENTS.PY_UNWIND, self.on_unwind)
        sys.monitoring.set_events(TOOL, EVENTS.LINE | EVENTS.PY_RETURN | EVENTS.PY_UNWIND)
        sys.monitoring.restart_events()

    def while_stepping(self, frame):
        if threading.get_ident() != self.thread or self.mode in (None, "run") or not is_program(frame):
            return
        if self.mode == "into" or any(frame is f for f in self.anchor):
            self.mode = None
            self.stand(frame)

    def on_end(self, code, offset, value):
        self.ended(sys._getframe(1), {"returned": value})

    def on_unwind(self, code, offset, error):
        self.ended(sys._getframe(1), {"raised": error})

    def ended(self, frame, how):
        if self.last is None or threading.get_ident() != self.thread:
            return
        if frame is self.left:
            self.outcome = {k: short(v) for k, v in how.items()}
        if frame is not self.last:
            return
        sys.monitoring.set_events(TOOL, 0)
        answer, outcome = self.answer, self.outcome
        self.clear()
        self.note = "the request ran to its end"
        if answer:
            answer.put({"state": "finished", **({"outcome": outcome} if outcome else {})})


debugger = listener = own = None


def serve(listener):
    while True:
        try:
            caller, _ = listener.accept()
        except OSError:  # Pelquin leaves
            return
        threading.Thread(target=answer_one, args=(caller,), daemon=True, name="pelquin-answer").start()


def answer_one(caller):
    with caller, caller.makefile("wb") as wire:
        try:
            line, handed, _, _ = socket.recv_fds(caller, 65536, 1)
            while line and not line.endswith(b"\n"):
                line += caller.recv(65536)
            asked = json.loads(line)
            if handed:
                if debugger.log is not None:
                    os.close(debugger.log)
                debugger.log = handed[0]
            what = asked.pop("do")
            if what in ("view", "value", "change", "fake", "step"):
                result = debugger.ask(what, **asked)
            else:
                result = getattr(debugger, "do_" + what)(**asked)
        except Exception as error:
            result = {"error": str(error) if isinstance(error, Refused) else f"{type(error).__name__}: {error}"}
        try:
            wire.write(json.dumps(result).encode() + b"\n")
        except OSError:
            pass


def forget():
    """Leaves nothing in the program: no callbacks, no thread, no socket and no module."""
    global debugger, listener
    if not debugger:
        return
    sys.monitoring.set_events(TOOL, 0)
    if debugger.code:
        sys.monitoring.set_local_events(TOOL, debugger.code, 0)
    for event in (EVENTS.LINE, EVENTS.RAISE, EVENTS.PY_RETURN, EVENTS.PY_UNWIND):
        sys.monitoring.register_callback(TOOL, event, None)
    sys.monitoring.free_tool_id(TOOL)
    if debugger.log is not None:
        os.close(debugger.log)
    if os.getpid() == own:
        try:
            listener.shutdown(socket.SHUT_RDWR)  # wakes the thread that waits in accept()
        except OSError:
            pass
    listener.close()
    debugger = listener = None
    for name in ("pelquin.inside", "pelquin"):
        sys.modules.pop(name, None)


def forget_in_child():
    """A process that the program starts by fork has the breakpoint, but not the thread that answers for it."""
    try:
        forget()
    except Exception:  # whatever it is, it must not stop the program's new process
        pass


def start(path):
    """Called once in the program. A second call changes nothing."""
    global debugger, listener, own
    if debugger:
        return
    sys.monitoring.use_tool_id(TOOL, "pelquin")
    if os.path.exists(path):
        os.unlink(path)
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(path)
    os.chmod(path, 0o600)
    listener.listen()
    debugger, own = Debugger(), os.getpid()
    os.register_at_fork(after_in_child=forget_in_child)
    threading.Thread(target=serve, args=(listener,), daemon=True, name="pelquin").start()
