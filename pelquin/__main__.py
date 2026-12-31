"""The part of Pelquin that is run in the machine, next to the program. `live.py` runs it from outside.

A server often has several processes that share the work. A breakpoint is set in all of them, also in those that start while
it waits, and the first request that reaches it in any of them is the one that stops.
"""
import argparse
import glob
import json
import os
import select
import shutil
import signal
import socket
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HOME = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
RUN = "/run/pelquin"
LET_IN = 10.0  # seconds a program has to let Pelquin in


NOT_LOADED = "no running code comes from"  # as inside.py says it


class Refused(Exception):
    pass


class Asleep(Refused):
    """The program has not run a line of Python since it was asked to let Pelquin in. It does so when it wakes."""


# One process.

def place(pid):
    return f"{RUN}/{pid}/sock"


def ask(s, do, fd=None, **arguments):
    line = json.dumps({"do": do, **arguments}).encode() + b"\n"
    if fd is None:
        s.sendall(line)
    else:
        socket.send_fds(s, [line], [fd])


def answered(s):
    with s.makefile("rb") as wire:
        line = wire.readline()
    if not line:
        raise Refused("the program ended before it answered")
    answer = json.loads(line)
    if "error" in answer:
        raise Refused(answer["error"])
    return answer


def call(pid, do, **arguments):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(place(pid))
        ask(s, do, **arguments)
        return answered(s)


def is_in(pid):
    try:
        call(pid, "status")
        return True
    except (OSError, Refused):
        return False


def wake(pid, is_worker):
    """A program enters Pelquin between two lines of Python, and a server that waits for requests may sleep for many seconds.

    A signal that the program handles wakes it. SIGCHLD says "look after your children", which is harmless at any time.
    SIGWINCH says that a window has a new size, and gunicorn's workers handle it by doing nothing. Its first process would
    end the workers, so that one never gets it. A signal that the program does not handle is never sent.
    """
    try:
        with open(f"/proc/{pid}/status") as f:
            handled = int(next(line for line in f if line.startswith("SigCgt")).split()[1], 16)
        for number in (signal.SIGCHLD, *([signal.SIGWINCH] if is_worker else [])):
            if handled >> (number - 1) & 1:
                os.kill(pid, number)
                return
    except (OSError, StopIteration, ValueError):
        pass


def attach(pid, is_worker=False):
    """Gets Pelquin into a running Python program, without restarting it. The program need not run as root."""
    if is_in(pid):
        return
    folder = os.path.dirname(place(pid))
    try:
        with open(f"/proc/{pid}/status") as f:
            ids = {k: int(v.split()[1]) for k, _, v in (line.partition(":") for line in f) if k in ("Uid", "Gid")}
        os.makedirs(folder, exist_ok=True)
        os.chmod(folder, 0o700)
        os.chown(folder, ids["Uid"], ids["Gid"])
        with tempfile.NamedTemporaryFile("w", suffix=".py", dir=folder, delete=False) as f:
            f.write(f"import sys\nsys.path.append({HOME!r})\ntry:\n    import pelquin.inside\n"
                    f"finally:\n    sys.path.remove({HOME!r})\npelquin.inside.start({place(pid)!r})\n")
        os.chown(f.name, ids["Uid"], ids["Gid"])
    except OSError as error:
        raise Refused(f"cannot get into process {pid}: {error}") from None
    try:
        sys.remote_exec(pid, f.name)
    except (OSError, RuntimeError) as error:
        os.unlink(f.name)
        raise Refused(f"cannot get into process {pid}: {error}") from None
    begun, pokes = time.monotonic(), [0.3, 1, 3]
    while (passed := time.monotonic() - begun) < LET_IN:
        if is_in(pid):
            os.unlink(f.name)
            return
        if pokes and passed > pokes[0]:
            pokes.pop(0)
            wake(pid, is_worker)
        time.sleep(0.05)
    raise Asleep(f"process {pid} did not let Pelquin in within {LET_IN:.0f} s; its main thread may be busy or asleep")


def arm(pid, do, arguments, is_worker=False):
    attach(pid, is_worker)
    try:
        log = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)  # virtax says there what a machine is; only root may read it
    except OSError:
        log = None
    try:
        return call(pid, do, fd=log, **arguments)
    finally:
        if log is not None:
            os.close(log)


# All processes of a server.

def processes():
    """Every process: its parent, its session and what it runs."""
    found = {}
    for path in glob.glob("/proc/[0-9]*/stat"):
        try:
            with open(path) as f:
                rest = f.read().rpartition(")")[2].split()
            pid = int(path.split("/")[2])
            found[pid] = (int(rest[1]), int(rest[3]), os.path.basename(os.readlink(f"/proc/{pid}/exe")))
        except PermissionError:
            found[pid] = (int(rest[1]), int(rest[3]), "?")
        except (OSError, IndexError, ValueError):
            pass  # it has just ended, or is the kernel's
    return found


def family(root):
    """The process and those below it that run Python and belong to the same session, as a server's workers do."""
    all_ = processes()
    if root not in all_:
        raise Refused(f"there is no process {root}")
    session, members, todo = all_[root][1], [], [root]
    while todo:
        pid = todo.pop()
        if all_[pid][1] == session and pid != os.getpid():
            if all_[pid][2].startswith("python") and "multiprocessing.resource_tracker" not in command(pid):
                members.append(pid)
            todo += [p for p, (parent, _, _) in all_.items() if parent == pid]
    if all_[root][2] == "?":
        raise Refused(f"this user may not look into process {root}; Pelquin needs to be root in the machine")
    if not members:
        others = [f"{pid} ({command(pid)})" for pid, (_, _, exe) in all_.items() if exe.startswith("python") and pid != os.getpid()]
        raise Refused(f"process {root} runs no Python" + (f"; these do: {', '.join(sorted(others))}" if others else ", and no other one does"))
    return sorted(members)


def command(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode(errors="replace").strip()[:160]
    except OSError:
        return "?"


def note(root, name, value=None):
    """What one call of this command leaves for the next. It lies in memory, so a copy has it too."""
    path = f"{RUN}/{root}.{name}"
    if value is None:
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    with open(path + ".new", "w") as f:
        json.dump(value, f)
    os.replace(path + ".new", path)


def forget(root, *names):
    for name in names:
        try:
            os.unlink(f"{RUN}/{root}.{name}")
        except OSError:
            pass


def stopped_in(root):
    return note(root, "at") or root


def set_everywhere(root, do, arguments):
    members = family(root)
    for pid in members:
        try:
            state = call(pid, "status")["state"]
        except (OSError, Refused):
            continue
        if state != "idle":
            raise Refused(f"a breakpoint is already {state}")
    forget(root, "at", "asked")

    def one(pid):
        try:
            return arm(pid, do, arguments, pid != root), None
        except (OSError, Refused) as error:
            return None, error
    with ThreadPoolExecutor(len(members)) as pool:
        results = list(pool.map(one, members))
    done = [r for r, _ in results if r]
    if not done:
        raise Refused(str(results[-1][1]))
    late = [pid for pid, (_, why) in zip(members, results) if isinstance(why, Asleep)]
    # These may never load the file, like a server's first process. Or they have only just started, and will.
    loading = [pid for pid, (_, why) in zip(members, results) if why and NOT_LOADED in str(why)]
    note(root, "asked", {"do": do, "arguments": arguments, "known": members, "late": late, "loading": loading})
    answer = dict(next((r for r in done if "warning" in r), done[0]))
    if len(members) > 1:
        answer["processes"] = len(done)
        silent = [f"{pid}: {why}" for pid, (_, why) in zip(members, results) if why and pid not in loading]
        if silent:
            answer["not in"] = silent
    return answer


def enter(root):
    """Gets Pelquin into all processes and sets nothing. One after the other, so that the others can serve meanwhile."""
    entered = []
    for pid in family(root):
        try:
            attach(pid, pid != root)
            entered.append(pid)
        except (OSError, Refused):
            pass  # setting the breakpoint tries again, and says why
    return {"entered": entered}


def wait(root, timeout):
    """Until a request has stopped in one of the processes. The breakpoint is then taken back in all others."""
    end = time.monotonic() + timeout
    asked = note(root, "asked") or {}
    known, joined, waiting, why = set(asked.get("known") or [root]), [], {}, None
    late, over, arming = set(asked.get("late") or []), threading.Event(), threading.Lock()

    def join(pid):
        for pause in (0, 0.5, 1, 2, 4, 8, 16):  # a process that has just started may not have loaded the file yet
            if over.wait(pause):
                return
            try:
                attach(pid, pid != root)
                with arming:
                    if over.is_set():
                        return
                    arm(pid, asked["do"], asked["arguments"], pid != root)
                    joined.append(pid)
                return
            except (OSError, Refused) as error:
                if NOT_LOADED not in str(error):
                    return

    def listen(pid):
        s = socket.socket(socket.AF_UNIX)
        try:
            s.connect(place(pid))
            ask(s, "wait", timeout=max(end - time.monotonic(), 0.1))
            waiting[s] = pid
        except OSError:
            s.close()
    for pid in known - late - set(asked.get("loading") or []):  # those are listened to once they have it
        listen(pid)
    if not waiting:
        raise Refused(f"Pelquin is not in process {root}; set a breakpoint first")
    for pid in asked.get("loading") or []:
        threading.Thread(target=join, args=(pid,), daemon=True).start()
    while time.monotonic() < end + 2 and (waiting or time.monotonic() < end):
        for s in select.select(list(waiting), [], [], 0.5)[0]:
            pid = waiting.pop(s)
            try:
                with s:
                    answer = answered(s)
            except (OSError, Refused) as error:
                why = error
                continue
            note(root, "at", pid)
            with arming:  # nobody gets the breakpoint after this
                over.set()
            for other in [*waiting.values(), *joined]:
                for word in ("disarm", "release"):  # release, if another request reached it at the same moment
                    try:
                        call(other, word)
                        break
                    except (OSError, Refused):
                        pass
            return answer
        if asked:
            while joined:
                listen(joined.pop())
            for pid in [p for p in late if is_in(p)]:  # it slept when the breakpoint was set, and a request woke it
                late.discard(pid)
                note(root, "asked", {**asked, "known": sorted(known), "late": sorted(late)})
                threading.Thread(target=join, args=(pid,), daemon=True).start()
            try:
                new = set(family(root)) - known
            except Refused:
                new = set()
            for pid in new:  # a server replaces its workers now and then
                known.add(pid)
                note(root, "asked", {**asked, "known": sorted(known), "late": sorted(late)})
                threading.Thread(target=join, args=(pid,), daemon=True).start()
    raise Refused(str(why or "no request reached the line in time"))


def status(root):
    found = []
    for pid in {stopped_in(root), *((note(root, "asked") or {}).get("known") or [])}:
        try:
            found.append(call(pid, "status"))
        except (OSError, Refused):
            pass
    if not found:
        raise Refused(f"Pelquin is not in process {root}; set a breakpoint first")
    order = ("held", "waiting", "armed", "idle")
    return min(found, key=lambda s: (order.index(s["state"]), not s["note"]))


def disarm(root):
    why, done = None, False
    for pid in {root, *((note(root, "asked") or {}).get("known") or [])}:
        try:
            call(pid, "disarm")
            done = True
        except (OSError, Refused) as error:
            why = why or error
    if not done:
        raise Refused(str(why) if isinstance(why, Refused) else f"Pelquin is not in process {root}; set a breakpoint first")
    forget(root, "asked")
    return {}


def leave():
    """Takes Pelquin out of every program in this machine, as if it had never been there."""
    left = []
    for path in glob.glob(f"{RUN}/*/sock"):  # all or none
        try:
            state = call(int(path.split("/")[-2]), "status")["state"]
        except (OSError, Refused):
            continue
        if state != "idle":
            raise Refused(f"a breakpoint is still {state}")
    for path in glob.glob(f"{RUN}/*/sock"):
        pid = int(path.split("/")[-2])
        try:
            call(pid, "leave")
            left.append(pid)
        except OSError:
            pass  # the program has ended
    for entry in glob.glob(f"{RUN}/*"):
        if os.path.basename(entry) == "code":  # what runs now; live.py removes it
            continue
        shutil.rmtree(entry) if os.path.isdir(entry) else os.unlink(entry)
    return {"left": sorted(left)}


def look(root):
    """What there is to debug, without touching it."""
    members = family(root)
    return {"python": ".".join(map(str, sys.version_info[:3])), "can enter": hasattr(sys, "remote_exec"), "root": os.geteuid() == 0,
            "virtax": os.path.exists("/sys/kernel/virtax/restored"), "processes": {pid: command(pid) for pid in members}}


def main():
    p = argparse.ArgumentParser(prog="python -m pelquin", description=__doc__)
    p.add_argument("pid", type=int, help="the server's first process")
    sub = p.add_subparsers(dest="do", required=True)
    b = sub.add_parser("break", help="set a breakpoint that fires once")
    b.add_argument("where", metavar="FILE:LINE")
    b.add_argument("--if", dest="condition")
    e = sub.add_parser("catch", help="stop at the first error that reaches the program's own code")
    e.add_argument("--type", dest="kind", help="only errors of this type, or of types derived from it")
    e.add_argument("--again", action="store_true", help="also stop at errors that stopped a request before")
    e.add_argument("--if", dest="condition", help="only when this is true at the line, where the error is called `error`")
    e.add_argument("--unexpected", action="store_true", help="not at errors that an `except` around them names")
    w = sub.add_parser("wait", help="wait until a request reaches the line")
    w.add_argument("--timeout", type=float, default=60)
    for name, text in (("enter", "get into the program, and set nothing yet"), ("status", "say what the breakpoint is doing"), ("disarm", "take the breakpoint back"),
                       ("release", "this is the original: let the request go on"), ("hold", "this is a copy: stay at the line"),
                       ("view", "show the line, the stack and the values"), ("look", "say what there is to debug, without touching it"),
                       ("leave", "take Pelquin out of every program in this machine")):
        sub.add_parser(name, help=text)
    sub.add_parser("value", help="work something out at the line").add_argument("expression")
    c = sub.add_parser("change", help="change a value")
    c.add_argument("name")
    c.add_argument("expression")
    f = sub.add_parser("fake", help="give calls of a function this value, for one whose service a copy cannot reach")
    f.add_argument("name")
    f.add_argument("expression")
    sub.add_parser("step", help="go on").add_argument("kind", choices=("over", "into", "out", "run"))
    a = vars(p.parse_args())
    root, do = a.pop("pid"), a.pop("do")
    try:
        os.makedirs(RUN, exist_ok=True)
        if do == "break":
            file, _, line = a["where"].rpartition(":")
            if not file or not line.isdigit():
                raise Refused("say where as FILE:LINE")
            answer = set_everywhere(root, "arm", {"file": os.path.realpath(file), "line": int(line), "condition": a["condition"]})
        elif do == "catch":
            answer = set_everywhere(root, "catch", a)
        elif do == "wait":
            answer = wait(root, a["timeout"])
        elif do in ("enter", "status", "disarm", "look"):
            answer = {"enter": enter, "status": status, "disarm": disarm, "look": look}[do](root)
        elif do == "leave":
            answer = leave()
        else:
            try:
                answer = call(stopped_in(root), do, **a)
            except OSError:
                raise Refused(f"Pelquin is not in process {root}; set a breakpoint first") from None
    except Refused as error:
        sys.exit(str(error))
    print(json.dumps(answer, indent=2))
    sys.stdout.flush()
    os._exit(0)  # a thread may still be busy getting into a new process


main()
