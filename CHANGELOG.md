# Changelog

## 0.9.1, 1 January 2027

- Several live machines go on working while they are captured together. Each only keeps what it sends until all are captured. On one of GitHub's slower machines, 9 of 10 rounds stayed under half a second, and 5 of 10 with the pause from before. On the slowest one, none of 20 did.
- Pelquin enters the program before the first capture, not after it.
- `--unexpected`, and two machines in VS Code, were run on virtax.
- Found while testing: a queue on the network card loses packets when it is taken off, and some customers waited a second. The packet filter keeps them now.

## 0.9.0, 31 December 2026

The first version that can be installed.

- The command `pelquin`: `debug`, `check`, `leave` and `clean`.
- A breakpoint is set in every process of a server, and in those it starts later. Programs that do not run as root work.
- Async servers: a warning where one event loop serves all requests, and a shorter wait there.
- Nothing stays in the live machine after a session. Pelquin's files are in its memory only.
- The VS Code extension can be packed and installed, and was tried in a real window.
- The speed tests report "wrong" and "too slow" apart from each other.
- When `vx` is missing or does not answer, one plain line says so.
- Found while testing: a server process that was still starting when the breakpoint was set never got it. It does now.
- Found while testing: after `--error`, the first step ran to the end of the request when the program had never had an ordinary breakpoint. It stops at the next line now.
