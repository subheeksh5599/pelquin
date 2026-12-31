"""Runs inside a live machine: keeps everything it sends for a moment, while it is captured together with others.

    python quiet.py SECONDS

Two captures fit together when nothing sent after the one arrives before the other. So each machine keeps what it sends,
all of them are captured while they run, and then the packets go out. None is lost: the kernel's own queue `tbf` holds
them, with a rate so low that nothing leaves. The program goes on meanwhile, and what it receives still comes in.

It is started early, says "ready PORT" and waits. The line "keep WORD ADDRESS:PORT..." begins it, with the addresses of the
others. It says "quiet" once a packet is seen waiting in the queue, and "captured" when virtax's guest module says so in the
kernel's log. Then it sends WORD to the others, past the queue. A machine that was captured and has WORD from all others
sends again and says "went on". The line "go on" does that too, and so does the end of its input. After SECONDS it says
"late" and does it in any case, in a session of its own, so that it outlives a command that is ended.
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
ROOT, OURS = 0xFFFFFFFF, 0x70650000   # the card's own queue, and the one put there: `prio`, with two lanes
KEPT, PAST, SLOW = OURS + 1, OURS + 2, 0x70660000  # the lane everything takes, the one for WORD, and the `tbf` in the first
PRIORITY = 12  # SO_PRIORITY
CREATE, CHANGE, DUMP = 0x500, 0x100, 0x300
SAID = re.compile(rb"virtax[^;]*: (resumed|carried) \d+:")
COPIED = "/sys/kernel/virtax/restored"


def attribute(kind, data):
    return struct.pack("=HH", len(data) + 4, kind) + data + bytes(-len(data) % 4)


def ask(kind, flags, index, body=b"", handle=OURS, parent=ROOT):
    """One request to the kernel, and the messages it answers with."""
    message = struct.pack("=BxxxiIII", 0, index, handle, parent, 0) + body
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


def queue(index, at_parent=ROOT):
    """A queue of the card: its handle, 0 when nobody chose one, and how many packets wait in it."""
    for m in ask(GET, DUMP, index):
        _, card, handle, parent, _ = struct.unpack_from("=BxxxiIII", m)
        if card != index or parent != at_parent:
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
        ask(NEW, CREATE, self.index, attribute(1, b"prio\0") + attribute(2, struct.pack("=i", 2) + bytes(16)))
        ask(NEW, CREATE, self.index, limit(6, self.most), SLOW, KEPT)
        for _ in range(20):  # a first few packets may pass, so use that up, until one is seen to wait
            self.nudge(self.most - 200)
            if queue(self.index, KEPT)[1]:
                return
        raise OSError("the card does not keep its packets")

    def let_go(self):
        ask(NEW, CHANGE, self.index, limit(1 << 30, 1 << 20), SLOW, KEPT)
        self.nudge(46)

    def clear(self):
        """Gives the card its old queue back, once ours is empty: what waits in a queue is lost when it is removed."""
        end = time.monotonic() + 2
        while queue(self.index, KEPT)[1] and time.monotonic() < end:
            self.nudge(46)
            time.sleep(0.01)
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


class Watch:
    def __init__(self, seconds):
        self.seconds, self.born = seconds, generation()
        self.cards, self.kept = [Card(n) for n in cards()], []
        self.log = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
        os.lseek(self.log, 0, os.SEEK_END)
        self.wire = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.wire.bind(("", 0))
        self.wire.setsockopt(socket.SOL_SOCKET, PRIORITY, PAST)

    def heard(self):
        """What virtax said last in the kernel's log, if it said anything new."""
        found = None
        while True:
            try:
                found = SAID.search(os.read(self.log, 8192)) or found
            except BlockingIOError:
                return found and found[1]
            except BrokenPipeError:  # lines were lost; the next read goes on after them
                pass

    def asked(self):
        """Waits for the word to begin."""
        say(f"ready {self.wire.getsockname()[1]}")
        while True:
            ready = select.select([0, self.log], [], [])[0]
            if self.log in ready:
                self.heard()  # an earlier capture, or this is a copy now
                if generation() != self.born:
                    return None
            if 0 in ready:
                words = os.read(0, 4096).decode().split()
                return words[1:] if words[:1] == ["keep"] else None

    def keep(self, word, others):
        end, waiting, captured = time.monotonic() + self.seconds, {one.split(":")[0] for one in others}, False
        for card in self.cards:
            if queue(card.index)[0] not in (0, OURS):
                return say(f"no: {card.name} has a queue of its own")
            self.kept.append(card)
            card.keep()
        self.heard()
        say("quiet")
        while waiting or not captured:
            left = end - time.monotonic()
            if left <= 0:
                return say("late")
            ready = select.select([0, self.log, self.wire], [], [], left)[0]
            if self.log in ready and self.heard():
                if generation() != self.born:
                    return
                captured = True
                for one in others * 2:  # one may be lost on its way, and then "go on" ends it
                    address, port = one.split(":")
                    self.wire.sendto(word.encode(), (address, int(port)))
                say("captured")
            if self.wire in ready:
                said, (address, _) = self.wire.recvfrom(64)
                if said == word.encode():
                    waiting.discard(address)
            if 0 in ready:
                return

    def end(self):
        copy = generation() != self.born
        for step in (Card.drop,) if copy else (Card.let_go, Card.clear):  # a copy forgets what it had not sent yet
            for card in self.kept:
                try:
                    step(card)
                except OSError:
                    pass
            if step is Card.let_go:
                say("went on")
                time.sleep(0.5)  # the program has more to catch up with than we have


def main(seconds):
    watch = Watch(seconds)
    words = watch.asked()
    if words:
        os.nice(-20)  # what follows is little work, and everybody waits for it
        try:
            watch.keep(words[0], words[1:])
        except OSError as error:
            say(f"no: {error}")
        finally:
            watch.end()


if __name__ == "__main__":
    child = os.fork()
    if child:
        os.waitpid(child, 0)
    else:
        os.setsid()
        main(float(sys.argv[1]))
