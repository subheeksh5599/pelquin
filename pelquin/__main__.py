"""The command line, run in the machine where the program runs."""
import argparse
import json
import os
import socket
import sys
import tempfile
import time

HOME = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
RUN = "/run/pelquin"


def call(pid, do, **arguments):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(f"{RUN}/{pid}.sock")
        with s.makefile("rwb") as wire:
            wire.write(json.dumps({"do": do, **arguments}).encode() + b"\n")
            wire.flush()
            line = wire.readline()
    if not line:
        sys.exit("the program ended before it answered")
    answer = json.loads(line)
    if "error" in answer:
        sys.exit(answer["error"])
    return answer


def attach(pid):
    """Gets Pelquin into a running Python program, without restarting it."""
    path = f"{RUN}/{pid}.sock"
    os.makedirs(RUN, mode=0o700, exist_ok=True)
    try:
        return call(pid, "status")
    except OSError:
        pass
    with tempfile.NamedTemporaryFile("w", suffix=".py", dir=RUN, delete=False) as f:
        f.write(f"import sys\nsys.path.append({HOME!r})\ntry:\n    import pelquin.inside\n"
                f"finally:\n    sys.path.remove({HOME!r})\npelquin.inside.start({path!r})\n")
    try:
        sys.remote_exec(pid, f.name)
        for _ in range(200):
            try:
                return call(pid, "status")
            except OSError:
                time.sleep(0.05)
    except (OSError, RuntimeError) as error:
        sys.exit(f"cannot get into process {pid}: {error}")
    finally:
        os.unlink(f.name)
    sys.exit(f"process {pid} did not let Pelquin in within 10 s; its main thread may be busy or asleep")


def main():
    p = argparse.ArgumentParser(prog="pelquin", description=__doc__)
    p.add_argument("pid", type=int)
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
    for name, text in (("status", "say what the breakpoint is doing"), ("disarm", "take the breakpoint back"),
                       ("release", "this is the original: let the request go on"), ("hold", "this is a copy: stay at the line"),
                       ("view", "show the line, the stack and the values")):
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
    pid, do = a.pop("pid"), a.pop("do")
    if do == "break":
        file, _, line = a["where"].rpartition(":")
        if not file or not line.isdigit():
            sys.exit("say where as FILE:LINE")
        attach(pid)
        answer = call(pid, "arm", file=os.path.realpath(file), line=int(line), condition=a["condition"])
    elif do == "catch":
        attach(pid)
        answer = call(pid, "catch", **a)
    else:
        try:
            answer = call(pid, do, **a)
        except OSError:
            sys.exit(f"Pelquin is not in process {pid}; set a breakpoint first")
    print(json.dumps(answer, indent=2))


main()
