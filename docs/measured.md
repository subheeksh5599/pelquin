# What was measured

The newest version is first, and [version 0.9.0](#version-090) and [what came before it](#before-version-09) follow. The goal is that no live request takes half a second. No live request failed in any run that came to its end.

## Version 0.9.1

31 December 2026 and 1 January 2027, virtax 0.1.28, on GitHub's machines for public repositories: 4 processors and 15 GB, shared by virtax, the live machines, the customers and the copies.

### Two machines: kept quiet, or paused

Before, both machines were paused while they were captured. Now each keeps what it sends for a moment and goes on working. To compare them, the rounds of one run took turns between the two ways, on the same computer. The shop is on one machine and its database on another, at 50 requests a second. Each way had 10 rounds in each run, and all copies were right.

| Run | Processor | Way | Rounds under half a second | Slowest live request of a round, middle | Worst |
|---|---|---|---|---|---|
| 52979462223 | Xeon 6975P-C | paused | 10 of 10 | 245 ms | 293 ms |
| | | **quiet** | **10 of 10** | 240 ms | 267 ms |
| 52981065566 | EPYC 9V74 | paused | 5 of 10 | 585 ms | 1078 ms |
| | | **quiet** | **9 of 10** | 466 ms | 672 ms |

The same code without the comparison, 20 rounds on the slowest processor so far:

| Run | Processor | Way | Rounds under half a second | Slowest live request of a round, middle | Worst |
|---|---|---|---|---|---|
| 53093327517 | Xeon Platinum 8370C | quiet | **0 of 20** | 533 ms | 610 ms |

So it helps on the EPYC 9V74, and makes no difference on the fast Xeon. On the slowest processor every round missed the goal, by up to 110 ms. The pause was not measured there. On the EPYC, the round that missed the goal had its slowest request 4 seconds after the breakpoint was hit, not at the capture.

Two earlier tries are not in the table, because their code was changed afterwards:

| Run | Processor | Paused | Quiet | What was wrong |
|---|---|---|---|---|
| 52971887726 | EPYC 7763 | 1 of 10 | **0 of 10**, up to 1036 ms | Each machine waited for word from outside before it sent again, which took a second |
| 52975617223 | EPYC 9V74 | 2 of 10 | 7 of 10, up to **1015 ms** | The packets waited in a queue on the card, and Linux dropped some when it was taken off |

What it costs: a packet that waited at the capture is not in the copy. TCP in the copy sends it again, and that can take some seconds longer than after a pause. In a small test on another computer, two copies talked again after 4.3 to 5.4 seconds, and after 1.3 to 2.0 with a pause.

### One machine

Run 53091894127, on a Xeon 6973P-C. That is another processor than in version 0.9.0 below, so the two can't be compared directly.

| Live system | Requests a second | Preparing | At the breakpoint |
|---|---|---|---|
| The shop, with PostgreSQL | 50 | **544**, 497, 516 ms | 438, 435, 444 ms |
| gunicorn, three processes | 20 | 492, **707** ms | 151, 169 ms |
| uvicorn, one event loop | 20 | 398 ms | 208 ms |
| 2 GB in use, the first capture, written after 12.8 s | 20 | **2011 ms** | |
| 2 GB in use, the second one, written after 0.1 s | 20 | | 47 ms |

The shop again in run 53093327517, on the Xeon Platinum 8370C: preparing **786**, 623, 612 ms, and at the breakpoint **567**, 471, 569 ms.

"Preparing" and "at the breakpoint" are explained below. Preparing missed the goal in six of nine rounds, and a big machine's first capture misses it by far.

### The runs

All ended in `PASS`, which means that everything was right. The speed is reported apart from that.

| Run | Processor | Files in [`tests/`](../tests) |
|---|---|---|
| 52964014826 | EPYC 9V45 | `unexpected_on_virtax.py`, `two_window_on_virtax.py`, `on_virtax.py`, `two_on_virtax.py`. Still with the pause: 13 of 20 rounds under half a second, up to 604 ms |
| 52971887726, 52975617223, 52979462223, 52981065566 | see above | `two_on_virtax.py compare` |
| 53093327517 | Xeon Platinum 8370C | `two_on_virtax.py`, `unexpected_on_virtax.py`, `two_window_on_virtax.py`, `on_virtax.py`. The released code |
| 53091894127 | Xeon 6973P-C | `servers_on_virtax.py`, `terminal_two_on_virtax.py`, `two_window_on_virtax.py`, `unexpected_on_virtax.py`, `on_virtax.py` |

## Version 0.9.0

31 December 2026, version 0.9, virtax 0.1.28, on GitHub's machines for private repositories: 2 processors (AMD EPYC 9V74, except for the two machines and the single steps, see there) and 7 GB, shared by virtax, the live machines, the customers and the copies. The customers were on a machine that was never captured. The goal is that no live request takes half a second. No live request failed.

## One machine

"Preparing" is the time from the start of a session until the breakpoint waits, with the first capture in it. "At the breakpoint" is everything after that. Slowest live request, each round:

| Live system | Requests a second | Preparing | At the breakpoint |
|---|---|---|---|
| The shop, with PostgreSQL | 50 | 473, 508, 544 ms | 487, **512**, 465 ms |
| gunicorn, three processes, first run | 20 | 824, **1724** ms | 249, 251 ms |
| gunicorn, second run | 20 | 807, **1536** ms | 234, 211 ms |
| uvicorn, one event loop, both runs | 20 | 360, 327 ms | 195, 241 ms |

So the goal was met in two of three rounds with the shop, and in all six with the small servers. Preparing is the slower part, up to 1.7 seconds with three processes. It happens before anybody stands at the breakpoint, but customers feel it all the same.

In the shop's test, the copy was ready 2.5 to 2.6 seconds after the request reached the line.

**An async server.** While virtax captured the machine, all requests of the event loop waited. The longest wait was 241 ms. On a program that nothing captures, they wait for 4 seconds, and then the request goes on by itself.

## A bigger machine

One machine with 3 GB, of which a program had filled 2 GB with random bytes, at 20 requests a second. Only captured, not copied, because there was no room for a copy:

| Capture | Written after | Slowest live request |
|---|---|---|
| The first | 22.9 s | **1015 ms** |
| The second, right after it | 0.3 s | 85 ms |

The second one is short because little had changed. A program that writes to much of its memory in between would make it longer; that was not measured. Nothing larger was tried.

## Steps

48 steps took 29 seconds, and taking all 48 back took 48 seconds.

24 single steps in another run, on an EPYC 9V45, took 0.70 seconds each in the middle (0.99 at most), and a step back 1.05 (1.29 at most).

## Two machines at one moment

The shop on one machine and its database on another, at 50 requests a second, 20 rounds, on an AMD EPYC 9V45. All 20 rounds were right, and none of the 16,000 live requests failed. But only 1 round of 20 met the goal:

| | |
|---|---|
| Slowest live request, all rounds | **1011 ms** |
| Rounds under half a second | 1 of 20 |
| From the first pause to the last machine going on | 542 ms in the middle, 807 at most |
| Until both copies were ready | 5.2 to 5.8 s |

## A long stop

After 11 minutes at the line, the order was finished across the copies of both machines, over the connection that was open at the capture. Longer stops were not tried.

## The runs behind this

All on 31 December 2026, each on a cluster made from nothing by [`ci/cluster.sh`](../ci/cluster.sh). All ended in `PASS`.

| Run | Processor | Files in [`tests/`](../tests) |
|---|---|---|
| 52952651521 | EPYC 9V74 | `servers_on_virtax.py`, `window_on_virtax.py`, `terminal_on_virtax.py`, `editor_on_virtax.py`, `on_virtax.py`, `limits_on_virtax.py` |
| 52954754987 | EPYC 9V45 | `terminal_two_on_virtax.py`, `back_on_virtax.py`, `two_on_virtax.py` |
| 52956713405 | EPYC 9V74 | `long_on_virtax.py` |

The run before them, 52951055203, ended in `FAIL` because of mistakes in the tests themselves. Its figures for gunicorn and uvicorn are the "first run" above.

## Before version 0.9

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
| The last code before 0.9 | Xeon 6973P-C | 1072 ms | 0 of 20 |

Two older versions took up to 2382 and 1419 ms. A run before those got three rounds right, with requests of up to 9.3 seconds, and then ran out of memory because the test left its copies behind.

virtax holds one machine for a small part of the time. The rest is the machine being slow just after: GitHub's machines are virtual machines themselves, and there virtax does not put a machine's memory back in reach after a capture, so each page costs a fault at its first use. virtax's source says it does put it back on a physical server. Pelquin has not been measured on one.

On one machine a step takes about 0.7 seconds, because the copy is captured first, and a step back about 1.1 seconds (24 of each, three runs). Trying three fixes took 4.6 and 8.3 seconds on one machine, and 10.2 on two. With the first capture taken beforehand, the copy was ready 2 to 3 seconds after the hit on one machine (up to 10 without it), and 4.5 to 6.4 on two.

