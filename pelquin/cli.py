"""The command `pelquin`."""
import re
import shutil
import sys

from . import __version__, live

USAGE = """\
pelquin debug MACHINE FILE:LINE   stop a request at a line, in a copy of the live machine
pelquin debug MACHINE --error     stop at the first error instead
pelquin check [MACHINE]           say whether everything is there that Pelquin needs
pelquin leave MACHINE             take Pelquin out of a live machine, if a session could not
pelquin clean                     find copies and captures that a killed session left, and remove them
pelquin adapter                   what an editor starts; it speaks the Debug Adapter Protocol
pelquin --version

`pelquin debug --help` says the rest. `vx` must be on the PATH and pointed at a cluster."""
OURS = re.compile(r"pelquin-\d{6}(-\S+)?$")


def check(words):
    """Changes nothing, apart from Pelquin's own files in the machine's memory, which it takes out again."""
    machine, pid = (words + [None])[0], next((int(words[i + 1]) for i, w in enumerate(words[:-1]) if w == "--pid"), 1)
    fine = True

    def say(good, text, help_=""):
        nonlocal fine
        fine = fine and good
        print(f"{'ok    ' if good else 'no    '}{text}" + (f"\n      {help_}" if help_ and not good else ""))
        return good
    if not say(shutil.which("vx") is not None, "vx is on the PATH", "it is virtax's command line, and Pelquin does everything with it"):
        return 1
    try:
        live.vx("machine", "list")
        say(True, "vx reaches the cluster")
    except live.Failed as error:
        say(False, "vx reaches the cluster", f"set VIRTAX_API and VIRTAX_API_KEY. It said: {error}")
        return 1
    if not machine:
        print("Give a machine's id to check that too.")
        return 0
    try:
        live.put_in(machine)
        try:
            seen = live.pelquin(machine, pid, "look")
        finally:
            live.leave(machine, pid)
    except live.Failed as error:
        say(False, f"process {pid} of {machine} can be debugged", str(error).rsplit("\n", 1)[-1])
        return 1
    say(seen["can enter"], f"its Python is {seen['python']}", "a running program can be entered from Python 3.14 on")
    say(seen["root"], "commands run as root there", "Pelquin needs that to enter the program")
    say(seen["virtax"], "virtax's guest module is there", "without it a copy does not know that it is one")
    for number, command in seen["processes"].items():
        print(f"      process {number}: {command}")
    return 0 if fine else 1


def leftovers():
    """Machines first, for what they stand on cannot go before them."""
    for kind in ("machine", "point", "disk", "network"):
        for line in live.vx(kind, "list").splitlines()[1:]:
            cells = line.split()
            if len(cells) > 1 and OURS.match(cells[1]):
                yield kind, cells[0], cells[1]


def clean(words):
    from .session import remove_machine
    found = list(leftovers())
    if not found:
        print("Nothing of Pelquin's is left in this cluster.")
        return 0
    for kind, id_, name in found:
        print(f"  {kind:8} {id_}  {name}")
    if "--yes" not in words:
        try:
            if input("Remove these? A session that somebody has open now is among them, if there is one. [y/N] ").strip().lower() != "y":
                return 1
        except EOFError:
            return 1
    failed = 0
    for kind, id_, name in found:
        try:
            remove_machine(id_) if kind == "machine" else live.vx(kind, "remove", id_)
        except live.Failed as error:
            if id_ in {i for _, i, _ in leftovers()}:  # a machine's disks went with it
                print(f"  {name}: {error}", file=sys.stderr)
                failed = 1
    return failed


def main():
    word, words = (sys.argv[1:] or ["help"])[0], sys.argv[2:]
    try:
        if word == "debug":
            from .terminal import main as debug
            return debug(words, "pelquin debug")
        if word == "adapter":
            from .dap import main as adapter
            return adapter()
        if word == "check":
            sys.exit(check(words))
        if word == "clean":
            sys.exit(clean(words))
        if word == "leave" and words:
            left = live.leave(words[0])
            print(f"Taken out of {len(left)} process{'' if len(left) == 1 else 'es'}." if left else "It was not there.")
            return
    except live.Failed as error:
        sys.exit(str(error))
    if word in ("--version", "-V"):
        print(f"pelquin {__version__}")
    else:
        print(USAGE)
        sys.exit(word not in ("help", "--help", "-h"))


if __name__ == "__main__":
    main()
