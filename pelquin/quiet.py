"""Runs inside a live machine: keeps everything it sends for a moment, while it is captured together with others.

    python quiet.py SECONDS

Two captures fit together when nothing sent after the one arrives before the other. So each machine keeps what it sends,
all of them are captured while they run, and then the packets go out. None is lost: a rule in the kernel's packet filter
hands them to a queue, and there they wait. The program goes on meanwhile, and what it receives still comes in.

A queue on the network card itself (`tc`) would do as well, but Linux drops what is sent in the moment when such a queue
is put on or taken off. If that is the first packet of a connection, it is sent again only after a whole second.

It is started early, says "ready PORT" and waits. The line "keep WORD ADDRESS:PORT..." begins it, with the addresses of the
others. It says "quiet" once the rule is in force, and "captured" when virtax's guest module says so in the
kernel's log. Then it sends WORD to the others, past the rule. A machine that was captured and has WORD from all others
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

TABLE = b"pelquin\0"
RULES, QUEUE = 10 << 8, 3 << 8  # the packet filter and its queue, from linux/netfilter/nfnetlink.h
NEW_TABLE, DELETE_TABLE, NEW_CHAIN, NEW_RULE = RULES, RULES + 2, RULES + 3, RULES + 6
CREATE, APPEND = 0x400, 0x800
OUTGOING_CARD, MARK = 5, 3  # what a rule can look at
ACCEPT, KEEP = 1, 3  # and what it can say
PAST = 0x70656C71  # the mark of our own packets, which are not kept
AT_MOST = 20000  # packets
SAID = re.compile(rb"virtax[^;]*: (resumed|carried) \d+:")
COPIED = "/sys/kernel/virtax/restored"


def attribute(kind, *data):
    data = b"".join(data)
    return struct.pack("=HH", len(data) + 4, kind) + data + bytes(-len(data) % 4)


def number(kind, value):
    return attribute(kind, struct.pack("!I", value))


def rule(says, look_at=None, value=0):
    """Expressions of one rule: if what it looks at has the value, it says that."""
    def one(name, *data):
        return attribute(1, attribute(1, name + b"\0"), attribute(2, *data))
    found = b""
    if look_at:
        found = one(b"meta", number(1, 1), number(2, look_at)) + one(b"cmp", number(1, 1), number(2, 0), attribute(3, attribute(1, struct.pack("=I", value))))
    if says == KEEP:  # queue 0, or past it if nobody listens there; virtax's kernel has this only in the form iptables uses
        does = one(b"target", attribute(1, b"NFQUEUE\0"), number(2, 3), attribute(3, struct.pack("=HHHxx", 0, 1, 1)))
    else:
        does = one(b"immediate", number(1, 0), attribute(2, attribute(2, number(1, says))))
    return attribute(1, TABLE), attribute(2, TABLE), attribute(4, found, does)


class Filter:
    """Keeps what leaves by the cards. The table belongs to this socket, so the kernel removes it if this program dies."""

    def __init__(self):
        self.rules, self.queue = (socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 12) for _ in range(2))
        self.rules.settimeout(1)
        self.queue.settimeout(1)
        self.queue.setsockopt(socket.SOL_SOCKET, 33, 32 << 20)  # SO_RCVBUFFORCE: the kernel notes each packet here, and nobody reads that
        self.count = 0

    def ask(self, s, *messages):
        """Sends messages (kind, flags, family, data) as one, and waits for the answer to the last."""
        out = b""
        for kind, flags, family, data in messages:
            self.count += 1
            body = struct.pack("!BBH", family, 0, 10 if kind in (16, 17) else 0) + data
            out += struct.pack("=IHHII", 16 + len(body), kind, 1 | flags, self.count, 0) + body
        last = self.count - (messages[-1][0] == 17)
        s.sendall(out)
        while True:
            data, at = s.recv(65536), 0
            while at < len(data):
                size, what, _, count = struct.unpack_from("=IHHI", data, at)
                if what == 2:
                    error = -struct.unpack_from("=i", data, at + 16)[0]
                    if error:
                        raise OSError(error, os.strerror(error))
                    if count == last:
                        return
                at += (size + 3) & ~3

    def change(self, *messages):
        """All of these changes to the rules at one moment, or none."""
        self.ask(self.rules, (16, 0, 0, b""), *((kind, flags | 4, 1, b"".join(data)) for kind, flags, data in messages), (17, 0, 0, b""))

    def keep(self, cards):
        self.ask(self.queue, (QUEUE + 2, 4, 0, attribute(1, struct.pack("!BBH", 1, 0, 0))))  # fails if a program here has this queue already
        self.ask(self.queue, (QUEUE + 2, 4, 0, attribute(2, struct.pack("!IB", 0, 1)) + number(3, AT_MOST) + number(4, 4) + number(5, 4)))  # big packets stay whole
        self.change((NEW_TABLE, CREATE, (attribute(1, TABLE), number(2, 2))),
                    (NEW_CHAIN, CREATE, (attribute(1, TABLE), attribute(3, TABLE), attribute(4, number(1, 4), number(2, 300)), attribute(7, b"filter\0"))),
                    (NEW_RULE, CREATE | APPEND, rule(ACCEPT, MARK, PAST)),
                    *((NEW_RULE, CREATE | APPEND, rule(KEEP, OUTGOING_CARD, card)) for card in cards))

    def release(self):
        """What waits goes out, in its order."""
        try:
            self.ask(self.queue, (QUEUE + 3, 4, 0, attribute(2, struct.pack("!II", ACCEPT, 0x7FFFFFFF))))
        except FileNotFoundError:
            pass  # nothing waits

    def let_go(self):
        self.change((NEW_RULE, CREATE, rule(ACCEPT)))  # a first rule, so nothing new is kept
        self.release()

    def drop(self):
        """Takes the rules away, and with them what still waits."""
        self.change((DELETE_TABLE, 0, (attribute(1, TABLE),)))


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
    for index, name in socket.if_nameindex():
        with open(f"/sys/class/net/{name}/type") as kind, open(f"/sys/class/net/{name}/flags") as flags:
            if kind.read().strip() == "1" and int(flags.read(), 16) & 1:
                yield index


class Watch:
    def __init__(self, seconds):
        self.seconds, self.born = seconds, generation()
        self.cards, self.filter, self.kept = list(cards()), Filter(), False
        self.log = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
        os.lseek(self.log, 0, os.SEEK_END)
        self.wire = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.wire.bind(("", 0))
        self.wire.setsockopt(socket.SOL_SOCKET, 36, PAST)  # SO_MARK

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
        self.filter.keep(self.cards)
        self.kept = True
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
        if generation() == self.born:
            if self.kept:
                self.filter.let_go()
            say("went on")
            time.sleep(0.5)  # the program has more to catch up with than we have
            if self.kept:
                self.filter.release()  # one may have been on its way into the queue
        if self.kept:
            self.filter.drop()  # a copy forgets what it had not sent yet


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
