"""Stopping at an error, inside the shop's container, against the real shop with its real database (process 1)."""
import json
import subprocess
import sys
import unittest

from test_breakpoint import APP, SOURCE, Buying, ask, buy

INSERT = next(i for i, l in enumerate(SOURCE, 1) if "order = db.execute(" in l)
ASKED = next(i for i, l in enumerate(SOURCE, 1) if "status, answer = 200, checkout" in l)

# A program that handles an error of its own and one from the standard library, again and again.
HANDLES = r'''
import json, sys, time
def own():
    try:
        raise KeyError("expected")
    except KeyError:
        return "handled"
def library():
    try:
        json.loads("not json")
    except ValueError:
        return "handled"
def fails():
    raise KeyError("one call further down")
def above():
    try:
        fails()
    except (OSError, LookupError):
        return "handled"
def other():
    try:
        try:
            raise KeyError("nobody named it")
        except ValueError:
            return "not this one"
    except Exception:
        return "caught by a catch-all"
while True:
    {"own": own, "library": library, "above": above, "other": other}[sys.argv[1]]()
    time.sleep(0.01)
'''

STEPS = r'''
import time
def part(n):
    return 1 / n
def request():
    try:
        answer = part(0)
    except Exception:
        answer = "no"
        answer = answer.upper()
    return answer
while True:
    request()
    time.sleep(0.01)
'''


class Errors(unittest.TestCase):
    def setUp(self):
        ask("break", f"{APP}:{ASKED}")  # gets Pelquin in, if it is not
        ask("disarm")

    def tearDown(self):
        self.assertEqual(ask("status")["state"], "idle", "a test left the shop stopped")

    def test_stops_at_the_line_an_error_came_out_of_a_library(self):
        ask("catch", "--again")
        self.assertEqual(buy("ada")[0], 200, "a request without an error goes by")
        mira = Buying("mira")
        ask("wait")
        self.assertEqual(buy("ada")[0], 200, "others are served while one request waits")
        seen = ask("hold")
        self.assertEqual((seen["at"]["function"], seen["raised"]["type"]), ("checkout", "CheckViolation"))
        self.assertIn(seen["at"]["line"], range(INSERT, INSERT + 4))
        self.assertEqual(seen["values"]["total"], "Decimal('-3080')")
        after = ask("step", "over")
        self.assertEqual(after["at"]["function"], "do_POST")
        self.assertNotIn("raised", after)
        ask("step", "run")
        self.assertEqual(mira.end(), (500, {"error": "CheckViolation"}))

    def test_same_error_at_the_same_place_does_not_stop_again(self):
        ask("catch", "--again")
        mira = Buying("mira")
        ask("wait")
        ask("release")
        self.assertEqual(mira.end()[0], 500)
        ask("catch")
        self.assertEqual(buy("mira")[0], 500)
        self.assertEqual(ask("status")["state"], "armed", "the same error went by")
        other = Buying("nobody")
        ask("wait")
        self.assertEqual(ask("hold")["raised"]["type"], "TypeError", "another error stops")
        ask("step", "run")
        self.assertEqual(other.end()[0], 500)

    def test_only_the_type_asked_for(self):
        ask("catch", "--again", "--type", "IntegrityError")
        self.assertEqual(buy("nobody"), (500, {"error": "TypeError"}))
        self.assertEqual(ask("status")["state"], "armed")
        mira = Buying("mira")  # CheckViolation derives from IntegrityError
        ask("wait")
        ask("release")
        mira.end()

    def test_can_be_taken_back(self):
        ask("catch", "--again")
        ask("disarm")
        self.assertEqual(buy("mira")[0], 500)

    def test_a_breakpoint_still_works_after_it(self):
        ask("break", f"{APP}:{ASKED}")
        ada = Buying("ada")
        ask("wait")
        self.assertNotIn("raised", ask("hold"))
        ask("step", "run")
        self.assertEqual(ada.end()[0], 200)

    def test_only_where_a_condition_is_true(self):
        ask("catch", "--again", "--if", "customer == 'nobody'")
        self.assertEqual(buy("mira")[0], 500)
        self.assertEqual(ask("status")["state"], "armed")
        ask("disarm")
        ask("catch", "--again", "--if", "customer == 'mira' and 'orders_total_check' in str(error)")
        mira = Buying("mira")
        ask("wait")
        ask("release")
        self.assertEqual(mira.end()[0], 500)

    def test_unexpected_still_stops_when_only_a_catch_all_is_around(self):
        ask("catch", "--again", "--unexpected")  # do_POST has `except Exception`
        mira = Buying("mira")
        ask("wait")
        ask("release")
        self.assertEqual(mira.end()[0], 500)

    def test_unexpected_leaves_out_errors_that_an_except_names(self):
        with open("/tmp/handles.py", "w") as f:
            f.write(HANDLES)
        for which in ("own", "library", "above", "other"):
            program = subprocess.Popen([sys.executable, "/tmp/handles.py", which])
            try:
                def there(*words):
                    return subprocess.run([sys.executable, "-m", "pelquin", str(program.pid), *words], capture_output=True, text=True, cwd="/srv")
                self.assertEqual(there("catch", "--unexpected").returncode, 0)
                self.assertEqual(there("wait", "--timeout", "1").returncode == 0, which == "other", which)
                if which == "other":
                    self.assertEqual(json.loads(there("hold").stdout)["raised"]["type"], "KeyError")
            finally:
                program.kill()
                program.wait()

    def test_steps_after_an_error_in_a_program_that_never_had_a_breakpoint(self):
        with open("/tmp/steps.py", "w") as f:
            f.write(STEPS)
        program = subprocess.Popen([sys.executable, "/tmp/steps.py"])
        try:
            def there(*words):
                r = subprocess.run([sys.executable, "-m", "pelquin", str(program.pid), *words], capture_output=True, text=True, cwd="/srv")
                self.assertEqual(r.returncode, 0, r.stderr)
                return json.loads(r.stdout)
            there("catch", "--unexpected")
            there("wait")
            self.assertEqual(there("hold")["at"]["function"], "part")
            after = there("step", "over")
            self.assertEqual((after["state"], after["at"]["function"]), ("held", "request"), after)
            there("step", "over")
            self.assertEqual(there("step", "over")["values"]["answer"], "'no'")
        finally:
            program.kill()
            program.wait()

    def test_a_handled_error_stops_too(self):
        """Without --unexpected. It is written down here and in the documentation."""
        for which, function in (("own", "own"), ("library", "library")):
            with open("/tmp/handles.py", "w") as f:
                f.write(HANDLES)
            program = subprocess.Popen([sys.executable, "/tmp/handles.py", which])
            try:
                def there(*words):
                    r = subprocess.run([sys.executable, "-m", "pelquin", str(program.pid), *words], capture_output=True, text=True, cwd="/srv")
                    self.assertEqual(r.returncode, 0, r.stderr)
                    return json.loads(r.stdout)
                there("catch")
                there("wait")
                self.assertEqual(there("hold")["at"]["function"], function)
            finally:
                program.kill()
                program.wait()


if __name__ == "__main__":
    unittest.main(verbosity=2)
