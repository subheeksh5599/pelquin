"""Runs inside the shop's container, against the real shop with its real database (process 1)."""
import json
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request

import psycopg

APP = "/srv/shop/app.py"
SOURCE = open(APP).read().split("\n")
TOTAL = next(i for i, l in enumerate(SOURCE, 1) if "total = price" in l)
CALL = next(i for i, l in enumerate(SOURCE, 1) if "status, answer = 200, checkout" in l)


def ask(*words, ok=True):
    r = subprocess.run([sys.executable, "-m", "pelquin", "1", *words], capture_output=True, text=True, cwd="/srv")
    if ok and r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout) if ok else r.stderr.strip()


def buy(customer, product="desk"):
    url = f"http://127.0.0.1:8000/checkout?customer={customer}&product={product}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="POST"), timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, json.load(e)


class Buying(threading.Thread):
    def __init__(self, customer):
        super().__init__(daemon=True)
        self.customer, self.result = customer, None
        self.start()

    def run(self):
        self.result = buy(self.customer)

    def end(self):
        self.join(20)
        return self.result


def orders(customer):
    with psycopg.connect("host=/run/postgresql dbname=shop user=postgres") as db:
        return [str(t) for (t,) in db.execute("SELECT total FROM orders WHERE customer = %s ORDER BY id", (customer,))]


class Breakpoint(unittest.TestCase):
    def tearDown(self):
        state = ask("status")["state"]
        self.assertEqual(state, "idle", "a test left the shop stopped")

    def test_original_goes_on_with_its_own_answer(self):
        ask("break", f"{APP}:{TOTAL}", "--if", "customer == 'mira'")
        mira = Buying("mira")
        ask("wait")
        self.assertEqual(buy("ada")[0], 200, "others are served while one request waits")
        ask("release")
        self.assertEqual(mira.end(), (500, {"error": "CheckViolation"}))
        self.assertEqual(buy("mira")[0], 500, "the breakpoint fires once")

    def test_copy_can_be_mended_and_run_on(self):
        before = orders("mira")
        ask("break", f"{APP}:{TOTAL}", "--if", "customer == 'mira'")
        mira = Buying("mira")
        ask("wait")
        self.assertEqual(ask("hold")["values"]["discount"], "Decimal('15')")
        ask("change", "discount", "Decimal('0.15')")
        self.assertEqual(ask("step", "over")["values"]["total"], "Decimal('187.00')")
        done = ask("step", "run")
        self.assertEqual(done["state"], "finished")
        self.assertIn("'total': '187.00'", done["outcome"]["returned"])
        status, answer = mira.end()
        self.assertEqual((status, answer["total"]), (200, "187.00"))
        self.assertEqual(orders("mira"), before + ["187.00"])

    def test_step_into_and_out(self):
        ask("break", f"{APP}:{CALL}")
        ada = Buying("ada")
        ask("wait")
        ask("hold")
        self.assertEqual(ask("step", "into")["at"]["function"], "checkout")
        seen = ask("step", "out")
        self.assertEqual(seen["at"]["function"], "do_POST")
        self.assertIn("'total': '220.00'", seen["outcome"]["returned"])
        ask("step", "run")
        self.assertEqual(ada.end()[0], 200)

    def test_a_function_that_fails_says_how(self):
        ask("break", f"{APP}:{TOTAL}", "--if", "customer == 'mira'")
        mira = Buying("mira")
        ask("wait")
        ask("hold")
        self.assertIn("CheckViolation", ask("step", "out")["outcome"]["raised"])
        ask("step", "run")
        self.assertEqual(mira.end()[0], 500)

    def test_a_call_can_be_faked(self):
        ask("break", f"{APP}:{TOTAL}", "--if", "customer == 'mira'")
        mira = Buying("mira")
        ask("wait")
        ask("hold")
        self.assertIn("no function called discount", ask("fake", "discount", "1", ok=False))
        self.assertIn("no function called db.nothing", ask("fake", "db.nothing", "1", ok=False))
        self.assertEqual(ask("fake", "db.execute", "__import__('types').SimpleNamespace(fetchone=lambda: (77,))")["fake"], "db.execute")
        self.assertIn("'order': 77", ask("step", "out")["outcome"]["returned"])
        ask("value", "delattr(db, 'execute')")  # there is no copy here, and the shop needs it back
        ask("step", "run")
        self.assertEqual(mira.end()[0], 200)

    def test_step_over_does_not_enter_the_call(self):
        ask("break", f"{APP}:{CALL}")
        ada = Buying("ada")
        ask("wait")
        ask("hold")
        self.assertEqual(ask("step", "over")["at"]["function"], "do_POST")
        ask("step", "run")
        self.assertEqual(ada.end()[0], 200)

    def test_condition_that_is_false_or_broken_never_stops_a_request(self):
        ask("break", f"{APP}:{TOTAL}", "--if", "customer == 'nobody'")
        self.assertEqual(buy("ada")[0], 200)
        self.assertEqual(ask("status")["state"], "armed")
        ask("disarm")
        ask("break", f"{APP}:{TOTAL}", "--if", "missing > 1")
        self.assertEqual(buy("ada")[0], 200)
        self.assertIn("NameError", ask("status")["note"])
        ask("disarm")

    def test_only_one_of_many_requests_stops(self):
        ask("break", f"{APP}:{TOTAL}")
        many = [Buying("ada") for _ in range(6)]
        ask("wait")
        time.sleep(1)
        self.assertEqual(sum(b.result is None for b in many), 1)
        ask("release")
        self.assertEqual([b.end()[0] for b in many], [200] * 6)

    def test_nobody_decides_and_the_request_goes_on(self):
        ask("break", f"{APP}:{TOTAL}")
        ada = Buying("ada")
        ask("wait")
        self.assertEqual(ada.end()[0], 200)
        self.assertIn("nobody decided", ask("status")["note"])

    def test_clear_answers_to_mistakes(self):
        self.assertIn("the next one is", ask("break", f"{APP}:1", ok=False))
        self.assertIn("no running code", ask("break", "/srv/nothing.py:3", ok=False))
        self.assertIn("no request is stopped", ask("release", ok=False))
        self.assertIn("invalid syntax", ask("break", f"{APP}:{TOTAL}", "--if", "customer ==", ok=False))

    def test_original_and_copy_are_kept_apart(self):
        ask("break", f"{APP}:{TOTAL}")
        ada = Buying("ada")
        ask("wait")
        self.assertIn("say first", ask("step", "over", ok=False))
        ask("hold")
        self.assertIn("this is a copy", ask("release", ok=False))
        self.assertIn("no local value", ask("change", "nothing", "1", ok=False))
        ask("step", "run")
        ada.end()


if __name__ == "__main__":
    unittest.main(verbosity=2)
