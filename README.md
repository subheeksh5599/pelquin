<div align="center">

# PELQUIN

### Put a breakpoint in your live server. It stops in a copy, and your users never notice.

![status](https://img.shields.io/badge/status-being%20built-orange)
![runs on](https://img.shields.io/badge/runs%20on-virtax-blue)
![first language](https://img.shields.io/badge/first%20language-Python-3776AB)

[How it works](#how-it-works) · [Status](#status) · [Build plan](#build-plan) · [Limits](#limits)

</div>

Pelquin is a debugger for live systems. When a request reaches the line you chose, it copies the whole running system: the app, its database and the connections between them. The live system goes on. The copy stays at that line, with a real debugger attached.

> **The copying is not built yet.** The breakpoint and the debugger work in a running Python server. Copying that server with virtax comes next. The [status table](#status) says what runs today and changes only when a test passes.

## Contents

- [The problem](#the-problem)
- [An example](#an-example)
- [What it will do](#what-it-will-do)
- [How it works](#how-it-works)
- [Why it needs virtax](#why-it-needs-virtax)
- [Status](#status)
- [Try what runs today](#try-what-runs-today)
- [Build plan](#build-plan)
- [Limits](#limits)
- [Other tools and earlier research](#other-tools-and-earlier-research)

## The problem

On your own computer, you find a bug by stopping the program at a line, looking at every value and going on step by step. On a live server, that would make every user wait. So you read logs, add another log line, deploy again and hope the bug comes back.

## An example

Checkout fails for one customer.

1. You set a breakpoint on the checkout line, for that customer only.
2. They try again. A copy of the shop stops at that line, and the real shop goes on selling.
3. In the copy, you step through the order and see the wrong price.
4. You step back, change the price and run on. The order goes through in the copy.

Now you know the cause, and the live shop's data was never touched.

## What it will do

The core is a breakpoint in a live system that stops only in a copy. Three features build on it:

| Feature | What you get |
|---|---|
| **Step back** | Every step is saved, so you can return to the one before |
| **Stop on error** | The first time a new error is thrown, a copy waits at the line that failed |
| **Your own editor** | VS Code connects to the copy through its standard debugger protocol |

## How it works

```mermaid
sequenceDiagram
    participant U as User
    participant L as Live system
    participant V as virtax
    participant C as Copy
    participant D as Developer
    D->>L: set a breakpoint
    U->>L: request reaches the line
    L->>V: capture everything now
    V-->>L: captured, go on
    L-->>U: normal answer
    V->>C: start from the capture
    C-->>D: stopped at the line
    D->>C: step, step back, change a value
```

1. **Set.** A small service inside the machine sets a breakpoint that fires once. It can have a condition, such as one customer's ID.
2. **Capture.** When a request reaches the line, virtax captures the machine: memory, disks and every running program. The breakpoint is removed and the request goes on.
3. **Copy.** A new machine starts from the capture. The debugger was copied too, and there it is still stopped at the line.
4. **Seal.** The copy has no way out to the internet, so it can't email a customer or charge a card.
5. **Debug.** Your editor connects to the copy. Each step is captured first, and "step back" starts the capture before it.

With several machines, all of them are captured at one moment. The copies get a private network where the old addresses still work, so open connections stay alive.

## Why it needs virtax

| What Pelquin needs | What virtax gives |
|---|---|
| A copy that can run on, not only be looked at | A [point](https://docs.virtax.dev/concepts/points) holds the memory and disks of a running machine. An ordinary Linux [`fork`](https://man7.org/linux/man-pages/man2/fork.2.html) brings only one thread along |
| A live system that hardly waits | A capture holds the machine still for an instant, and the machine runs on |
| A copy that can't affect the outside | Private networks between machines, with the way out closed |
| Many saved steps | Copies share unchanged memory |

## Status

| Part | State | Proof |
|---|---|---|
| Breakpoint in a running Python 3.14 server, without a restart, with a condition, firing once | Works | [`tests/test_breakpoint.py`](tests/test_breakpoint.py) |
| Only the request at the line waits; without a decision it goes on by itself after 10 seconds | Works | Same file |
| See values, change them, step over, into and out, run on | Works | Same file |
| 50 requests a second go on while requests are stopped | Works, with a 0.15 second wait in place of a real capture | [`tests/load.py`](tests/load.py) |
| Copy of the live machine, made by virtax | Not started | None yet |
| Step back | Not started | None yet |
| App and database on two machines, captured together | Not started | None yet |
| Stop on error | Not started | None yet |
| VS Code connection | Not started | None yet |

Until virtax does the copying, "this is a copy" is something you tell Pelquin, and the values you change are those of the one shop there is.

## Try what runs today

You need Docker. This builds a small shop with a real PostgreSQL, runs the tests against it and ends in `PASS` or `FAIL`:

```sh
tests/run.sh
```

To try it by hand, start the shop and open a shell in it:

```sh
docker run -d --rm --name pelquin-dev pelquin-shop:dev
docker exec -it pelquin-dev bash
```

In that shell, set a breakpoint for one customer, and send that customer's order:

```sh
python -m pelquin 1 break /srv/shop/app.py:18 --if "customer == 'mira'"
python -c "import urllib.request as u; print(u.urlopen(u.Request('http://127.0.0.1:8000/checkout?customer=mira&product=desk', method='POST')).read())" &
python -m pelquin 1 wait
python -m pelquin 1 hold
python -m pelquin 1 change discount "Decimal('0.15')"
python -m pelquin 1 step run
```

Say `hold` within 10 seconds, or the request goes on. `docker stop pelquin-dev` ends it.

## Build plan

**Test 1: one machine.** A small shop, with Python and PostgreSQL in one virtax machine, gets 50 requests a second while a breakpoint on its checkout line fires. It passes if:

- every request to the live shop is answered, the slowest within half a second;
- the copy stands at that line and shows the right values;
- a step over the order's query changes the copy's data and not the live shop's;
- one step back returns to the line.

**Test 2: two machines.** The shop and its database run on separate machines and are captured at one moment. It passes if the connection between them is still open in the copy, and the copy can finish the order.

**Then:** stop on error, the VS Code connection, and a public test run that anyone can repeat.

**Languages:** Python 3.14 or newer first, because a debugger can [enter a running Python program](https://docs.python.org/3/library/sys.html#sys.remote_exec) without a restart. C, C++ and Rust come next, through GDB, and then Node.js.

## Limits

These come from the design and will stay true once it is built:

- **Only what runs on virtax is copied.** A database hosted elsewhere is not.
- **The copy holds real customer data.** It needs the same care as the live system.
- **Calls to the outside get no answer in the copy.** A step that calls a payment service will fail there.
- **The request that reaches the breakpoint waits for the capture.** A server with a single thread waits as a whole. How long is not measured yet.
- **Steps back are limited.** virtax stacks at most 64 layers of memory.

## Other tools and earlier research

[Dynatrace Live Debugger](https://docs.dynatrace.com/docs/observe/application-observability/live-debugger) and similar tools show values from live code without stopping it. They fit when one value answers the question. Pelquin is for when you need to go on from the line and see what happens next.

The ideas behind it are older. [Halting a distributed program](https://minds.wisc.edu/items/7db9610b-c84a-426a-8bda-0855f78fd04a) in a consistent state was studied in 1988, and [stepping backwards with virtual machines](https://usenix.org/conference/2005-usenix-annual-technical-conference/debugging-operating-systems-time-traveling) in 2005.
