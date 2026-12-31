"""A copy that stands at a line, with steps back.

Before each step virtax captures the copy, memory and disks at one instant. A step back starts a new machine from the
latest of those points and goes on there, so the program, its files and its database are all as they were.
"""
import time
from concurrent.futures import ThreadPoolExecutor

from .live import Failed, capture, copy, inside, pelquin, vx

STEPS = ("over", "into", "out", "run")
# virtax lets a machine's memory lie on 64 layers, and each point adds one. The rest is room for the points that the
# live machine had before, and for those of the copy it all started with.
MOST = 48


RESUMED = "dmesg | grep -c 'virtax_guest: resumed' || true"
UNTIL_RESUMED = f"""for i in $(seq 200); do [ "$({RESUMED})" -gt "$1" ] && exit 0; sleep 0.05; done; echo no"""


def once_it_runs(work, *words):
    """virtax refuses a command while the machine is paused for a capture. Nothing was run then, so it is asked again."""
    end = time.monotonic() + 20
    while True:
        try:
            return work(*words)
        except Failed as refused:
            if "cannot do this in the phase it is in" not in str(refused) or time.monotonic() > end:
                raise
        time.sleep(0.05)


def capture_now(machine, name):
    """Captures a machine and comes back once that has happened, which is before the point is in the pool.

    `vx machine capture` answers when the capture is agreed, not when it is done. The machine's own kernel log says
    when it went on after it.
    """
    before = once_it_runs(inside, machine, "sh", "-c", RESUMED).strip()
    point = capture(machine, name)
    try:
        if once_it_runs(inside, machine, "sh", "-c", UNTIL_RESUMED, "sh", before).strip():
            vx("point", "wait", point)
    except Exception:
        vx("point", "remove", point)
        raise
    return point


def remove_machine(machine):
    """Removes a machine with its disks. What it was made from stays."""
    vx("machine", "stop", machine, "--force", "--wait")
    vx("machine", "remove", machine, "--disks", "all")


class Session:
    """`machine` is always the machine that stands at the line now. The one given is not removed by close()."""

    def __init__(self, here, pid, network, name):
        self.here = here     # what stands at the line: a machine, and for several machines see together.Together
        self.pid, self.network, self.name = pid, network, name
        self.points = []     # one before each step that was not taken back, the latest last
        self.made = set()    # what this session started
        self.count = 0
        self.finished = False

    @property
    def machine(self):
        return self.here

    def fork(self, here):
        return Session(here, self.pid, self.network, self.name)

    def capture_here(self, name):
        return capture_now(self.here, name)

    def start(self, point, name):
        return copy(point, name, self.network)

    def discard(self, here):
        remove_machine(here)

    def ready(self, point):
        vx("point", "wait", point)

    def drop(self, point):
        vx("point", "remove", point)

    def ask(self, *words):
        return once_it_runs(pelquin, self.machine, self.pid, *words)

    def view(self):
        return self.ask("view")

    def value(self, expression):
        return self.ask("value", expression)["value"]

    def change(self, name, expression):
        return self.ask("change", name, expression)

    def fake(self, name, expression):
        """Calls of the function `name` give this value from now on, in the copy. A step back over this undoes it."""
        return self.ask("fake", name, expression)

    def step(self, kind="over"):
        if kind not in STEPS:
            raise Failed(f"no such step: {kind}")
        if self.finished:
            raise Failed("the request has run to its end; the only way from here is back")
        if len(self.points) >= MOST:
            raise Failed(f"{MOST} steps are kept, which is as many as there is room for; go back, or close this and start again")
        self.count += 1
        self.points.append(self.capture_here(f"{self.name}-before-{self.count}"))
        seen = self.ask("step", kind)
        self.finished = seen["state"] == "finished"
        return seen

    def back(self):
        """Takes the latest step back, also when it ran the request to its end."""
        if not self.points:
            raise Failed("there is no step to take back")
        self.count += 1
        before = self.start(self.points[-1], f"{self.name}-back-{self.count}")
        left, self.here, self.finished = self.here, before, False
        self.made.add(before)
        self.drop(self.points.pop())
        if left in self.made:
            for point in self.points:  # those not in the pool yet would be lost with the machine
                self.ready(point)
            self.discard(left)
            self.made.discard(left)
        return self.view()

    def attempt(self, changes, at_once=3):
        """Tries each change, a (name, expression), in a copy of its own, runs the function to its end there and tells how it ended.

        The copy that stands at the line stays as it is, and the others are removed.
        """
        if self.finished:
            raise Failed("the request has run to its end; go back first")
        self.count += 1
        name = f"{self.name}-try-{self.count}"
        point = self.capture_here(name)

        def one(number, change):
            other = None
            try:
                other = self.start(point, f"{name}-{number}")
                there = self.fork(other)
                if change:
                    there.change(*change)
                return there.ask("step", "out").get("outcome") or {}
            except Failed as error:
                return {"failed": str(error)}
            finally:
                if other:
                    self.discard(other)
        try:
            with ThreadPoolExecutor(at_once) as pool:
                return list(pool.map(one, range(len(changes)), changes))
        finally:
            self.drop(point)

    def close(self):
        """Removes what this session made. A second call does nothing."""
        while self.made:
            one = next(iter(self.made))
            self.discard(one)
            self.made.discard(one)
        while self.points:
            self.drop(self.points[-1])
            self.points.pop()
