"""Opens a real VS Code window with the extension, has it debug one order, and gives back what it saw."""
import json
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def debug_in_a_window(code, config, line, buy, back, before=(), folder=None, pause=0, settings=None):
    """`code` is VS Code's own program. It gets settings and extensions of its own, so nobody's are touched.
    `pause`: milliseconds before each button, for a film."""
    with tempfile.TemporaryDirectory(dir="/tmp") as own:
        plan = {"config": {"type": "pelquin", "request": "attach", "name": "test", **config,
                           "pathMappings": [{"localRoot": f"{ROOT}/shop", "remoteRoot": "/srv/shop"}]},
                "file": f"{ROOT}/shop/app.py", "line": line, "condition": "customer == 'mira'", "buy": buy, "back": back, "pause": pause, "out": f"{own}/out.json"}
        with open(f"{own}/plan.json", "w") as f:
            json.dump(plan, f)
        if settings:
            os.makedirs(f"{own}/u/User")
            with open(f"{own}/u/User/settings.json", "w") as f:
                json.dump(settings, f)
        r = subprocess.run([*before, code, f"--extensionDevelopmentPath={ROOT}/vscode", f"--extensionTestsPath={ROOT}/vscode/test/index.js",
                            f"--user-data-dir={own}/u", f"--extensions-dir={own}/e", "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes",
                            "--disable-gpu", "--no-sandbox", "--disable-updates", folder or ROOT],
                           env={**os.environ, "PELQUIN_TEST": f"{own}/plan.json"}, capture_output=True, text=True, timeout=240)
        try:
            with open(f"{own}/out.json") as f:
                return json.load(f)
        except OSError:
            raise SystemExit(f"FAIL: VS Code ended with {r.returncode} and said nothing: {(r.stdout + r.stderr)[-1500:]}") from None


def judge(report, line, back):
    """Raises if the window did not go where it should."""
    if not report.get("ok"):
        raise AssertionError(json.dumps(report, indent=1))
    steps = {s["name"]: s for s in report["steps"]}
    assert all(s["line"] == s["shown"] for s in report["steps"]), report
    assert steps["stopped"]["line"] == line and steps["stopped"]["values"]["discount"] == "Decimal('15')", report
    assert steps["step over"]["values"]["total"] == "Decimal('187.00')", report
    if back:
        assert steps["step back"]["line"] == line and "total" not in steps["step back"]["values"], report
        assert steps["step over again"]["values"]["total"] == "Decimal('187.00')", report
    assert "'total': '187.00'" in steps["step out"]["values"]["answer"], report
