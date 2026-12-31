<div align="center">

# PELQUIN

### Put a breakpoint in your live server. It stops in a copy, and the live one goes on.

![status](https://img.shields.io/badge/status-being%20built-orange)
![runs on](https://img.shields.io/badge/runs%20on-virtax-blue)
![first language](https://img.shields.io/badge/first%20language-Python-3776AB)

[How it works](#how-it-works) · [Status](#status) · [Try it](#try-it) · [Limits](#limits)

</div>

Pelquin is a debugger for live systems. When a request reaches the line you chose, it copies the whole running system: the app, its database and the connections between them. The live system goes on. The copy stays at that line, with a real debugger attached.

> **Works on one virtax machine; two machines are being built.** The [status table](#status) says what runs today, with the measured times, the bad ones too.

## Contents

- [The problem](#the-problem)
- [An example](#an-example)
- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Why it needs virtax](#why-it-needs-virtax)
- [Status](#status)
- [What was measured](#what-was-measured)
- [Try it](#try-it)
- [VS Code](#vs-code)
- [What comes next](#what-comes-next)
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

## What it does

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

With an app and its database on two machines, both are to be captured at one moment, with the connection between them still open in the copies. This part is not finished.

## Why it needs virtax

| What Pelquin needs | What virtax gives |
|---|---|
| A copy that can run on, not only be looked at | A [point](https://docs.virtax.dev/concepts/points) holds the memory and disks of a running machine. An ordinary Linux [`fork`](https://man7.org/linux/man-pages/man2/fork.2.html) brings only one thread along |
| A live system that hardly waits | A capture holds the machine still for a moment, and the machine runs on ([measured](#what-was-measured)) |
| A copy that can't affect the outside | Private networks between machines, with the way out closed |
| Many saved steps | Copies share unchanged memory |

## Status

"On virtax" means a real cluster of one, made from nothing on one of GitHub's machines by [`ci/cluster.sh`](ci/cluster.sh).

| Part | State | Proof |
|---|---|---|
| Breakpoint in a running Python 3.14 server, without a restart, with a condition, firing once | Works on virtax | [`tests/on_virtax.py`](tests/on_virtax.py) |
| A copy that stands at the line, can be changed and run on, and leaves the live database alone | Works on virtax | Same file |
| The copy cannot reach the internet | Works on virtax | Same file |
| Every live request is answered while the machine is captured | Works on virtax | Same file |
| The slowest live request takes under half a second | **Not met on GitHub's machines** | [Measured below](#what-was-measured) |
| Step back, program and database together | Works on virtax: 24 steps back in a row, over a real `INSERT` and its commit | [`tests/back_on_virtax.py`](tests/back_on_virtax.py) |
| Stop on error | Works on virtax | Same file |
| Debug adapter for VS Code | Works on virtax, tested by sending it the messages an editor sends. Not tried in a VS Code window yet | [`tests/editor_on_virtax.py`](tests/editor_on_virtax.py) |
| App and database on two machines, captured together | Being built | None yet |

## What was measured

31 December 2026, virtax 0.1.28, on GitHub's machines for private repositories: 2 processors and 7 GB, shared by virtax, the live machine, its customers and the copy. The shop's machine had 2 processors and 1 GB, and got 50 requests a second from another machine that was never captured. No request failed in any run. GitHub gives each run whatever machine is free, and the times depend on it a lot.

| What was done | Processor | Slowest live request, each time |
|---|---|---|
| First capture of a machine, no breakpoint | EPYC 9V74 | 614 ms |
| | EPYC 9V45 | 453 and 494 ms |
| Later captures, no breakpoint | EPYC 9V74 | 419 and 385 ms |
| | EPYC 9V45 | 389, 293, 380 and 396 ms |
| Later captures with a copy made from each | EPYC 9V45 | 433, 427 and 405 ms |
| Breakpoint, first capture and copy | EPYC 7763 | 1151 ms |

virtax held the machine for a small part of that time. The rest is the machine being slow just after: GitHub's machines are virtual machines themselves, and there virtax does not put a machine's memory back in reach after a capture, so each page costs a fault at its first use. virtax's source says it does put it back on a physical server. Pelquin has not been measured on one.

A step takes about 0.7 seconds, because the copy is captured first, and a step back about 1.1 seconds (24 of each, one run). The copy was ready between 1 and 10 seconds after the capture.

## Try it

**Without virtax.** You need Docker and Python 3. This builds a small shop with a real PostgreSQL, runs the tests against it and ends in `PASS` or `FAIL`:

```sh
tests/run.sh
```

To try the debugger by hand, start the shop and open a shell in it:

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

There is no copy here, so `hold` stops the one shop there is. Say it within 10 seconds, or the request goes on. `docker stop pelquin-dev` ends it.

**With virtax.** `vx` must be on your PATH, with `VIRTAX_API` and `VIRTAX_API_KEY` set. The tests make their own machines and networks and remove them at the end. Use a cluster made for trying things all the same:

```sh
python3 tests/on_virtax.py
python3 tests/back_on_virtax.py
python3 tests/editor_on_virtax.py
```

The workflow [on virtax](.github/workflows/virtax.yml) does the same on GitHub, cluster included. Start it by hand and name the test.

## VS Code

The extension in [`vscode/`](vscode) starts the debug adapter. It needs Python 3.9 or newer on your computer and has no other packages.

1. Copy [`vscode/launch.example.json`](vscode/launch.example.json) to `.vscode/launch.json`, and fill in the live machine, the process and a network for the copies.
2. In this folder, run `code --extensionDevelopmentPath="$PWD/vscode" "$PWD"`. This loads the extension for that window only.
3. Set a breakpoint in `shop/app.py`, with a condition if you like, and press F5.

One breakpoint works at a time. Values show for the innermost function, as text, and a new value is a Python expression such as `Decimal('0.15')`. The session ends when the request ends in the copy, and closing it removes every copy.

## What comes next

- The app and its database on two machines, captured at one moment.
- C, C++ and Rust through GDB, and then Node.js. Python 3.14 came first because a debugger can [enter a running Python program](https://docs.python.org/3/library/sys.html#sys.remote_exec) without a restart.

## Limits

- **Only what runs on virtax is copied.** A database hosted elsewhere is not.
- **The copy holds real customer data.** It needs the same care as the live system.
- **Calls to the outside get no answer in the copy.** A step that calls a payment service will fail there.
- **The live system is slow for a moment.** The request at the breakpoint waits for the capture, and others were slow for up to about a second. If nothing captures the machine, the request goes on by itself after 10 seconds.
- **Stop on error stops at errors the program handles too,** because Python cannot tell yet whether somebody will. Name a type of error to narrow it. An error raised in a library shows at the program's own line where it came out, and changing a value there does not try that line again.
- **The same error** means the same type, file and line, and is forgotten when the program restarts.
- **At most 48 steps back are kept,** because virtax stacks at most 64 layers of memory. 24 were tested.

## Other tools and earlier research

[Dynatrace Live Debugger](https://docs.dynatrace.com/docs/observe/application-observability/live-debugger) and similar tools show values from live code without stopping it. They fit when one value answers the question. Pelquin is for when you need to go on from the line and see what happens next.

The ideas behind it are older. [Halting a distributed program](https://minds.wisc.edu/items/7db9610b-c84a-426a-8bda-0855f78fd04a) in a consistent state was studied in 1988, and [stepping backwards with virtual machines](https://usenix.org/conference/2005-usenix-annual-technical-conference/debugging-operating-systems-time-traveling) in 2005.
