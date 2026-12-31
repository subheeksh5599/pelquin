# Changelog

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
