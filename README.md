<div align="center">

# PELQUIN

### Put a breakpoint in your live server. It stops in a copy, and the live one goes on.

![status](https://img.shields.io/badge/status-works%20on%20virtax-green)
![runs on](https://img.shields.io/badge/runs%20on-virtax-blue)
![first language](https://img.shields.io/badge/first%20language-Python-3776AB)

[See it](#see-it) · [How it works](#how-it-works) · [What was measured](#what-was-measured) · [Install](#install) · [Limits](#limits)

</div>

Pelquin is a debugger for live systems. When a request reaches the line you chose, it copies the whole running system: the app, its database and the connections between them. The live system goes on. The copy stays at that line, with a real debugger attached.

> Works on real virtax, with the app and its database on one machine or on two. It does not reach its own speed goal on GitHub's small machines yet, and the [measured times](#what-was-measured) say by how much.

## Contents

- [The problem](#the-problem)
- [See it](#see-it)
- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Why it needs virtax](#why-it-needs-virtax)
- [Install](#install)
- [Use it](#use-it)
- [Try it without virtax](#try-it-without-virtax)
- [Status](#status)
- [Tests on virtax](#tests-on-virtax)
- [What was measured](#what-was-measured)
- [What comes next](#what-comes-next)
- [Limits](#limits)
- [Other tools and earlier research](#other-tools-and-earlier-research)
- [License](#license)

## The problem

On your own computer, you find a bug by stopping the program at a line, looking at every value and going on step by step. On a live server, that would make every user wait. So you read logs, add another log line, deploy again and hope the bug comes back.

## See it

Checkout fails for one customer, mira. This is from a real session on virtax, shortened, and with the command's name of today:

```text
$ pelquin debug $SHOP /srv/shop/app.py:18 --if "customer == 'mira'"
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

**[Watch the video](demo/pelquin.mp4)** (just under two minutes, with a computer's voice). It explains Pelquin with the values of a real session, the shop and its database on two machines. [Here](demo/narration.txt) is what it says, and where each picture comes from.

The session itself was recorded on virtax on 31 December 2026. To see it in your own terminal, at the speed it had, you need only Python 3:

```sh
python3 demo/play.py demo/pelquin.cast
```

[`tests/record_demo.py`](tests/record_demo.py) made the recording. It runs every command it shows, and changes nothing in the output.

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

## Install

You need Python 3.9 or newer on your computer, and virtax's command line `vx`, pointed at your cluster with `VIRTAX_API` and `VIRTAX_API_KEY`. Pelquin has no other dependencies, and nothing is installed in the live machine.

```sh
pip install git+https://github.com/subheeksh5599/pelquin
```

The program you debug must run Python 3.14 in a virtax machine where commands run as root. The program itself may run as any user. This says whether all of that is there, and changes nothing:

```sh
pelquin check MACHINE
```

## Use it

```sh
pelquin debug MACHINE /path/in/the/machine/app.py:18 --if "customer == 'mira'"
pelquin debug MACHINE /path/in/the/machine/app.py:18 --with DATABASE_MACHINE
pelquin debug MACHINE --error --unexpected
```

The breakpoint is set in every process of the server, and in those that it starts while you wait. The first request that reaches the line stops, in a copy. `h` lists what you can type there: step, step back, change, try, fake.

| Command | What it does |
|---|---|
| `pelquin debug` | Everything above. `--pid` names the server's first process, 1 unless you say otherwise |
| `pelquin check MACHINE` | Says whether Pelquin can work there, and what is missing |
| `pelquin leave MACHINE` | Takes Pelquin out of a live machine. A session does that itself when it ends; this is for one that was killed |
| `pelquin clean` | Finds the copies and captures of a session that was killed, and asks before it removes them |

### VS Code

```sh
python3 vscode/build.py
code --install-extension pelquin.vsix
```

Run these in a clone of this repository. Then copy [`vscode/launch.example.json`](vscode/launch.example.json) to `.vscode/launch.json` in your project, fill in the machine and where your files are in it, set a breakpoint, with a condition if you like, and press F5. The step buttons work, step back too. `fake charge = 200` works in the debug console. `"with"` takes a list of machines to capture at the same moment; that setting has only been run from the terminal so far.

One breakpoint works at a time. Values show for the innermost function, as text, and a new value is a Python expression such as `Decimal('0.15')`. The session ends when the request ends in the copy.

## Try it without virtax

You need Docker and Python 3. This builds a small shop with a real PostgreSQL, runs the tests against it, gunicorn and uvicorn servers among them, and ends in `PASS` or `FAIL`:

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

## Status

"On virtax" means a real cluster of one, made from nothing on one of GitHub's machines by [`ci/cluster.sh`](ci/cluster.sh).

| Part | State | Proof |
|---|---|---|
| Breakpoint in a running Python 3.14 server, without a restart, with a condition, firing once | Works | [`tests/on_virtax.py`](tests/on_virtax.py) |
| A copy that stands at the line, can be changed and run on, and leaves the live database alone | Works | Same file |
| The copy cannot reach the internet | Works | Same file |
| Every live request is answered while the machine is captured | Works | Same file |
| Step back, program and database together | Works: 24 steps back in a row, over a real `INSERT` and its commit, in four runs | [`tests/back_on_virtax.py`](tests/back_on_virtax.py) |
| 48 steps back in a row, the most that are kept | Works | [`tests/limits_on_virtax.py`](tests/limits_on_virtax.py) |
| Copies inside an open Redis transaction, on a machine without Python, with a faked payment | Works | Same file |
| No copy is left when the terminal's window is closed | Works | Same file |
| Stop on error | Works | [`tests/back_on_virtax.py`](tests/back_on_virtax.py) |
| Leaving out expected errors | Works in Docker, not run on virtax | [`tests/test_errors.py`](tests/test_errors.py) |
| Terminal debugger, and trying fixes in copies | Works | [`tests/terminal_on_virtax.py`](tests/terminal_on_virtax.py) |
| VS Code | Works: a real window, driven by VS Code's own debug commands, step back among them | [`tests/window_on_virtax.py`](tests/window_on_virtax.py), [`tests/editor_on_virtax.py`](tests/editor_on_virtax.py) |
| gunicorn with three processes that do not run as root, under load | Works | [`tests/servers_on_virtax.py`](tests/servers_on_virtax.py) |
| uvicorn, an async server, under load | Works, with the wait named in the [limits](#limits) | Same file |
| Taking Pelquin out of the live machine, and removing what a killed session left | Works | Same file |
| App and database on two machines, copied at one moment | Works: right in 20 of 20 rounds, and in 100 of 100 over the five runs before version 0.9 | [`tests/two_on_virtax.py`](tests/two_on_virtax.py) |
| The terminal debugger across both: try a fix, step back over the `INSERT`, finish the order | Works | [`tests/terminal_two_on_virtax.py`](tests/terminal_two_on_virtax.py) |
| Stopped at the line for 11 minutes, then the order finished across both copies | Works, two runs | [`tests/long_on_virtax.py`](tests/long_on_virtax.py) |
| When virtax refuses a capture: the live request goes on, you are told, and nothing is left | Works | Same file |
| The slowest live request takes under half a second | **Not reached reliably on GitHub's machines** | [Below](#what-was-measured) |

## Tests on virtax

They make their own machines and networks and remove them at the end. Use a cluster made for trying things all the same. The workflow [on virtax](.github/workflows/virtax.yml) runs them on GitHub, cluster included: start it by hand and name the files. The [status](#status) says which file proves what.

```sh
python3 tests/servers_on_virtax.py
```

`on_virtax.py`, `two_on_virtax.py` and `servers_on_virtax.py` check two things. They end in `FAIL` when something is wrong. When all is right but a live request took half a second or more, they say `TOO SLOW` on a line of its own.

## What was measured

On GitHub's small machines, 2 processors and 7 GB for virtax, the live machines, the customers and the copies together. No live request failed. The goal is that none takes half a second:

| Live system | Slowest request while the breakpoint is prepared | Slowest request from the breakpoint on |
|---|---|---|
| The shop with PostgreSQL, 3 rounds | 544 ms | **512 ms**, the other rounds 487 and 465 |
| gunicorn, three processes, 4 rounds | **1724 ms** | 251 ms |
| uvicorn, one event loop, 2 rounds | 360 ms | 241 ms |
| A machine with 2 GB in use, captured only | **1015 ms** | 85 ms |
| Shop and database on two machines, 20 rounds | | **1011 ms**, and 1 round of 20 under half a second |

Before anybody waits at the breakpoint, Pelquin captures the machine once, because the first capture is the slow one. That is the middle column. On a physical server virtax should be faster, but that has not been measured. [All numbers](docs/measured.md), older and worse ones included.

## What comes next

- A physical server, to see what the times are where virtax is at home.
- Less waiting on small machines.
- C, C++ and Rust through GDB, and then Node.js. Python 3.14 came first because a debugger can [enter a running Python program](https://docs.python.org/3/library/sys.html#sys.remote_exec) without a restart.

## Limits

- **Python 3.14 only,** in a machine where commands run as root. Older versions cannot be entered while they run.
- **Everything in the machine waits during a capture,** not only the request at the breakpoint.
- **An async server waits longer.** There, one event loop serves all requests of a process in turn, so while a request stands at the line, the others of that process wait too. Pelquin tells you when the line is such a one, and lets the request go on after 4 seconds if nothing has captured the machine, instead of 10.
- **The live machine's clock falls behind.** virtax sets a captured machine's clock back by the time it was held. Pelquin cannot change that. Where the time matters, let the machine set its clock from the network.
- **A process that sleeps is woken with a signal** that it handles anyway: `SIGCHLD`, or `SIGWINCH` in a server's workers. Without that, an idle server may not notice the breakpoint for many seconds. A signal that the program does not handle is never sent.
- **It has not been used on anybody's real service yet,** only on the shop and the small servers in these tests, with one virtax worker.
- **Only what runs on virtax is copied.** A database hosted elsewhere is not.
- **The copy holds real customer data.** It needs the same care as the live system. Pelquin removes copies when you leave. If it is killed with `kill -9` or your computer goes off, `pelquin clean` finds and removes them.
- **A copy reaches nothing outside.** `fake` stands in for one function at a time, and gives the same answer to every call.
- **The live system is slow for a moment.** The request at the breakpoint waits for the capture, and others are slow too, already when the breakpoint is set: up to 1.7 seconds here ([measured](#what-was-measured)). If nothing captures the machine, the request goes on by itself after 10 seconds, or 4 in an async server.
- **Stop on error** stops at handled errors too, unless you say `--unexpected`. That reads the `except` lines around the error, and doesn't count `except Exception`. An error raised in a library shows at the program's own line where it came out, and changing a value there does not try that line again. Each session stops at one error, and the next session may stop at the same one again.
- **Copies need room.** Each takes memory beside the live machine. When there is none, Pelquin says so, and the live request goes on.
- **A big machine takes longer.** 2 GB in use is the most that was tried. Its first capture took 23 seconds to write, while the machine ran on.
- **With several machines,** the others need root and Python or Perl. PostgreSQL and Redis were tried, on two machines. 11 minutes is the longest stop tried.
- **At most 48 steps back are kept,** because virtax stacks at most 64 layers of memory.

## Other tools and earlier research

[Dynatrace Live Debugger](https://docs.dynatrace.com/docs/observe/application-observability/live-debugger) and similar tools show values from live code without stopping it. They fit when one value answers the question. Pelquin is for when you need to go on from the line and see what happens next.

The ideas behind it are older. [Halting a distributed program](https://minds.wisc.edu/items/7db9610b-c84a-426a-8bda-0855f78fd04a) in a consistent state was studied in 1988, and [stepping backwards with virtual machines](https://usenix.org/conference/2005-usenix-annual-technical-conference/debugging-operating-systems-time-traveling) in 2005.

## License

[MIT](LICENSE). What changed from version to version is in the [changelog](CHANGELOG.md).
