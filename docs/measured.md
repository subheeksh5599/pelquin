# What was measured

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

