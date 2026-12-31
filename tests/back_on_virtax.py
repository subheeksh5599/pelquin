"""Steps back, and stopping at an error, on a real virtax cluster (ci/cluster.sh makes one). Ends in PASS or FAIL."""
import sys
import threading
import time
import traceback

from shop_on_virtax import APP, buy, check, failed, line_of, open_shop, say, sql  # noqa: I001, it finds pelquin
from pelquin.live import Failed, made, pelquin, stop_in_a_copy, stop_on_error, vx
from pelquin.session import Session, remove_machine

STEPS = 40  # more than one request has
COUNT = "SELECT count(*) FROM orders WHERE customer = 'ben'"
IN_REQUEST = f'db.execute("{COUNT}").fetchone()[0]'  # on the request's own connection, so it sees what is not committed
FIRST, INSERT = line_of("asked = {"), line_of("order = db.execute(")


def in_the_back(work):
    answer = []
    thread = threading.Thread(target=lambda: answer.append(work()))
    thread.start()
    return thread, answer


def there(session):
    """All that a step back must bring back."""
    seen = session.view()
    own = session.value(IN_REQUEST) if "db" in seen["values"] else None
    return {**seen, "orders the request sees": own, "orders in the database": sql(session.machine, COUNT)}


def shown(state):
    return f"line {state['at']['line']} of {state['at']['function']}, orders {state['orders the request sees']}/{state['orders in the database']}"


def timed(work, times):
    asked = time.perf_counter()
    result = work()
    times.append(time.perf_counter() - asked)
    return result


def spread(times):
    times = sorted(times)
    return f"middle {times[len(times) // 2]:.2f} s, slowest {times[-1]:.2f} s, {len(times)} times"


def steps_back(shop, pid, copies):
    thread, answer = in_the_back(lambda: (time.sleep(3), buy(shop, "ben"))[1])
    copied = stop_in_a_copy(shop, pid, f"{APP}:{FIRST}", "'ben' in self.path", "stopped", copies)
    thread.join()
    say(f"the copy stands at the line: {copied}")
    check("the live request was answered", answer == [200], answer)
    session = Session(copied["machine"], pid, copies, "walk")
    try:
        been, forward, back = [], [], []
        while len(been) < STEPS:
            been.append(there(session))
            seen = timed(lambda: session.step("into"), forward)
            if seen["state"] == "finished":
                break
        else:
            been.append(there(session))
            check("the request runs to its end", timed(lambda: session.step("run"), forward)["state"] == "finished")
        for state in been:
            say("  " + shown(state))
        before = next(i for i, s in enumerate(been) if s["at"]["line"] == INSERT)
        after = next(i for i in range(before, len(been)) if been[i]["values"].get("order"))
        check("the walk goes over the real INSERT", (been[before]["orders the request sees"], been[after]["orders the request sees"]) == ("0", "1"),
              f"{shown(been[before])} -> {shown(been[after])}")
        check("the walk goes over the commit", (been[after]["orders in the database"], been[-1]["orders in the database"]) == ("0", "1"))
        same = 0
        for state in reversed(been):
            timed(session.back, back)
            now = there(session)
            if now != state:
                check("a step back brings back line, values and database", False, f"{state} became {now}")
                break
            same += 1
        check("every step back in a row had the same line, values and database", same == len(been), f"{same} of {len(been)}")
        say(f"a step, with the capture before it: {spread(forward)}")
        say(f"a step back: {spread(back)}")
        try:
            session.back()
            check("a step back too many is refused", False)
        except Failed as refused:
            check("a step back too many is refused", "no step" in str(refused), refused)
        seen = session.step("over")
        check("the copy still goes on from where it came back to", seen["state"] == "held" and seen["at"]["line"] != FIRST, seen["at"])
    finally:
        session.close()
        session.close()
    remove_machine(copied["machine"])
    vx("point", "remove", copied["point"])


def errors(shop, pid, copies):
    thread, answer = in_the_back(lambda: (time.sleep(3), buy(shop, "mira"))[1])
    copied = stop_on_error(shop, pid, None, "error", copies)
    thread.join()
    say(f"the copy stands at the error: {copied}")
    check("the live request got its own error", answer == [500], answer)
    session = Session(copied["machine"], pid, copies, "error")
    try:
        seen = session.view()
        check("the copy stands at the line that failed", INSERT <= seen["at"]["line"] < INSERT + 4 and seen["at"]["function"] == "checkout", seen["at"])
        check("it says which error it is", seen["raised"]["type"] == "CheckViolation", seen["raised"])
        check("it shows the value behind it", seen["values"]["total"] == "Decimal('-3080')", seen["values"]["total"])
        after = session.step("over")
        check("a step goes on to where the error is handled", after["at"]["function"] == "do_POST", after["at"])
        check("a step back returns to the error", session.back() == seen)
    finally:
        session.close()
    pelquin(shop, pid, "catch")
    check("the same error does not stop the live shop again", buy(shop, "mira") == 500 and pelquin(shop, pid, "status")["state"] == "armed")
    pelquin(shop, pid, "disarm")
    remove_machine(copied["machine"])
    vx("point", "remove", copied["point"])


def main():
    live, copies = (made("network", "create", "--name", n)["id"] for n in ("live", "copies"))
    shop, pid = open_shop(live)
    steps_back(shop, pid, copies)
    errors(shop, pid, copies)
    left = {"machines": vx("machine", "list"), "points": vx("point", "list"), "disks": vx("disk", "list")}
    check("only the live machine and its disk are left", [len(t.strip().splitlines()) for t in left.values()] == [2, 1, 2], left)


try:
    main()
except Exception:
    traceback.print_exc()
    failed.append("it broke off")
print("FAIL: " + "; ".join(failed) if failed else "PASS", flush=True)
sys.exit(bool(failed))
