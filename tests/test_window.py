"""The extension in a real VS Code window, with the shop in Docker in the place of the copy: python3 tests/test_window.py [VS Code's program]

Step back needs copies; tests/window_on_virtax.py presses that button too.
"""
import os
import stat
import sys
import tempfile
import time

import test_dap
from test_dap import TOTAL, docker
from test_terminal import BUY
from window import ROOT, debug_in_a_window, judge

CODE = sys.argv[1] if len(sys.argv) > 1 else "/Applications/Visual Studio Code.app/Contents/MacOS/Code"
SHOP = f"pelquin-window-{os.getpid()}"
started = docker("run", "-d", "--rm", "--name", SHOP, "--memory", "1g", "--cap-add", "SYS_PTRACE", "--network", "none", test_dap.IMAGE)
if started.returncode:
    sys.exit(started.stderr)
try:
    time.sleep(4)
    with tempfile.NamedTemporaryFile("w", suffix=".sh", dir="/tmp", delete=False) as f:
        f.write(f"#!/bin/sh\nexec '{sys.executable}' -c \"import sys; sys.path[:0] = ['{ROOT}', '{ROOT}/tests']; import test_dap; from pelquin import dap; dap.main(test_dap.DockerShop)\"\n")
    os.chmod(f.name, stat.S_IRWXU)
    report = debug_in_a_window(CODE, {"machine": SHOP, "network": "none", "python": f.name}, TOTAL, ["docker", "exec", SHOP, "python", "-c", BUY], back=False)
    os.unlink(f.name)
    judge(report, TOTAL, back=False)
    print(f"VS Code {report['version']}: " + ", ".join(f"{s['name']} at line {s['line']}" for s in report["steps"]))
    print("PASS")
finally:
    docker("stop", "-t", "1", SHOP)
