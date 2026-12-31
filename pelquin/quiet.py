"""Runs inside a live machine: keeps everything it sends for a moment, while it is captured together with others.

    python quiet.py SECONDS

Two captures fit together when nothing sent after the one arrives before the other. So each machine keeps what it sends,
all of them are captured while they run, and then the packets go out. None is lost: the kernel's own queue `tbf` holds
them, with a rate so low that nothing leaves. The program goes on meanwhile, and what it receives still comes in.

It says "quiet" once a packet is seen waiting in the queue, "captured" when virtax's guest module says so in the kernel's
log, and "went on" at the end. It ends when it is told to, when nobody is left who could tell it, or after SECONDS, and
then it says "late" first. It does that in a session of its own, so that it outlives a command that is ended.
Needs root and nothing but Python; quiet.pl does the same with Perl.
"""
import os
import re
import select
import socket
import struct
import sys
import time

NEW, DELETE, GET = 36, 37, 38  # requests about queues, from linux/rtnetlink.h
ROOT, OURS = 0xFFFFFFFF, 0x70650000
CREATE, CHANGE, DUMP = 0x500, 0x100, 0x300
SAID = re.compile(rb"virtax[^;]*: (resumed|carried) \d+:")
COPIED = "/sys/kernel/virtax/restored"


def attribute(kind, data):
    return struct.pack("=HH", len(data) + 4, kind) + data + bytes(-len(data) % 4)


def ask(kind, flags, index, body=b""):
    """One request to the kernel, and the messages it answers with."""
    message = struct.pack("=BxxxiIII", 0, index, OURS, ROOT, 0) + body
    found = []
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 0) as s:
        s.settimeout(1)
        s.sendall(struct.pack("=IHHII", 16 + len(message), kind, 5 | flags, 1, 0) + message)
        while True:
            data, at = s.recv(65536), 0
            while at < len(data):
                size, what = struct.unpack_from("=IH", data, at)
                if what == 2:  # an error, or 0 for done
                    error = -struct.unpack_from("=i", data, at + 16)[0]
                    if error:
                        raise OSError(error, os.strerror(error))
                    return found
                if what == 3:
                    return found
                found.append(data[at + 16:at + size])
                at += (size + 3) & ~3


def queue(index):
    """The card's own queue: its handle, 0 when nobody chose one, and how many packets wait in it."""
    for m in ask(GET, DUMP, index):
        _, card, handle, parent, _ = struct.unpack_from("=BxxxiIII", m)
        if card != index or parent != ROOT:
            continue
        at, waiting = 20, 0
        while at + 4 <= len(m):
            size, what = struct.unpack_from("=HH", m, at)
            if what == 3 and size >= 36:
                waiting = struct.unpack_from("=I", m, at + 4 + 28)[0]
            at += max((size + 3) & ~3, 4)
        return handle, waiting
    return 0, 0


def limit(rate, burst):
    """tbf's settings: bytes a second, and how many may go at once."""
    settings = struct.pack("=BBHhHI", 0, 1, 0, -1, 0, rate) + bytes(12) + struct.pack("=III", 64 << 20, 0, 0)
    return attribute(1, b"tbf\0") + attribute(2, attribute(1, settings) + attribute(6, struct.pack("=I", burst)))


class Card:
    def __init__(self, name):
        self.name, self.index = name, socket.if_nametoindex(name)
        with open(f"/sys/class/net/{name}/mtu") as f:
            self.most = int(f.read()) + 100
        self.wire = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
        self.wire.bind((name, 0))
        with open(f"/sys/class/net/{name}/address") as f:
            self.own = bytes.fromhex(f.read().strip().replace(":", ""))

    def nudge(self, size):
        """A packet to itself, of a kind that nobody listens to. The kernel looks at its queue when one is sent."""
        try:
            self.wire.send(self.own * 2 + b"\x88\xb5" + bytes(size))
        except OSError:
            pass

    def keep(self):
        ask(NEW, CREATE, self.index, limit(6, self.most))
        for _ in range(20):  # a first few packets may pass, so use that up, until one is seen to wait
            self.nudge(self.most - 200)
            if queue(self.index)[1]:
                return
        raise OSError("the card does not keep its packets")

    def let_go(self):
        ask(NEW, CHANGE, self.index, limit(1 << 30, 1 << 20))
        end = time.monotonic() + 1
        while True:
            self.nudge(46)
            if not queue(self.index)[1] or time.monotonic() > end:
                break
            time.sleep(0.001)
        self.drop()

    def drop(self):
        ask(DELETE, 0, self.index)


def say(word):
    try:
        os.write(1, word.encode() + b"\n")
    except OSError:
        pass  # nobody is there any more


def generation():
    try:
        with open(COPIED) as f:
            return f.read()
    except OSError:
        return None


def cards():
    """Every card that is up. Not the tunnels between copies: what they carry leaves by a card too."""
    for name in sorted(n for _, n in socket.if_nameindex()):
        with open(f"/sys/class/net/{name}/type") as kind, open(f"/sys/class/net/{name}/flags") as flags:
            if kind.read().strip() == "1" and int(flags.read(), 16) & 1:
                yield name


def main(seconds):
    end, born = time.monotonic() + seconds, generation()
    log = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
    os.lseek(log, 0, os.SEEK_END)
    kept, heard = [], [0, log]
    try:
        for card in [Card(n) for n in cards()]:
            if queue(card.index)[0] not in (0, OURS):
                return say(f"no: {card.name} has a queue of its own")
            kept.append(card)
            card.keep()
        say("quiet")
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return say("late")
            ready = select.select(heard, [], [], left)[0]
            if log in ready:
                try:
                    said = SAID.search(os.read(log, 8192))
                except BrokenPipeError:  # lines were lost; the next read goes on after them
                    continue
                if said and said[1] == b"resumed":
                    say("captured")
                if said:
                    heard = [0]
            elif 0 in ready:
                return
            if generation() != born:
                return
    except OSError as error:
        say(f"no: {error}")
    finally:
        for card in kept:
            try:
                card.let_go() if generation() == born else card.drop()  # a copy forgets what it had not sent yet
            except OSError:
                pass
        say("went on")


if __name__ == "__main__":
    child = os.fork()
    if child:
        os.waitpid(child, 0)
    else:
        os.setsid()
        main(float(sys.argv[1]))
