# Limits

What Pelquin needs, what it does to the live system, and what has not been tried.

- **Python 3.14 only,** in a machine where commands run as root. Older versions cannot be entered while they run.
- **Everything in the machine waits during a capture,** not only the request at the breakpoint.
- **An async server waits longer.** There, one event loop serves all requests of a process in turn, so while a request stands at the line, the others of that process wait too. Pelquin tells you when the line is such a one, and lets the request go on after 4 seconds if nothing has captured the machine, instead of 10.
- **The live machine's clock falls behind.** virtax sets a captured machine's clock back by the time it was held. Pelquin cannot change that. Where the time matters, let the machine set its clock from the network.
- **A process that sleeps is woken with a signal** that it handles anyway: `SIGCHLD`, or `SIGWINCH` in a server's workers. Without that, an idle server may not notice the breakpoint for many seconds. A signal that the program does not handle is never sent.
- **It has not been used on anybody's real service yet,** only on the shop and the small servers in these tests, with one virtax worker.
- **Only what runs on virtax is copied.** A database hosted elsewhere is not.
- **The copy holds real customer data.** It needs the same care as the live system. Pelquin removes copies when you leave. If it is killed with `kill -9` or your computer goes off, `pelquin clean` finds and removes them.
- **A copy reaches nothing outside.** `fake` stands in for one function at a time, and gives the same answer to every call.
- **The live system is slow for a moment.** The request at the breakpoint waits for the capture, and others are slow too, already when the breakpoint is set: up to 0.8 seconds here with small machines, and 2 with a big one. Older versions took up to 2.4 ([measured](measured.md)). If nothing captures the machine, the request goes on by itself after 10 seconds, or 4 in an async server.
- **Stop on error** stops at handled errors too, unless you say `--unexpected`. That reads the `except` lines around the error, and doesn't count `except Exception`. An error raised in a library shows at the program's own line where it came out, and changing a value there does not try that line again. Each session stops at one error, and the next session may stop at the same one again.
- **Copies need room.** Each takes memory beside the live machine. When there is none, Pelquin says so, and the live request goes on.
- **A big machine takes longer.** 2 GB in use is the most that was tried. Its first capture took 13 and 23 seconds to write, while the machine ran on, and live requests took up to 2 seconds.
- **With several machines,** the others need root and Python or Perl. PostgreSQL and Redis were tried, on two machines, never more. What a machine sends waits for a moment while they are captured. If a program there already uses queue 0 of the packet filter, Pelquin pauses the machines instead, which takes longer. In the copies it can take some seconds until an open connection goes on. 11 minutes is the longest stop tried.
- **At most 48 steps back are kept,** because virtax stacks at most 64 layers of memory.
- **One breakpoint works at a time.** Values show for the innermost function, as text, and a new value is a Python expression such as `Decimal('0.15')`. The session ends when the request ends in the copy.
- **Speed.** The goal is that no live request takes half a second. On GitHub's small machines that is not reached reliably. [All times](measured.md).
