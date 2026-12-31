"""Pelquin in a terminal: stops a request in a copy of a live machine, and debugs it there.

    pelquin debug MACHINE FILE:LINE --if "customer == 'mira'"
    pelquin debug MACHINE --error --unexpected
    pelquin debug MACHINE FILE:LINE --with DATABASE_MACHINE

It needs `vx` on the PATH and pointed at a cluster. What it makes is removed at the end.
"""
import argparse
import re
import signal
import sys
import time

from . import live
from .dap import NAME, Virtax, plain

HELP = """\
  n              step over            p EXPRESSION     work something out
  s              step into            NAME = VALUE     change a value, a Python expression
  o              step out             try NAME = VALUE ; NAME = VALUE ...
  b              step back                             each in a copy of its own: how does the function end?
  c              run to the end       w                show the line and the values again
  fake FUNCTION = VALUE               calls of it give this value, for a service that a copy cannot reach
  h              this help            q                quit and remove the copies"""
FAKE = re.compile(r"\s*([^\W\d][\w.]*)\s*=(?!=)\s*(.+?)\s*$", re.S)
CHANGE = re.compile(r"\s*([^\W\d]\w*)\s*=(?!=)\s*(.+?)\s*$", re.S)
STEPS = {"n": "over", "s": "into", "o": "out", "c": "run"}


class Terminal:
    def __init__(self, session, read_file):
        self.session, self.read_file = session, read_file
        self.files = {}

    def show(self, seen):
        if "outcome" in seen:
            print("  the function " + ended(seen["outcome"]))
        if seen["state"] == "finished":
            print("  The request has run to its end in the copy. `b` steps back into it.")
            return
        at = seen["at"]
        print(f"\n  {at['file']}, line {at['line']}, in {at['function']}")
        if at["file"] not in self.files:
            try:
                self.files[at["file"]] = self.read_file(at["file"]).split("\n")
            except live.Failed:
                self.files[at["file"]] = []
        lines = self.files[at["file"]]
        for number in range(max(1, at["line"] - 2), min(len(lines), at["line"] + 2) + 1):
            print(f"  {'->' if number == at['line'] else '  '} {number:4}  {lines[number - 1]}")
        if "raised" in seen:
            print(f"  raised {seen['raised']['type']}: {seen['raised']['text']}")
        for name, value in seen["values"].items():
            print(f"     {name} = {value}")

    def attempts(self, text):
        changes = [CHANGE.match(part) for part in text.split(";")]
        if not all(changes):
            raise live.Failed("say what to try as NAME = VALUE ; NAME = VALUE")
        asked = time.monotonic()
        results = self.session.attempt([None, *(c.groups() for c in changes)])
        for change, result in zip([None, *changes], results):
            print(f"  {'as it is' if change is None else change[1] + ' = ' + change[2]}: {ended(result)}")
        print(f"  {len(results)} copies, {time.monotonic() - asked:.1f} s. The copy you are in has not changed.")

    def do(self, line):
        """Does what one line asks. Says False at the end."""
        word, _, rest = line.strip().partition(" ")
        if word == "q":
            return False
        if word in STEPS and not rest:
            self.show(self.session.step(STEPS[word]))
        elif word == "b" and not rest:
            self.show(self.session.back() or self.session.view())
        elif word == "w" and not rest:
            self.show(self.session.view())
        elif word == "p" and rest and not rest.lstrip().startswith("="):
            print("  " + self.session.value(rest))
        elif word == "try" and rest and not rest.lstrip().startswith("="):
            self.attempts(rest)
        elif word == "fake" and rest and not rest.lstrip().startswith("="):
            if not (fake := FAKE.match(rest)):
                raise live.Failed("say it as fake FUNCTION = VALUE")
            print(f"  {fake[1]} gives {self.session.fake(*fake.groups())['gives']} in this copy")
        elif change := CHANGE.match(line):
            self.session.change(*change.groups())
            print(f"  {change[1]} = {self.session.value(change[1])}")
        elif word:
            print(HELP)
        return True

    def talk(self):
        while True:
            try:
                line = input("(copy) ")
            except EOFError:
                print()
                return
            try:
                if not self.do(line):
                    return
            except live.Failed as error:
                print(f"  {plain(error)}")


def ended(how):
    if "returned" in how:
        return f"returned {how['returned']}"
    if "raised" in how:
        return f"raised {how['raised']}"
    return how.get("failed") or "has not ended"


def wait(machine):
    """Until a request has reached the line or the error."""
    while True:
        try:
            return machine.ask("wait", "--timeout", "20")
        except live.Failed as error:
            state = machine.ask("status")
            if state["state"] == "armed":
                if state.get("note"):
                    print(f"  {state['note']}")
            elif state["state"] != "waiting":
                raise live.Failed(f"the breakpoint is gone: {state.get('note') or plain(error)}") from None


def take_back(machine):
    for word in ("disarm", "release"):  # release, if a request reached it a moment ago
        try:
            return machine.ask(word)
        except live.Failed:
            pass


def run(machine, ask, what, read_file):
    clean = None
    try:
        print("Getting ready: a first capture, so that the one at the breakpoint is shorter.")
        machine.prepare()
        for text in live.about(machine.ask(*ask) or {}):
            print(text)
        try:
            print(f"Waiting for {what}. Ctrl-C takes it back.", flush=True)
            wait(machine)
            print("A request is there. Copying the machine; the live request goes on.", flush=True)
            session, clean = machine.copy()
        except BaseException:
            take_back(machine)
            raise
        terminal = Terminal(session, read_file)
        terminal.show(session.view())
        print(HELP)
        terminal.talk()
    finally:
        try:
            if clean:
                clean()
        finally:
            machine.forget()


def main(words=None, prog="python3 -m pelquin.terminal"):
    p = argparse.ArgumentParser(prog=prog, description="Stops a request in a copy of a live machine.")
    p.add_argument("machine", help="the live machine's id")
    p.add_argument("where", nargs="?", metavar="FILE:LINE", help="the file as it is called in the machine")
    p.add_argument("--if", dest="condition", help="stop only when this Python expression is true there; with --error, the error is called `error`")
    p.add_argument("--error", nargs="?", const="", metavar="TYPE", help="stop at the first error instead, or the first of a type")
    p.add_argument("--unexpected", action="store_true", help="with --error: not at errors that an `except` around them names")
    p.add_argument("--pid", type=int, default=1, help="the server's first process in the machine (1); its other processes are found by themselves")
    p.add_argument("--with", dest="others", action="append", default=[], metavar="MACHINE",
                   help="a machine to capture at the same moment, such as the database's; may be given again")
    p.add_argument("--network", help="a network for the copies; one is made and removed if you name none")
    a = p.parse_args(words)
    if (a.where is None) == (a.error is None) or (a.unexpected and a.where):
        p.error("say either FILE:LINE or --error, with --if if you like")
    if a.where and not re.search(r".:[1-9]\d*$", a.where):
        p.error(f"{a.where!r} is not FILE:LINE, such as /srv/app.py:18")
    if a.where:
        ask, what = ["break", a.where, *(["--if", a.condition] if a.condition else [])], f"a request to reach {a.where}"
    else:
        ask, what = ["catch", *(["--type", a.error] if a.error else []), *(["--if", a.condition] if a.condition else []),
                     *(["--unexpected"] if a.unexpected else [])], f"{a.error or 'an error'}"
    for ending in (signal.SIGTERM, signal.SIGHUP):  # a closed window must not leave copies behind
        signal.signal(ending, lambda *_: sys.exit("Ended."))
    name = time.strftime(NAME)
    own = None
    try:
        network = a.network or (own := live.made("network", "create", "--name", name)["id"])
        machine = Virtax(a.machine, a.pid, network, name, a.others)
        run(machine, ask, what, lambda path: live.inside(a.machine, "cat", path))
    except live.Failed as error:
        sys.exit(plain(error))
    except KeyboardInterrupt:
        sys.exit("\nTaken back.")
    finally:
        if own:
            live.vx("network", "remove", own)


if __name__ == "__main__":
    main()
