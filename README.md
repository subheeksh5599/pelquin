<div align="center">

# PELQUIN

### Put a breakpoint in your live server. It stops in a copy, and the live one goes on.

[![tests](https://github.com/subheeksh5599/pelquin/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/subheeksh5599/pelquin/actions/workflows/tests.yml)
![runs on virtax](https://img.shields.io/badge/runs%20on-virtax-0B2821)
![Python 3.14](https://img.shields.io/badge/debugs-Python%203.14-3776AB)
![live requests failed: 0 of 88,000](https://img.shields.io/badge/live%20requests%20failed-0%20of%2088%2C000-2ecc71)
[![license MIT](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)

[![Watch the demo: the live shop goes on above, the copy stands at line 18 below](docs/video.png)](https://youtu.be/PgUL3hZKO50)

**[▶ Watch the demo, 1:54](https://youtu.be/PgUL3hZKO50)** · [The story](#mira-cant-check-out) · [How it works](#how-it-works) · [Proof](#what-has-been-proved) · [Install](#install)

</div>

Pelquin is a debugger for live systems. When a request reaches the line you chose, it copies the whole running system: the app, its database and the open connections between them. Your users go on. You get the copy, standing at that line, with a real debugger attached.

## Contents

- [Mira can't check out](#mira-cant-check-out)
- [What you can do in the copy](#what-you-can-do-in-the-copy)
- [How it works](#how-it-works)
- [Why it needs virtax](#why-it-needs-virtax)
- [What has been proved](#what-has-been-proved)
- [Install](#install)
- [Use it](#use-it)
- [Try it without virtax](#try-it-without-virtax)
- [Before you use it on a real server](#before-you-use-it-on-a-real-server)
- [Run the tests on virtax](#run-the-tests-on-virtax)
- [What comes next](#what-comes-next)
- [Other tools and earlier research](#other-tools-and-earlier-research)
- [License](#license)

## Mira can't check out

A shop is live, and people are buying. For one customer, Mira, checkout fails.

On your own computer you would stop the program at the line, look at every value and go on step by step. But the bug is not on your computer. It sits somewhere in the live data, and stopping the live shop would make every customer wait. So you read logs, add another log line, deploy, and hope she tries again.

**With Pelquin, you put the breakpoint in the live shop.** Only Mira can trip it, and nothing is restarted. She presses Buy. The shop is captured at that instant, and she gets the same answer as always. What opens in front of you is a copy, still inside her order:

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

Her discount was stored as 15, and it should be 0.15. The database refuses the negative total.

Now look at what `try` did. It ran three fixes at the same time, on her real data, each in a copy of its own. One gives the right total, one fails again, one forgets her discount. You know which fix is right before you have changed a line of code. And the live shop's database never heard of any of it.

This is a real session on virtax with the small shop in this repository, shortened, and with the command's name of today. A longer one, with the shop and its database on two machines, was recorded as it ran. Play it in your own terminal:

```sh
python3 demo/play.py demo/pelquin.cast
```

[Where each picture in the video comes from](demo/narration.txt).

## What you can do in the copy

| | |
|---|---|
| **Step, and step back** | Go back to any of the last 48 steps. The database goes back too, even over an `INSERT` and its commit |
| **Try fixes** | Several changes at once, each in a copy of its own, and how the function ends with each |
| **Stop on error** | The first time a new error is thrown, a copy waits at the line that failed |
| **Fake a call** | A copy can't charge a card. `fake charge = 200` lets the program go on as if the payment service had answered |
| **App and database together** | Two machines copied as they were at one moment, with the connection between them still open |
| **Use your own editor** | VS Code with its normal step buttons, step back too, or a terminal |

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
| A live system that hardly waits | A capture holds the machine still for a moment, and the machine runs on ([measured](docs/measured.md)) |
| A copy that can't affect the outside | Private networks between machines, with the way out closed |
| Many saved steps | Copies share unchanged memory |

## What has been proved

Every line here ran on a real virtax cluster, made from nothing by [`ci/cluster.sh`](ci/cluster.sh), and each has a test that you can run again.

| What | Result | Test |
|---|---|---|
| App and database copied at one moment, with customers buying | **120 of 120 copies right**, in six full runs of 20 rounds | [`two_on_virtax.py`](tests/two_on_virtax.py) |
| Live requests during those runs | **88,000, and none failed** | Same file |
| Steps back in a row, program and database together | **48 of 48** | [`limits_on_virtax.py`](tests/limits_on_virtax.py) |
| Stopped at the line for 11 minutes, then the order finished across both copies | Works | [`long_on_virtax.py`](tests/long_on_virtax.py) |
| The copy cannot reach the internet, and the live database is left alone | Works | [`on_virtax.py`](tests/on_virtax.py) |
| gunicorn with three processes, and uvicorn, under load | Works, and nobody waited longer than 251 ms from the breakpoint on | [`servers_on_virtax.py`](tests/servers_on_virtax.py) |
| Try a fix, step back over the `INSERT` and finish the order, across two machines | Works | [`terminal_two_on_virtax.py`](tests/terminal_two_on_virtax.py) |
| A real VS Code window, step back among its buttons | Works | [`window_on_virtax.py`](tests/window_on_virtax.py) |
| Stop on error | Works | [`back_on_virtax.py`](tests/back_on_virtax.py) |
| Copies inside an open Redis transaction, on a machine without Python | Works | [`limits_on_virtax.py`](tests/limits_on_virtax.py) |
| Pelquin leaves the live machine clean, and removes what a killed session left | Works | [`servers_on_virtax.py`](tests/servers_on_virtax.py) |
| virtax refuses a capture | The live request goes on, you are told, and nothing is left behind | [`long_on_virtax.py`](tests/long_on_virtax.py) |

All times, from every run, are in [what was measured](docs/measured.md).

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

Run these in a clone of this repository. Then copy [`vscode/launch.example.json`](vscode/launch.example.json) to `.vscode/launch.json` in your project, fill in the machine and where your files are in it, set a breakpoint, with a condition if you like, and press F5. The step buttons work, step back too. `fake charge = 200` works in the debug console.

## Try it without virtax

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

## Before you use it on a real server

- **Live requests are held for a moment, never dropped.** They wait while virtax captures the machine, first when you set the breakpoint and again when it is hit. In the six runs above, on GitHub's 2-processor machines, the longest wait was 2.4 seconds, and on the fastest of them 0.36. [All times](docs/measured.md).
- **The request can't get stuck.** If nothing captures the machine, it goes on by itself after 10 seconds, or 4 in an async server.
- **A copy holds real customer data.** It has no way out to the internet, and Pelquin removes it when you leave. Give it the same care as the live system.
- **Start on a test system.** Pelquin has been tested on the shop and the servers in this repository, and is new to everybody else's.

[Every limit in detail](docs/limits.md).

## Run the tests on virtax

They make their own machines and networks, and remove them at the end. Use a cluster made for trying things all the same:

```sh
python3 tests/servers_on_virtax.py
```

Or start the workflow [on virtax](.github/workflows/virtax.yml) by hand and name the files. It makes the cluster too. A test ends in `FAIL` when something is wrong, and the speed tests say `TOO SLOW` when all is right but a live request took half a second or more.

## What comes next

- Times on a physical server, where virtax is at home.
- C, C++ and Rust through GDB, and then Node.js. Python 3.14 came first because a debugger can [enter a running Python program](https://docs.python.org/3/library/sys.html#sys.remote_exec) without a restart.

## Other tools and earlier research

[Dynatrace Live Debugger](https://docs.dynatrace.com/docs/observe/application-observability/live-debugger) and similar tools show values from live code without stopping it. They fit when one value answers the question. Pelquin is for when you need to go on from the line and see what happens next.

The ideas behind it are older. [Halting a distributed program](https://minds.wisc.edu/items/7db9610b-c84a-426a-8bda-0855f78fd04a) in a consistent state was studied in 1988, and [stepping backwards with virtual machines](https://usenix.org/conference/2005-usenix-annual-technical-conference/debugging-operating-systems-time-traveling) in 2005.

## License

[MIT](LICENSE). What changed from version to version is in the [changelog](CHANGELOG.md).
