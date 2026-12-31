<div align="center">

# PELQUIN

### Put a breakpoint in your live server. It stops in a copy, and the live one goes on.

![status](https://img.shields.io/badge/status-works%20on%20virtax-green)
![runs on](https://img.shields.io/badge/runs%20on-virtax-blue)
![first language](https://img.shields.io/badge/first%20language-Python-3776AB)

[See it](#see-it) · [How it works](#how-it-works) · [What was measured](#what-was-measured) · [Try it](#try-it) · [Limits](#limits)

</div>

Pelquin is a debugger for live systems. When a request reaches the line you chose, it copies the whole running system: the app, its database and the connections between them. The live system goes on. The copy stays at that line, with a real debugger attached.

> Works on real virtax, with the app and its database on one machine or on two. It does not reach its own speed goal on GitHub's small machines yet, and the [measured times](#what-was-measured) say by how much.

## Contents

- [The problem](#the-problem)
- [See it](#see-it)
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

## See it

Checkout fails for one customer, mira. This is from a real session on virtax, shortened:

```text
$ python3 -m pelquin.terminal $SHOP /srv/shop/app.py:18 --if "customer == 'mira'"
A request is there. Copying the machine; the live request goes on.

  /srv/shop/app.py, line 18, in checkout
  ->   18      total = price * (1 - discount)
     customer = 'mira'
     discount = Decimal('15')
     price = Decimal('220')

(copy) try discount = Decimal('0.15') ; discount = Decimal('1.5') ; discount = 0
  as it is: raised CheckViolation('new row for relation "orders" violates check constraint ...
  discount = Decimal('0.15'): returned {'order': 1, 'total': '187.00'}
  discount = Decimal('1.5'): raised CheckViolation('new row for relation "orders" violates check constraint ...
  discount = 0: returned {'order': 1, 'total': '220.00'}
  4 copies, 4.6 s. The copy you are in has not changed.
```

Her discount was stored as 15 and should be 0.15. Each fix ran against her real data, in a copy of its own. The live shop's database was never touched, and it went on selling.

**[Watch the video](demo/pelquin.mp4)** (a minute and a half, with a computer's voice). It is a whole session with the shop and its database on two machines, recorded on virtax on 31 December 2026. To see the same session in your own terminal, you need only Python 3:

```sh
python3 demo/play.py demo/pelquin.cast
```

[`tests/record_demo.py`](tests/record_demo.py) made the recording. It runs every command it shows, and changes nothing in the output. [`demo/video.py`](demo/video.py) made the video from it, at the speed it had and with nothing cut. The voice was added after that, and says [this](demo/narration.txt).

## What it does

The core is a breakpoint in a live system that stops only in a copy. In the copy you see values, change them and step on. The rest builds on that:

| Feature | What you get |
|---|---|
| **Step back** | Every step is captured first, so you can return to the one before, with the database as it was then |
| **Try fixes** | Several changes at once, each in a copy of its own, and how the function ends with each |
| **Stop on error** | The first time a new error is thrown, a copy waits at the line that failed. `--unexpected` leaves out errors that the program names in an `except` |
| **Fake a call** | A copy can't reach a payment service. `fake charge = 200` lets the program go on as if it had answered |
| **App and database together** | Two machines copied as they were at one moment, with the connection between them still open |
| **Your own editor** | VS Code through its standard debugger protocol, or a terminal |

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

### Two machines at one moment

virtax captures each machine at an instant of its own. Two such captures do not fit together: one machine could remember an answer that the other has not given yet. So Pelquin pauses both, captures both, waits until both captures are really taken, and lets both go on. A packet that was on its way is in neither copy, which is what a lost packet is, and TCP sends it again. The test also captures them one after the other without a pause, and shows that those copies do not fit.

virtax gives every copy a new address, and drops what is sent from any other. So the old addresses come back on a small tunnel between the copies, and the open connection goes on inside it. virtax itself is not changed. If the program that holds the machines dies, a separate one lets them go on.

The code explains the rest: [`together.py`](pelquin/together.py), [`rejoin.py`](pelquin/rejoin.py).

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
| Breakpoint in a running Python 3.14 server, without a restart, with a condition, firing once | Works | [`tests/on_virtax.py`](tests/on_virtax.py) |
| A copy that stands at the line, can be changed and run on, and leaves the live database alone | Works | Same file |
| The copy cannot reach the internet | Works | Same file |
| Every live request is answered while the machine is captured | Works | Same file |
| Step back, program and database together | Works: 24 steps back in a row, over a real `INSERT` and its commit, in three runs | [`tests/back_on_virtax.py`](tests/back_on_virtax.py) |
| 48 steps back in a row, the most that are kept | Works | [`tests/limits_on_virtax.py`](tests/limits_on_virtax.py) |
| Copies inside an open Redis transaction, on a machine without Python, with a faked payment | Works | Same file |
| No copy is left when the terminal's window is closed | Works | Same file |
| Stop on error | Works | [`tests/back_on_virtax.py`](tests/back_on_virtax.py) |
| Leaving out expected errors | Works in Docker, not run on virtax | [`tests/test_errors.py`](tests/test_errors.py) |
| Terminal debugger, and trying fixes in copies | Works | [`tests/terminal_on_virtax.py`](tests/terminal_on_virtax.py) |
| Debug adapter for VS Code | Works, tested by sending it the messages an editor sends. Not tried in a VS Code window yet | [`tests/editor_on_virtax.py`](tests/editor_on_virtax.py) |
| App and database on two machines, copied at one moment | Works: right in 100 of 100 rounds over the last five runs | [`tests/two_on_virtax.py`](tests/two_on_virtax.py) |
| The terminal debugger across both: try a fix, step back over the `INSERT`, finish the order | Works | [`tests/terminal_two_on_virtax.py`](tests/terminal_two_on_virtax.py) |
| Stopped at the line for 11 minutes, then the order finished across both copies | Works, two runs | [`tests/long_on_virtax.py`](tests/long_on_virtax.py) |
| When virtax refuses a capture: the live request goes on, you are told, and nothing is left | Works | Same file |
| The slowest live request takes under half a second | **Not reached reliably on GitHub's machines** | [Below](#what-was-measured) |

## What was measured

31 December 2026, virtax 0.1.28, on GitHub's machines for private repositories: 2 processors and 7 GB, shared by virtax, the live machines, the customers and the copies. The live shop got 50 requests a second from another machine that was never captured, because virtax sets a captured machine's own clock back by the time it was held. The goal is that no live request takes half a second.

No live request failed in any of these runs. The times depend a lot on the computer that GitHub hands out:

| One machine, slowest live request | Processor | Each time |
|---|---|---|
| Capture alone, the first of a machine | EPYC 9V74 | 614 ms |
| | EPYC 9V45 | 453, 494 ms |
| Capture alone, later ones | EPYC 9V74 | 419, 385 ms |
| | EPYC 9V45 | 389, 293, 380, 396 ms |
| Capture and copy, later ones | EPYC 9V45 | 433, 427, 405 ms |
| At a breakpoint, before the change below | EPYC 7763 | 1151 ms |
| At a breakpoint, after it | EPYC 9V74 | 546, 459, 470 ms |

The change: the first capture of a machine is the slow one, so Pelquin takes it when the breakpoint is set, before anybody waits. That moves the cost, it does not remove it: around that first capture the slowest requests took 726, 547 and 525 ms.

| Two machines, 20 rounds each | Processor | Slowest live request | Rounds under half a second |
|---|---|---|---|
| | Xeon 6975P-C | 363 ms | 20 of 20 |
| Same code as the row above | Xeon 8573C | 1499 ms | 0 of 20 |
| The code as it is now | Xeon 6973P-C | 1072 ms | 0 of 20 |

Two older versions took up to 2382 and 1419 ms. A run before those got three rounds right, with requests of up to 9.3 seconds, and then ran out of memory because the test left its copies behind.

virtax holds one machine for a small part of the time. The rest is the machine being slow just after: GitHub's machines are virtual machines themselves, and there virtax does not put a machine's memory back in reach after a capture, so each page costs a fault at its first use. virtax's source says it does put it back on a physical server. Pelquin has not been measured on one.

On one machine a step takes about 0.7 seconds, because the copy is captured first, and a step back about 1.1 seconds (24 of each, three runs). Trying three fixes took 4.6 and 8.3 seconds on one machine, and 10.2 on two. With the first capture taken beforehand, the copy was ready 2 to 3 seconds after the hit on one machine (up to 10 without it), and 4.5 to 6.4 on two.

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

**With virtax.** `vx` must be on your PATH, with `VIRTAX_API` and `VIRTAX_API_KEY` set, and the Python program must run as root in its machine. To stop one of your own requests:

```sh
python3 -m pelquin.terminal MACHINE /path/in/the/machine/app.py:18 --if "customer == 'mira'"
python3 -m pelquin.terminal MACHINE /path/in/the/machine/app.py:18 --with DATABASE_MACHINE
python3 -m pelquin.terminal MACHINE --error --unexpected
```

`--pid` names the Python program's process, 1 unless you say otherwise. `h` lists what you can type. Leaving with `q`, or closing the window, removes every copy.

The tests make their own machines and networks and remove them at the end. Use a cluster made for trying things all the same:

```sh
python3 tests/on_virtax.py
python3 tests/back_on_virtax.py
python3 tests/terminal_on_virtax.py
python3 tests/editor_on_virtax.py
python3 tests/two_on_virtax.py
python3 tests/terminal_two_on_virtax.py
python3 tests/limits_on_virtax.py
python3 tests/long_on_virtax.py
```

`on_virtax.py` and `two_on_virtax.py` end in `FAIL` when a live request takes longer than half a second, also if all else is right. On GitHub's machines that is what usually happens.

The workflow [on virtax](.github/workflows/virtax.yml) does the same on GitHub, cluster included. Start it by hand and name the test.

## VS Code

The extension in [`vscode/`](vscode) starts the debug adapter. It needs Python 3.9 or newer on your computer and has no other packages.

1. Copy [`vscode/launch.example.json`](vscode/launch.example.json) to `.vscode/launch.json`, and fill in the live machine, the process and a network for the copies. `"with"` takes a list of machines to capture at the same moment, such as the database's; that setting has only been run from the terminal so far.
2. In this folder, run `code --extensionDevelopmentPath="$PWD/vscode" "$PWD"`. This loads the extension for that window only.
3. Set a breakpoint in `shop/app.py`, with a condition if you like, and press F5.

One breakpoint works at a time. Values show for the innermost function, as text, and a new value is a Python expression such as `Decimal('0.15')`. `fake charge = 200` works in the debug console. The session ends when the request ends in the copy, and closing it removes every copy.

## What comes next

- A physical server, to see what the times are where virtax is at home.
- Less waiting on small machines.
- C, C++ and Rust through GDB, and then Node.js. Python 3.14 came first because a debugger can [enter a running Python program](https://docs.python.org/3/library/sys.html#sys.remote_exec) without a restart.

## Limits

- **Only what runs on virtax is copied.** A database hosted elsewhere is not.
- **The copy holds real customer data.** It needs the same care as the live system. Pelquin removes copies when you leave, but not if it is killed with `kill -9` or your computer goes off.
- **A copy reaches nothing outside.** `fake` stands in for one function at a time, and gives the same answer to every call.
- **The live system is slow for a moment.** The request at the breakpoint waits for the capture, and others were slow for up to about a second and a half ([measured](#what-was-measured)). If nothing captures the machine, the request goes on by itself after 10 seconds.
- **Stop on error** stops at handled errors too, unless you say `--unexpected`. That reads the `except` lines around the error, and doesn't count `except Exception`. An error raised in a library shows at the program's own line where it came out, and changing a value there does not try that line again. The same type at the same line stops only once, until the program restarts.
- **Copies need room.** Each takes memory beside the live machine. When there is none, Pelquin says so, and the live request goes on.
- **With several machines,** the others need root and Python or Perl. PostgreSQL and Redis were tried, on two machines. 11 minutes is the longest stop tried.
- **At most 48 steps back are kept,** because virtax stacks at most 64 layers of memory.

## Other tools and earlier research

[Dynatrace Live Debugger](https://docs.dynatrace.com/docs/observe/application-observability/live-debugger) and similar tools show values from live code without stopping it. They fit when one value answers the question. Pelquin is for when you need to go on from the line and see what happens next.

The ideas behind it are older. [Halting a distributed program](https://minds.wisc.edu/items/7db9610b-c84a-426a-8bda-0855f78fd04a) in a consistent state was studied in 1988, and [stepping backwards with virtual machines](https://usenix.org/conference/2005-usenix-annual-technical-conference/debugging-operating-systems-time-traveling) in 2005.
