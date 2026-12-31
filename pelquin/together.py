"""Copies several live machines as they were at one moment, with the connections between them still open.

One moment. Each machine is captured by virtax at an instant of its own, so the captures alone would not fit together: a
machine captured later could remember an answer that the other, captured earlier, has not given yet. So nothing that one
sends after its capture may reach another before that one's. There are two ways to have that.

While they run, which is how live machines are captured (capture_quietly, and see quiet.py):

    keep quiet A, B       each keeps what it sends in its own kernel, and goes on working
    capture A, B          each is held only for its own capture, and reads in its kernel's log when that was
    A and B go on         each once both were captured, which they tell each other; what was kept goes out, none of it is lost

While they stand still, which is how copies are captured, and live machines that cannot be kept quiet (capture_together):

    pause A, pause B      both stand still; `vx machine pause --wait` returns once the processors have stopped
    capture A, capture B  neither can send, receive or work anything out in between
    resume A, resume B    only once both captures were *taken*

Either way, what A received from B was sent before B's capture, so B's copy remembers sending it; and the other way round.
A packet that was on its way is in neither copy, which is what a lost packet is, and TCP sends it again.

Standing still takes longer. virtax lets a machine that ran go on as soon as its state is taken, but one that was paused is
only looked at again after the capture is written down and the cluster has agreed on it (virtax 0.1.28, worker/bin/src/work.rs,
held_still). On GitHub's machines that was most of the time that both stood still.

When they are paused, the wait for "taken" is needed. `vx machine capture` answers when the cluster has agreed on the capture,
not when it is taken, and virtax's worker carries out a resume that reached it in the same round before the capture. The frozen
disk in the point tells: it is not ready before the worker has said that it took the capture (cluster/src/apply.rs,
settle_copies). The point itself is ready later, once the memory is in the pool too, and by then the machines run again.
Disk and memory only need writing where they changed since the last capture, so a first one is taken when the breakpoint
is set.

Old addresses. See rejoin.py. The copies are on a network of their own. virtax drops what a machine sends to another network
or from an address that is not its own, so from its first instruction on a copy cannot reach the live machines.
"""
import os
import queue
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .live import HERE, Failed, NoAnswer, inside, made, vx
from .session import Session, once_it_runs, remove_machine

SETTLE = 1.5  # seconds before the copies start: right after a capture the live machines need the processors to catch up
HELD_AT_MOST = 3.0  # seconds; then the live machines go on and the breakpoint is lost
READY_WITHIN = 20.0  # seconds to start what keeps a machine quiet; nobody waits for that yet
QUIET_WITHIN = 1.0  # seconds a machine has to begin keeping what it sends

WITH_EITHER = """py=$1 pl=$2; shift 2
if command -v python3 > /dev/null; then exec python3 -c "$py" "$@"; fi
if command -v perl > /dev/null; then exec perl -e "$pl" "$@"; fi
echo "this machine has neither python3 nor perl, so Pelquin cannot work in it" >&2; exit 1"""

# Lets the machines go on if the program that holds them ends or takes too long.
GUARD = """
import select, subprocess, sys
said = sys.stdin.buffer.raw.read(1) if select.select([sys.stdin], [], [], float(sys.argv[1]))[0] else b""
if said != b"d":
    for go in [subprocess.Popen(["vx", "machine", "resume", m]) for m in sys.argv[2:]]: go.wait()
"""


def each(do, *lists):
    """Does it to all of them at once, waits for all, and then fails if one did."""
    with ThreadPoolExecutor(len(lists[0])) as pool:
        asked = [pool.submit(do, *one) for one in zip(*lists)]
    return [a.result() for a in asked]


def address(machine):
    return next(d["address"] for d in made("machine", "get", machine)["shape"]["devices"] if d["kind"] == "net")


def capture(machine, name):
    return made("machine", "capture", machine, "--name", name)


def drop_points(points):
    for point in points:
        try:
            vx("point", "remove", point)
        except Failed:
            pass


def prepare(machines, name):
    """The first capture of each machine, so that the one at the breakpoint has little left to write."""
    points = []
    for i, machine in enumerate(machines):  # one after the other, so that the waits they cause do not add up
        points.append(capture(machine, f"{name}-before-{i}")["id"])
        vx("point", "wait", points[-1])
    return points


def scripts(name):
    """The same small program in Python and in Perl, for WITH_EITHER."""
    found = []
    for ending in (".py", ".pl"):
        with open(os.path.join(HERE, name + ending)) as f:
            found.append(f.read())
    return found


class NotQuiet(Failed):
    """A machine cannot keep what it sends. Nothing has been captured yet."""


class Quiet:
    """One live machine that can keep what it sends for a moment. It is started early, and does nothing until keep()."""

    def __init__(self, machine):
        self.words = queue.Queue()
        self.command = subprocess.Popen(["vx", "machine", "exec", "--input", machine, "--", "sh", "-c", WITH_EITHER, "quiet", *scripts("quiet"),
                                         str(HELD_AT_MOST)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=self.listen, daemon=True).start()
        self.at = f"{address(machine)}:{self.until('ready', time.perf_counter() + READY_WITHIN)}"

    def listen(self):
        for line in self.command.stdout:
            self.words.put(line.strip())
        self.words.put("")  # the command has ended

    def until(self, word, end):
        """Waits for the word and gives back what came with it."""
        said = []
        while True:
            try:
                said.append(self.words.get(timeout=max(end - time.perf_counter(), 0.01)))
            except queue.Empty:
                raise NotQuiet("; ".join(said) or "no answer") from None
            if said[-1] == word or said[-1].startswith(word + " "):
                return said[-1][len(word) + 1:]
            if said[-1] in ("", "late") or said[-1].startswith("no: "):
                raise NotQuiet("; ".join(filter(None, said)) or "it ended")

    def tell(self, line):
        try:
            self.command.stdin.write(line + "\n")
            self.command.stdin.flush()
        except (OSError, ValueError):
            pass  # it has ended by itself

    def end(self):
        """The machine sends again at the latest now."""
        try:
            self.command.stdin.close()
            self.command.wait(5)
        except OSError:
            pass
        except subprocess.TimeoutExpired:
            self.command.kill()  # the part in the machine is on its own, and has its own end


def get_quiet(machines):
    """Starts what capture_quietly needs, or says None if one of the machines cannot do it."""
    begun = []
    try:
        for machine in machines:
            begun.append(Quiet(machine))
        return begun
    except (Failed, OSError):
        for one in begun:
            one.end()
        return None


def capture_quietly(machines, name, held, quiet=lambda: None):
    """Points of all machines, taken while none of them could reach another, and how long that was. They ran meanwhile."""
    taken, steps, word = {}, {}, os.urandom(8).hex()
    begun = time.perf_counter()

    def step(what):
        steps[what] = round((time.perf_counter() - begun) * 1000)

    try:
        try:
            for one in held:
                one.tell(f"keep {word} " + " ".join(other.at for other in held if other is not one))
            for one in held:
                one.until("quiet", begun + QUIET_WITHIN)
            step("quiet_ms")
            quiet()

            def take(i):
                taken[i] = capture(machines[i], f"{name}-{i}")
            each(take, range(len(machines)))
            step("asked_ms")
            for one in held:
                one.until("captured", begun + HELD_AT_MOST)  # "late" comes before it if one had to go on too early
            step("taken_ms")
            for one in held:
                one.tell("go on")
                one.until("went on", begun + HELD_AT_MOST + 1)
            step("going_on_ms")
        except NotQuiet as error:
            if taken:
                raise Failed(f"the machines could not be captured at one moment, and went on: {error}") from None
            raise
        finally:
            for one in held:
                threading.Thread(target=one.end).start()  # it tidies up, and nobody waits for that
    except BaseException:
        drop_when_written([p["id"] for p in taken.values()])
        raise
    return [taken[i]["id"] for i in range(len(machines))], steps


def capture_live(machines, name, held=None):
    """Points of live machines from one moment, in the way that keeps their users waiting least. `held` is from get_quiet."""
    if held:
        try:
            return capture_quietly(machines, name, held)
        except NotQuiet:
            pass
    return capture_together(machines, name)


def drop_when_written(points):
    for point in points:
        try:
            vx("point", "wait", point)  # one that is still being written may not be removable yet
        except Failed:
            pass
    drop_points(points)


def capture_together(machines, name, paused=lambda: None):
    """Points of all machines, taken while none of them ran, and how long they stood still."""
    taken, steps = {}, {}  # a capture is noted as soon as virtax agrees, so that it is removed if the other one fails
    guard = subprocess.Popen([sys.executable, "-c", GUARD, str(HELD_AT_MOST + 2), *machines],
                             stdin=subprocess.PIPE, start_new_session=True)
    begun = time.perf_counter()

    def step(what):
        steps[what] = round((time.perf_counter() - begun) * 1000)

    try:
        try:
            each(lambda m: vx("machine", "pause", m, "--wait"), machines)
            step("paused_ms")
            paused()

            def take(i):
                taken[i] = capture(machines[i], f"{name}-{i}")
            each(take, range(len(machines)))
            asked = [taken[i] for i in range(len(machines))]
            step("asked_ms")
            left = HELD_AT_MOST - (time.perf_counter() - begun)
            try:
                each(lambda d: vx("disk", "wait", d, timeout=max(left, 0.1)), [d["disk"] for p in asked for d in p["disks"]])
            except NoAnswer:
                raise Failed(f"the captures were not taken within {HELD_AT_MOST} s, so the live machines went on") from None
            step("taken_ms")
        finally:
            each(lambda m: vx("machine", "resume", m, "--wait"), machines)
            step("going_on_ms")
            guard.stdin.write(b"d")
            guard.stdin.close()
            guard.wait(10)
    except BaseException:
        drop_when_written([p["id"] for p in taken.values()])
        raise
    return [p["id"] for p in asked], steps


def start_copies(points, name, network, settle=SETTLE):
    """A machine from each point, on the copies' own network and with no way out."""
    time.sleep(settle)
    copies = []

    def one(point, i):
        vx("point", "wait", point)
        disks = made("point", "get", point)["disks"]
        boot = made("disk", "copy", next(d["disk"] for d in disks if d["name"] == "boot"), "--name", f"{name}-{i}-boot")["id"]
        vx("disk", "wait", boot)
        copies.append(made("machine", "create", boot, "--point", point, "--name", f"{name}-{i}", "--net", f"eth0={network}",
                           "--egress", "eth0=none", "--wait")["id"])
        return copies[-1]
    try:
        return each(one, points, range(len(points)))
    except Failed:
        remove(copies, [])  # one alone is of no use
        raise


def rejoin(copies, old):
    """Gives the copies their old addresses back, among themselves. The machines need Python or Perl."""
    new = each(address, copies)

    def one(i):
        peers = [f"{o}={n}" for j, (o, n) in enumerate(zip(old, new)) if j != i]
        inside(copies[i], "sh", "-c", WITH_EITHER, "rejoin", *scripts("rejoin"), old[i], new[i], *peers)
    each(one, range(len(copies)))


def remove(copies, points):
    def one(copy):
        try:
            vx("machine", "stop", copy, "--force", "--wait")  # virtax removes no machine that runs
            vx("machine", "remove", copy, "--disks", "all")
        except Failed as error:
            print(f"left behind: {error}", file=sys.stderr)
    if copies:
        each(one, copies)
    drop_points(points)


class Together(Session):
    """A session in the copies of several machines. The first runs the program; steps, steps back and tries take all along."""

    def __init__(self, machines, pid, network, name, old):
        super().__init__(tuple(machines), pid, network, name)
        self.old = old  # the addresses the live machines have

    @property
    def machine(self):
        return self.here[0]

    def fork(self, here):
        return Together(here, self.pid, self.network, self.name, self.old)

    def capture_here(self, name):
        for machine in self.here:
            once_it_runs(inside, machine, "true")  # not while an earlier capture still holds it
        return tuple(capture_together(self.here, name)[0])

    def start(self, points, name):
        copies = start_copies(points, name, self.network, settle=0)
        try:
            rejoin(copies, self.old)
        except Failed:
            self.discard(copies)
            raise
        return tuple(copies)

    def discard(self, here):
        each(remove_machine, here)

    def ready(self, points):
        each(lambda p: vx("point", "wait", p), points)

    def drop(self, points):
        for point in points:
            vx("point", "remove", point)
