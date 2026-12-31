"""The terminal debugger with the shop on one machine and its database on another, on a real virtax cluster. Ends in PASS or FAIL."""
from shop_on_virtax import buy, check, run  # noqa: I001, it records what is made, so that it can be removed
import two_on_virtax as two
from terminal_on_virtax import debug, left

COUNT = "SELECT count(*) FROM orders WHERE customer = 'mira'"


def main():
    live = two.Live()
    before = left()
    shown, answer, code = debug(live.shop, live.pid, [two.WHERE, "--if", "customer == 'mira'", "--with", live.database],
                                ["try discount = Decimal('0.15')", "discount = Decimal('0.15')", "n", "n", "b", "b", "w", "n", "o",
                                 "b", "p db.execute(\"SELECT count(*) FROM orders WHERE customer = 'mira'\").fetchone()[0]", "o", "c", "q"])
    check("the command ends well", code == 0, code)
    check("mira's live request got its own answer", answer == 500, answer)
    check("without a change the function fails, as it did live", "as it is: raised CheckViolation" in shown)
    check("the right discount works, in copies of both machines", "discount = Decimal('0.15'): returned {'order'" in shown)
    check("after steps back the order still ends, twice, over the same connection", shown.count("the function returned {'order'") >= 2, shown.count("the function returned"))
    inside_order = shown.split("(copy) p db.execute")[-1] if "(copy) p db.execute" in shown else shown
    check("a step back over the INSERT takes the order out of the other machine's database too", "\n(copy)   0\n" in inside_order)
    check("the request runs to its end", "has run to its end" in shown)
    check("the live database has no order of mira's", two.sql(live.database, COUNT) == "0", two.sql(live.database, COUNT))
    check("nothing is left behind", left() == before, f"{before} before, {left()} after")
    check("the live shop goes on", buy(live.shop, "ada") == 200)


run(main)
