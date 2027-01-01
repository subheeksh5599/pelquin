<div align="center">

# PELQUIN

### Put a breakpoint in your live server. It stops in a copy, and the live one goes on.

[![tests](https://github.com/subheeksh5599/pelquin/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/subheeksh5599/pelquin/actions/workflows/tests.yml)
![runs on virtax](https://img.shields.io/badge/runs%20on-virtax-0B2821)
![Python 3.14](https://img.shields.io/badge/debugs-Python%203.14-3776AB)
![live requests failed: 0 of 184,000](https://img.shields.io/badge/live%20requests%20failed-0%20of%20184%2C000-2ecc71)
[![license MIT](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)

[![Watch the demo: the live shop goes on above, the copy stands at line 18 below](docs/video.png)](https://youtu.be/EZL63owEQIE)

Pelquin is a debugger for live systems. When a request reaches the line you chose, **virtax copies the whole running system**: the app, its database and the open connections between them. Your users go on. You get the copy, standing at that line, with a real debugger attached. Step, step back, or try three fixes at once on the real data. The live server is never the one that stops for you.

### ▶ [See it run, 2:51](https://youtu.be/EZL63owEQIE) · ▶ [The animation alone, 1:54](demo/pelquin.mp4)

The animation explains Pelquin. "See it run" opens with a minute of that animation. The rest is a real recording on virtax, with the shop and its database on two machines: first in the terminal, then in a VS Code window. A strip below shows what the other customers saw in the same seconds: 2,106 orders answered, none failed, the slowest after 928 ms. It was recorded before version 0.9.1. It says that both machines stand still for a moment, and now [they keep running](#two-machines-at-one-moment). The same video is [in this repository](demo/session.mp4). The recording plays at its real speed, and only VS Code's start is left out.

**[ See it in one command ↓ ](#-see-it-in-one-command)** · **[ Run it locally ↓ ](#run-it-locally)** · **[ Install ↓ ](#install)** · **[ Architecture ↓ ](#architecture)** · **[ Proof ↓ ](#whats-real-the-status-table)**

</div>

## The 20-second pitch

On your own computer you find a bug by stopping the program at a line and looking around. On a live server that would make every customer wait. So you read logs, add another log line, deploy, and hope the bug comes back.

**Pelquin gives you the breakpoint back.** You set it in the live server, without a restart. The request that reaches it is held only while virtax captures the machine, and then it goes on to its normal answer. What stops for you is a copy, with the same memory, the same data and the same half-finished request.

```
You set a breakpoint in the live server
      |
      v
A request reaches the line ---> virtax captures memory, disks and programs
      |
      +--> LIVE   the request goes on, the customer gets the normal answer
      |
      +--> COPY   stands at the same line, sealed off from the outside
                    |
                    +--> step, step back, change a value
                    +--> try three fixes, each in a copy of its own
                    +--> finish the order; the live database never hears of it
```

The copy is the product: **break → capture → copy → debug → throw away.**

---

## Speed

The goal is that no live request takes half a second. On GitHub's small machines that depends on the processor that GitHub hands out. On a fast one Pelquin reaches it every time, and on the slowest one it never did:

| Slowest live request | While the breakpoint is set | From the breakpoint on |
|---|---|---|
| Shop and database on two machines, a fast processor, 10 rounds | up to 240 ms | up to **267 ms**, 10 of 10 rounds under half a second |
| The same, a slower processor, 10 rounds | up to 495 ms | up to **672 ms**, 9 of 10 rounds under half a second |
| The same computer, the old way, with both machines paused | up to 576 ms | up to **1078 ms**, 5 of 10 |
| The same, the slowest processor, 20 rounds | up to 592 ms | up to **610 ms**, **0 of 20** rounds under half a second |
| Shop and database on one machine, 6 rounds on two processors | 497 to 786 ms | 435 to 569 ms |
| gunicorn, three processes, 2 rounds | 492 to 707 ms | 151 to 169 ms |
| uvicorn, one event loop, 1 round | 398 ms | 208 ms |
| A machine with 2 GB in use, its first capture | **2011 ms** | 47 ms at the second capture |

Older versions were slower: up to 2382 ms in a full run with two machines, and up to 1724 ms with gunicorn. A run that broke off, out of memory, had up to 9.3 s.

No live request failed in any of the full runs. Most of the wait is not the capture itself: GitHub's machines are virtual machines, where virtax leaves a machine slow for a while after a capture, and its source says that a physical server does not have this. Pelquin has not been measured on one yet. [All numbers](docs/measured.md).

---

## Table of contents

- [Speed](#speed)
- [What is new](#what-is-new)
- [See it in one command](#-see-it-in-one-command)
- [The problem Pelquin solves](#the-problem-pelquin-solves)
- [Why virtax?](#why-virtax)
- [How Pelquin works](#how-pelquin-works)
  - [1 · The breakpoint goes into the running program](#1--the-breakpoint-goes-into-the-running-program)
  - [2 · A request reaches the line, and virtax captures the machine](#2--a-request-reaches-the-line-and-virtax-captures-the-machine)
  - [3 · The live one goes on, the copy stays](#3--the-live-one-goes-on-the-copy-stays)
  - [4 · You debug the copy](#4--you-debug-the-copy)
  - [5 · Every step can be taken back](#5--every-step-can-be-taken-back)
  - [6 · Several fixes at once](#6--several-fixes-at-once)
- [Two machines at one moment](#two-machines-at-one-moment)
- [Architecture](#architecture)
  - [Component by component](#component-by-component)
- [Install](#install)
  - [Commands](#commands)
  - [In the copy](#in-the-copy)
  - [Stop on an error instead of a line](#stop-on-an-error-instead-of-a-line)
- [VS Code](#vs-code)
- [Run it locally](#run-it-locally)
- [Safety, enforced at the breakpoint](#safety-enforced-at-the-breakpoint)
  - [Before you use it on a real server](#before-you-use-it-on-a-real-server)
- [Engineering decisions & the hard problems](#engineering-decisions--the-hard-problems)
- [What's real, the status table](#whats-real-the-status-table)
- [Tests](#tests)
  - [On virtax](#on-virtax)
- [Project layout](#project-layout)
- [Tech stack](#tech-stack)
- [What comes next](#what-comes-next)
- [License](#license)

---

## What is new

- **A breakpoint that stops only in a copy.** The live request goes on, and the copy stands at the same line with the debugger inside.
- **Several machines copied at one moment,** with the open connection between them going on in the copies. virtax captures one machine at a time; [`together.py`](pelquin/together.py), [`quiet.py`](pelquin/quiet.py) and [`rejoin.py`](pelquin/rejoin.py) add this from outside, and both machines keep running meanwhile.
- **Step back that takes the database back too,** because every step is a virtax point.

Everything in this repository was written from nothing in December 2026. It uses virtax, Python and the projects named in the [tech stack](#tech-stack).

---

## ▶ See it in one command

A small shop runs on virtax. Checkout fails for one customer, Mira. This sets a breakpoint that only she can trip:

```sh
pelquin debug $SHOP /srv/shop/app.py:18 --if "customer == 'mira'"
```

Real output from a real session on virtax, shortened, and with the command's name of today:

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

Her discount was stored as 15, and it should be 0.15. The database refuses the negative total. `try` ran each fix on her real data, in a copy of its own: one gives the right total, one fails again, one forgets her discount. You know which fix is right **before you have changed a line of code**, and the live shop kept selling the whole time.

The [terminal session in the video](demo/session.mp4), with the shop and its database on two machines, plays in your own terminal too:

```sh
python3 demo/play.py demo/session.cast
```

[Where each picture in the video comes from](demo/narration.txt).

---

## The problem Pelquin solves

A shop is live, and people are buying. For Mira, checkout fails. The code is fine on your computer, because the reason is not in the code. It sits in one row of the live data.

**Why the usual ways are slow:**

- **Logs** show what somebody thought of printing. The value you need is the one nobody printed.
- **Another log line** means another deploy, and then waiting until she tries again.
- **A test copy of the database** doesn't have her row, or not in the state it was in at that moment.
- **A normal debugger** would stop the live process, and every customer with it.

Pelquin stops at the moment itself. You are inside her order, with her values, her open database transaction and the whole call stack, and nobody is waiting for you.

---

## Why virtax?

Pelquin is built on what virtax can do with a running machine, and would not work without it:

- **A copy that can run on.** A virtax [point](https://docs.virtax.dev/concepts/points) holds the memory and disks of a running machine, so the copy goes on from the same instruction. An ordinary Linux [`fork`](https://man7.org/linux/man-pages/man2/fork.2.html) brings only one thread along, and no database.
- **A live system that goes on.** The capture holds the machine for a moment, and the machine runs on ([measured](docs/measured.md)).
- **A copy that can't do harm.** Copies are on a private virtax network, with the way out closed.
- **Many saved steps.** Points share the memory that did not change, so every single step can be one.
- **virtax as it is.** Pelquin uses its normal command line, `vx`. Nothing in virtax is changed.

---

## How Pelquin works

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

### 1 · The breakpoint goes into the running program

Python 3.14 lets a debugger [enter a running program](https://docs.python.org/3/library/sys.html#sys.remote_exec). Pelquin uses that to set one breakpoint, in every process of the server, without a restart. It can have a condition, such as one customer's name, and it fires once.

### 2 · A request reaches the line, and virtax captures the machine

Only that request's thread waits at the line. Pelquin asks virtax for a point: memory, disks and every running program at one instant. A first capture was already taken when the breakpoint was set, so that this one has little left to write.

### 3 · The live one goes on, the copy stays

After a capture, virtax's guest module writes in the kernel's log what this machine is now. The original reads that it was *resumed*, and lets the request go on. The copy reads that it was *carried*, and stays at the line. That is how one program, copied in the middle of a line, knows which of the two it is.

### 4 · You debug the copy

The debugger was copied along with everything else, so it is already there. You see values, change them, and step over, into and out. You can fake a call, so that `fake charge = 200` stands in for a payment service that the copy can't reach.

### 5 · Every step can be taken back

Each step is captured first. A step back starts a new machine from the capture before it, so the program **and the database** are as they were, even over an `INSERT` and its commit. Up to 48 steps are kept.

### 6 · Several fixes at once

`try` starts a copy for each change, runs the function to its end in each, and tells you how it ended. The copy you are in stays as it is.

---

## Two machines at one moment

Most apps have their database on another machine, and that is the hard part. virtax captures each machine at an instant of its own, and two such captures don't fit together: the shop could remember an answer that its database has not given yet.

```
keep shop, keep database         each keeps what it sends in its own kernel, and goes on working
capture shop, capture database   each is held only for its own capture, and sees in its kernel's log when that was
both send again                  once both were captured, which they tell each other directly
```

Nothing that one sends after its capture can reach the other before that one's. That is all two captures need to fit together, so the machines don't have to stand still for each other. The live packets only wait, and none is lost. If a machine can't do this, Pelquin pauses both and captures them while they stand still. That works too, but on GitHub's slow machines it takes longer.

A packet that was on its way is in neither copy. That is what a lost packet is, and TCP sends it again.

virtax gives every copy a new address, and drops what is sent from any other. So the old addresses come back on a small tunnel between the copies, and **the open database connection goes on inside it**. The test also captures the machines one after the other, without a pause, and shows that those copies do not fit.

**Result: 240 of 240 copies were right, in twelve full runs of 20 rounds with customers buying. None of the 184,000 live requests failed.** In 60 of these rounds the machines kept what they sent, as above, and in 180 they were paused.

---

## Architecture

```
  your computer                      virtax cluster
 ┌────────────────────────┐          ┌──────────────────────────────────────┐
 │                        │          │ LIVE   shop <----------> database    │
 │ terminal or VS Code    │          │        inside.py sets the breakpoint │
 │          │             │          │                  │                   │
 │ terminal.py, dap.py    │          │                  ▼                   │
 │          │             │── vx ───▶│        a point: memory and disks     │
 │ session.py             │          │                  │                   │
 │          │             │◀─ values │                  ▼                   │
 │ live.py, together.py   │          │ COPY   shop <- tunnel -> database    │
 │                        │          │        stands at the line, rejoin.py │
 │                        │          │        no way out to the internet    │
 └────────────────────────┘          └──────────────────────────────────────┘
```

### Component by component

| Component | What it does |
|---|---|
| [`inside.py`](pelquin/inside.py) | Runs in the program itself. Sets the breakpoint with `sys.monitoring`, holds the one request, and does the stepping in the copy |
| [`__main__.py`](pelquin/__main__.py) | Runs in the machine, next to the program. Finds all processes of the server and gets Pelquin into them |
| [`live.py`](pelquin/live.py) | Runs on your computer. Has virtax capture the machine and start the copy |
| [`together.py`](pelquin/together.py) | Captures several machines at one moment, and starts their copies |
| [`quiet.py`](pelquin/quiet.py), [`quiet.pl`](pelquin/quiet.pl) | Keep what a live machine sends, until all machines are captured. With Python or with Perl |
| [`rejoin.py`](pelquin/rejoin.py), [`rejoin.pl`](pelquin/rejoin.pl) | Give the copies their old addresses back, with Python or with Perl |
| [`session.py`](pelquin/session.py) | Steps, steps back and tries |
| [`terminal.py`](pelquin/terminal.py), [`dap.py`](pelquin/dap.py) | The terminal debugger, and the standard debugger protocol that VS Code speaks |

---

## Install

You need Python 3.9 or newer on your computer, and virtax's command line `vx`, pointed at your cluster with `VIRTAX_API` and `VIRTAX_API_KEY`. Pelquin has no other dependencies, and nothing is installed in the live machine.

```sh
pip install git+https://github.com/subheeksh5599/pelquin
```

The program you debug must run Python 3.14 in a virtax machine where commands run as root. The program itself may run as any user. This says whether all of that is there, and changes nothing:

```sh
pelquin check MACHINE
```

### Commands

```sh
pelquin debug MACHINE /path/in/the/machine/app.py:18 --if "customer == 'mira'"
pelquin debug MACHINE /path/in/the/machine/app.py:18 --with DATABASE_MACHINE
pelquin debug MACHINE --error --unexpected
```

| Command | What it does |
|---|---|
| `pelquin debug` | Everything above. `--pid` names the server's first process, 1 unless you say otherwise |
| `pelquin check MACHINE` | Says whether Pelquin can work there, and what is missing |
| `pelquin leave MACHINE` | Takes Pelquin out of a live machine. A session does that itself when it ends; this is for one that was killed |
| `pelquin clean` | Finds the copies and captures of a session that was killed, and asks before it removes them |

### In the copy

| You type | What happens |
|---|---|
| `n` · `s` · `o` · `c` | Step over, step into, step out, run to the end |
| `b` | Step back |
| `p EXPRESSION` | Work something out |
| `NAME = VALUE` | Change a value |
| `try NAME = VALUE ; NAME = VALUE` | Try each in a copy of its own |
| `fake FUNCTION = VALUE` | Calls of it give this value |
| `w` · `h` · `q` | Show the line again, help, quit and remove the copies |

### Stop on an error instead of a line

`--error` waits for the first new error and gives you a copy at the line that failed. `--unexpected` leaves out errors that the program names in an `except` itself.

---

## VS Code

```sh
python3 vscode/build.py
code --install-extension pelquin.vsix
```

Run these in a clone of this repository. Then copy [`vscode/launch.example.json`](vscode/launch.example.json) to `.vscode/launch.json` in your project, fill in the machine and where your files are in it, set a breakpoint, with a condition if you like, and press F5. The step buttons work, step back too. `fake charge = 200` works in the debug console.

---

## Run it locally

You need Docker and Python 3. This builds a small shop with a real PostgreSQL, runs the tests against it, gunicorn and uvicorn servers among them, and ends in `PASS` or `FAIL`:

```sh
tests/run.sh
```

To try the debugger by hand, start the shop and open a shell in it:

```sh
docker run -d --rm --cap-add SYS_PTRACE --name pelquin-dev pelquin-shop:dev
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

`SYS_PTRACE` lets one program enter another, which Linux does not allow in a container otherwise. There is no copy here, so `hold` stops the one shop there is. Say it within 10 seconds, or the request goes on. `docker stop pelquin-dev` ends it.

---

## Safety, enforced at the breakpoint

| What could go wrong | What Pelquin does | Test |
|---|---|---|
| Nothing captures the machine, and the request hangs | It goes on by itself after 10 seconds, or 4 in an async server | [`test_nobody_decides_and_the_request_goes_on`](tests/test_breakpoint.py) |
| Many requests reach the line at once | One stops, the others go on | [`test_only_one_of_many_requests_stops`](tests/test_breakpoint.py) |
| The condition is wrong or throws an error | No request is stopped | [`test_condition_that_is_false_or_broken_never_stops_a_request`](tests/test_breakpoint.py) |
| virtax refuses the capture | The live request goes on, you are told, and nothing is left behind | [`long_on_virtax.py`](tests/long_on_virtax.py) |
| The copy charges a card or emails a customer | It has no way out to the internet | [`on_virtax.py`](tests/on_virtax.py) |
| The editor crashes while a breakpoint is set | The breakpoint is taken back | [`test_an_editor_that_dies_takes_the_breakpoint_with_it`](tests/test_dap.py) |
| The server replaces a worker while you wait | The new one gets the breakpoint too | [`test_a_replaced_process_gets_the_breakpoint_too`](tests/test_servers.py) |
| Pelquin stays in the live server afterwards | It takes itself out: no thread, no file, no callback | [`test_leaving_leaves_nothing`](tests/test_servers.py) |
| A session is killed, and its copies stay | `pelquin clean` finds and removes them | [`servers_on_virtax.py`](tests/servers_on_virtax.py) |

### Before you use it on a real server

- **Live requests are held for a moment, never dropped.** They wait while virtax captures the machine, first when you set the breakpoint and again when it is hit. How long is under [Speed](#speed).
- **The request can't get stuck.** If nothing captures the machine, it goes on by itself after 10 seconds, or 4 in an async server.
- **A copy holds real customer data.** It has no way out to the internet, and Pelquin removes it when you leave. Give it the same care as the live system.
- **Start on a test system.** Pelquin has been tested on the shop and the servers in this repository, and is new to everybody else's.

[Every limit in detail](docs/limits.md).

---

## Engineering decisions & the hard problems

- **"Captured" is not "taken".** `vx machine capture` answers when the cluster has agreed on the capture, and a resume can overtake it. Pelquin waits for the frozen disk in the point before it lets both machines go on. Without that, two copies might not be from one moment.
- **Machines need not stand still to fit together.** Pausing both was right, but virtax looks at a paused machine again only after its capture is written down, which took up to half a second. Now each goes on right after its own capture, and only its packets wait. On the same computer that took the slowest request from 585 to 466 ms in the middle.
- **A queue on the network card loses packets.** The first version held the packets with Linux's `tc`. Linux drops what is sent in the moment such a queue is taken off, and a connection whose first packet is lost waits a whole second. The packet filter holds them now, and the spikes of one second are gone.
- **The slow capture comes first.** A machine's first capture writes all of its memory, later ones only what changed. So Pelquin takes the first one when the breakpoint is set, before anybody stands at the line.
- **A sleeping server doesn't let you in.** A program enters a debugger only between two lines of Python, and an idle server runs none. Pelquin wakes it with a signal that the program handles anyway, and never sends one that it doesn't.
- **A server is more than one process.** The breakpoint goes into all of them, and into those that start or are still loading while you wait. The first one hit wins, and it is taken back everywhere else.
- **An event loop is not a thread.** In an async server, one waiting request makes all others of that process wait. Pelquin sees that, warns you, and lets go after 4 seconds.
- **A pause must always end.** If Pelquin dies or takes too long while machines keep their packets or are paused, they go on without it. The packet filter's rules belong to the program that made them, so the kernel removes them even if that one is killed.
- **Nothing on the live disk.** Pelquin's files are in the machine's memory only, and are removed at the end.

---

## What's real, the status table

Every line ran on a real virtax cluster, made from nothing by [`ci/cluster.sh`](ci/cluster.sh).

| Capability | Status | Proof |
|---|---|---|
| **App and database copied at one moment**, with customers buying | **Real:** 240 of 240 copies right, 184,000 live requests, none failed | [`two_on_virtax.py`](tests/two_on_virtax.py) |
| **Breakpoint in a live server**, copy at the line, live database left alone | **Real** | [`on_virtax.py`](tests/on_virtax.py) |
| **Step back**, program and database together | **Real:** 48 of 48 in a row | [`limits_on_virtax.py`](tests/limits_on_virtax.py) |
| **Several fixes at once**, from the terminal | **Real** | [`terminal_on_virtax.py`](tests/terminal_on_virtax.py) |
| **The whole session across two machines:** try a fix, step back over the `INSERT`, finish the order | **Real** | [`terminal_two_on_virtax.py`](tests/terminal_two_on_virtax.py) |
| **VS Code**, a real window, step back among its buttons | **Real** | [`window_on_virtax.py`](tests/window_on_virtax.py) |
| **VS Code with two machines,** copied together with `"with"` | **Real** | [`two_window_on_virtax.py`](tests/two_window_on_virtax.py) |
| **Stop on error** | **Real** | [`back_on_virtax.py`](tests/back_on_virtax.py) |
| **Stop only at errors the program doesn't name,** with `--unexpected` | **Real** | [`unexpected_on_virtax.py`](tests/unexpected_on_virtax.py) |
| **gunicorn with three processes, and uvicorn**, under load | **Real:** nobody waited longer than 251 ms from the breakpoint on | [`servers_on_virtax.py`](tests/servers_on_virtax.py) |
| **11 minutes at the line**, then the order finished across both copies | **Real** | [`long_on_virtax.py`](tests/long_on_virtax.py) |
| **Inside an open Redis transaction**, on a machine without Python, with a faked payment | **Real** | [`limits_on_virtax.py`](tests/limits_on_virtax.py) |

All times, from every run, are in [what was measured](docs/measured.md).

---

## Tests

`tests/run.sh` runs these in Docker, on every push too:

| Suite | Tests | What it covers |
|---|---|---|
| [`test_breakpoint.py`](tests/test_breakpoint.py) | 11 | Stopping, stepping, changing, faking, and letting go |
| [`test_servers.py`](tests/test_servers.py) | 10 | gunicorn and uvicorn, several processes, not as root, and leaving |
| [`test_errors.py`](tests/test_errors.py) | 10 | Stop on error |
| [`test_dap.py`](tests/test_dap.py) | 8 | The editor's protocol, and editors that die |
| [`test_cli.py`](tests/test_cli.py) | 4 | The command, and packing the extension |
| **Total** | **43** | |

It also runs [a whole terminal session](tests/test_terminal.py), and [50 requests a second with a breakpoint every two seconds](tests/load.py).

### On virtax

They make their own machines and networks, and remove them at the end. Use a cluster made for trying things all the same:

```sh
python3 tests/servers_on_virtax.py
```

Or start the workflow [on virtax](.github/workflows/virtax.yml) by hand and name the files. It makes the cluster too. A test ends in `FAIL` when something is wrong, and the speed tests say `TOO SLOW` when all is right but a live request took half a second or more.

---

## Project layout

```
pelquin/
├── pelquin/                  # The debugger, see the components above
│   ├── cli.py                # The command `pelquin`
│   ├── inside.py             # Runs in the program: the breakpoint
│   ├── __main__.py           # Runs in the machine: finds the server's processes
│   ├── live.py               # Has virtax capture and copy
│   ├── together.py           # Several machines at one moment
│   ├── quiet.py, quiet.pl    # Keeps what a live machine sends, for a moment
│   ├── rejoin.py, rejoin.pl  # Old addresses for the copies
│   ├── session.py            # Steps, steps back, tries
│   ├── terminal.py           # The terminal debugger
│   └── dap.py                # The protocol that VS Code speaks
├── vscode/                   # The VS Code extension, and what packs it
├── shop/                     # The small shop with PostgreSQL that Mira buys from
├── tests/                    # test_*.py run in Docker, *_on_virtax.py on a cluster
├── ci/cluster.sh             # Makes a virtax cluster of one on a GitHub machine
├── demo/                     # The demo and its source, and the real session as a video and as text
├── docs/                     # What was measured, and every limit
└── Dockerfile                # The shop's machine
```

---

## Tech stack

- **Debugger:** Python, standard library only. `sys.monitoring` and `sys.remote_exec` in the live program
- **Copies:** virtax 0.1.28 points, private networks and disks, through `vx`
- **Editor:** VS Code, through the Debug Adapter Protocol
- **Tests:** Docker, PostgreSQL, Redis, gunicorn, uvicorn, and a real virtax cluster on GitHub Actions

---

## What comes next

- Times on a physical server, where virtax is at home.
- C, C++ and Rust through GDB, and then Node.js. Python 3.14 came first because a debugger can [enter a running Python program](https://docs.python.org/3/library/sys.html#sys.remote_exec) without a restart.

---

## License

[MIT](LICENSE). What changed from version to version is in the [changelog](CHANGELOG.md).
