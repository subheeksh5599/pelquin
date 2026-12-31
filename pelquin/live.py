"""The part that runs outside the machines: it has virtax copy a live machine while a request stands at the breakpoint.

It drives virtax with its own command line, `vx`, which must be on the PATH and pointed at a cluster.
"""
import json
import os
import subprocess
import time

SETTLE = 1.5  # seconds before a copy of a live machine starts: right after a capture the machine needs the processors
HERE = os.path.dirname(os.path.realpath(__file__))


class Failed(Exception):
    pass


class NoAnswer(Failed):
    """virtax took too long."""


def vx(*words, data=None, timeout=180):
    try:
        r = subprocess.run(["vx", *words], input=data, stdin=None if data is not None else subprocess.DEVNULL,
                           capture_output=True, timeout=timeout)
    except FileNotFoundError:
        raise Failed("`vx`, virtax's command line, is not on the PATH; Pelquin does everything with it") from None
    except subprocess.TimeoutExpired:
        raise NoAnswer(f"vx {' '.join(words[:3])}: no answer within {timeout} s") from None
    if r.returncode:
        raise Failed(f"vx {' '.join(words[:3])}: {(r.stderr or r.stdout).decode(errors='replace').strip()}")
    return r.stdout.decode(errors="replace")


def made(*words):
    at = words.index("--") if "--" in words else len(words)  # what follows "--" is the machine's own command
    return json.loads(vx(*words[:at], "--json", *words[at:]))


def inside(machine, *command):
    return vx("machine", "exec", machine, "--", *command)


# In memory, so that nothing of it is ever on the machine's disk.
CODE = "/run/pelquin/code"
# With the Python that the program itself runs: only that one can enter it, and no other needs to be there.
LAUNCH = f"""cd {CODE} || exit 1
exe=$(readlink "/proc/$1/exe" 2> /dev/null)
case $exe in
  */python3*) ;;
  *) for p in /proc/[0-9]*/exe; do
       exe=$(readlink "$p" 2> /dev/null)
       case $exe in */python3.1[4-9]*) break ;; esac
       exe=python3
     done ;;
esac
exec "$exe" -B -m pelquin "$@" """


def put_in(machine):
    """Pelquin's files, into a machine that does not have them."""
    inside(machine, "sh", "-c", f"umask 022; mkdir -p {CODE}/pelquin")
    for name in ("__init__.py", "__main__.py", "inside.py"):
        with open(os.path.join(HERE, name), "rb") as f:
            vx("machine", "fs", "write", machine, f"{CODE}/pelquin/{name}", data=f.read())


def pelquin(machine, pid, *words):
    return json.loads(inside(machine, "sh", "-c", LAUNCH, "pelquin", str(pid), *map(str, words)))


def leave(machine, pid=1):
    """Takes Pelquin out of the live machine: out of its programs, and its files."""
    try:
        left = pelquin(machine, pid, "leave")["left"]
    except Failed as error:
        if CODE in str(error):  # it was never there
            return []
        raise
    inside(machine, "rm", "-rf", "/run/pelquin")
    return left


def about(set_):
    """What somebody who set a breakpoint should know, as lines of text."""
    if set_.get("processes", 1) > 1:
        yield f"It is set in {set_['processes']} processes. The first request that reaches it in any of them stops."
    for one in set_.get("not in") or []:
        yield f"Not set yet in process {one}"
    if "warning" in set_:
        yield f"Careful: {set_['warning']}."


def capture(machine, name):
    return made("machine", "capture", machine, "--name", name)["id"]


def copy(point, name, network):
    """A machine started from a point, on a network of its own and with no way out."""
    vx("point", "wait", point)
    disk = next(d["disk"] for d in made("point", "get", point)["disks"] if d["name"] == "boot")
    boot = made("disk", "copy", disk, "--name", f"{name}-boot")["id"]
    vx("disk", "wait", boot)
    return made("machine", "create", boot, "--point", point, "--name", name, "--net", f"eth0={network}",
                "--egress", "eth0=none", "--wait")["id"]


def prepare(machine, name):
    """A first capture, taken when the breakpoint is set and before anybody waits at it.

    The first one writes all of the machine's memory. Later ones write only what changed since.
    """
    point = capture(machine, f"{name}-before")
    vx("point", "wait", point)
    return point


def stop_in_a_copy(machine, pid, where, condition, name, network, wait=60):
    """Sets the breakpoint, waits for a request to reach it, and returns the copy that stands there."""
    first = prepare(machine, name)
    try:
        pelquin(machine, pid, "break", where, *(["--if", condition] if condition else []))
        return copy_when_stopped(machine, pid, name, network, wait)
    finally:
        vx("point", "remove", first)


def stop_on_error(machine, pid, kind, name, network, wait=60):
    """Waits for an error that has not stopped a request before, and returns the copy that stands at the line it hit."""
    first = prepare(machine, name)
    try:
        pelquin(machine, pid, "catch", *(["--type", kind] if kind else []))
        return copy_when_stopped(machine, pid, name, network, wait)
    finally:
        vx("point", "remove", first)


def copy_when_stopped(machine, pid, name, network, wait):
    pelquin(machine, pid, "wait", "--timeout", wait)
    asked = time.perf_counter()
    point = capture(machine, name)
    took = time.perf_counter() - asked
    time.sleep(SETTLE)
    there = copy(point, name, network)
    state = pelquin(there, pid, "status")
    if state["state"] != "held":
        raise Failed(f"the copy does not stand at the line: {state}")
    return {"machine": there, "point": point, "capture_asked_s": round(took, 3), "copy_ready_s": round(time.perf_counter() - asked, 3)}
