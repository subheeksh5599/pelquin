# quiet.py again, for machines that have no Python.
#
#     perl quiet.pl SECONDS
use strict;
use warnings;
use Errno;
use POSIX ();

my ($NEW, $DELETE, $GET) = (36, 37, 38);
my ($ROOT, $OURS) = (0xFFFFFFFF, 0x70650000);
my ($KEPT, $PAST, $SLOW) = ($OURS + 1, $OURS + 2, 0x70660000);
my ($CREATE, $CHANGE, $DUMP) = (0x500, 0x100, 0x300);
my ($AF_INET, $AF_PACKET, $AF_NETLINK, $SOCK_DGRAM, $SOCK_RAW) = (2, 17, 16, 2, 3);
my ($SOL_SOCKET, $PRIORITY) = (1, 12);
$SIG{PIPE} = "IGNORE";

sub slurp {
    open(my $f, "<", $_[0]) or return undef;
    my $text = <$f>;
    chomp $text if defined $text;
    return $text;
}

sub now { return (split / /, slurp("/proc/uptime"))[0] }    # in steps of 10 ms; Debian's smallest Perl has no better clock

sub attribute {
    my ($kind, $data) = @_;
    return pack("S S", length($data) + 4, $kind) . $data . "\0" x (-length($data) % 4);
}

sub ask {
    my ($kind, $flags, $index, $body, $handle, $parent) = @_;
    my $message = pack("C x3 l L L L", 0, $index, $handle // $OURS, $parent // $ROOT, 0) . ($body // "");
    socket(my $s, $AF_NETLINK, $SOCK_RAW, 0) or die "netlink: $!\n";
    send($s, pack("L S S L L", 16 + length($message), $kind, 5 | $flags, 1, 0) . $message, 0, pack("S S L L", $AF_NETLINK, 0, 0, 0))
        or die "netlink: $!\n";
    my @found;
    while (1) {
        my $ready = "";
        vec($ready, fileno($s), 1) = 1;
        select($ready, undef, undef, 1) or die "the kernel does not answer\n";
        defined(recv($s, my $data, 65536, 0)) or die "netlink: $!\n";
        for (my $at = 0; $at < length($data);) {
            my ($size, $what) = unpack("L S", substr($data, $at));
            if ($what == 2) {
                my $error = -unpack("l", substr($data, $at + 16));
                if ($error) { $! = $error; die "$!\n" }
                return @found;
            }
            return @found if $what == 3;
            push @found, substr($data, $at + 16, $size - 16);
            $at += ($size + 3) & ~3;
        }
    }
}

sub queue {
    my ($index, $at_parent) = @_;
    for my $m (ask($GET, $DUMP, $index)) {
        my (undef, $card, $handle, $parent) = unpack("C x3 l L L", $m);
        next if $card != $index or $parent != ($at_parent // $ROOT);
        my $waiting = 0;
        for (my $at = 20; $at + 4 <= length($m);) {
            my ($size, $what) = unpack("S S", substr($m, $at));
            $waiting = unpack("L", substr($m, $at + 4 + 28)) if $what == 3 and $size >= 36;
            my $next = ($size + 3) & ~3;
            $at += $next > 4 ? $next : 4;
        }
        return ($handle, $waiting);
    }
    return (0, 0);
}

sub limit {
    my ($rate, $burst) = @_;
    my $settings = pack("C C S s S L x12 L L L", 0, 1, 0, -1, 0, $rate, 64 << 20, 0, 0);
    return attribute(1, "tbf\0") . attribute(2, attribute(1, $settings) . attribute(6, pack("L", $burst)));
}

sub nudge {
    my ($card, $size) = @_;
    send($card->{wire}, $card->{own} x 2 . "\x88\xb5" . "\0" x $size, 0, pack("S n l S C C a8", $AF_PACKET, 0x88b5, $card->{index}, 0, 0, 6, $card->{own}));
}

sub card {
    my ($name) = @_;
    my $at = "/sys/class/net/$name";
    socket(my $wire, $AF_PACKET, $SOCK_RAW, 0) or die "a raw socket: $!\n";
    return {name => $name, index => slurp("$at/ifindex"), most => slurp("$at/mtu") + 100, wire => $wire, own => pack("H*", slurp("$at/address") =~ tr/://dr)};
}

sub keep {
    my ($card) = @_;
    ask($NEW, $CREATE, $card->{index}, attribute(1, "prio\0") . attribute(2, pack("l x16", 2)));
    ask($NEW, $CREATE, $card->{index}, limit(6, $card->{most}), $SLOW, $KEPT);
    for (1 .. 20) {
        nudge($card, $card->{most} - 200);
        return if (queue($card->{index}, $KEPT))[1];
    }
    die "the card does not keep its packets\n";
}

sub drop { ask($DELETE, 0, $_[0]{index}) }

sub let_go {
    my ($card) = @_;
    ask($NEW, $CHANGE, $card->{index}, limit(1 << 30, 1 << 20), $SLOW, $KEPT);
    nudge($card, 46);
}

sub clear {
    my ($card) = @_;
    my $end = now() + 2;
    while ((queue($card->{index}, $KEPT))[1] and now() < $end) {
        nudge($card, 46);
        select(undef, undef, undef, 0.01);
    }
    drop($card);
}

sub say_it { syswrite(STDOUT, "$_[0]\n") }

sub generation { return slurp("/sys/kernel/virtax/restored") // "" }

my ($log, $wire, $born, @cards, @kept);

sub heard {
    my $found = 0;
    while (1) {
        if (defined sysread($log, my $line, 8192)) { $found = 1 if $line =~ /virtax[^;]*: (?:resumed|carried) \d+:/ }
        elsif (!$!{EPIPE}) { return $found }
    }
}

sub ready {
    my ($left, @from) = @_;
    my $bits = "";
    vec($bits, $_, 1) = 1 for @from;
    select($bits, undef, undef, $left);
    return map { vec($bits, $_, 1) } @from;
}

sub asked {
    my $port = (unpack("S n", getsockname($wire)))[1];
    say_it("ready $port");
    while (1) {
        my ($told, $logged) = ready(undef, 0, fileno($log));
        if ($logged) {
            heard();
            return if generation() ne $born;
        }
        if ($told) {
            sysread(STDIN, my $line, 4096) or return;
            my ($what, @words) = split " ", $line;
            return $what eq "keep" ? @words : ();
        }
    }
}

sub keep_quiet {
    my ($seconds, $word, @others) = @_;
    my ($end, $captured) = (now() + $seconds, 0);
    my %waiting = map { (split /:/)[0] => 1 } @others;
    for my $card (@cards) {
        my ($handle) = queue($card->{index});
        return say_it("no: $card->{name} has a queue of its own") if $handle and $handle != $OURS;
        push @kept, $card;
        keep($card);
    }
    heard();
    say_it("quiet");
    while (%waiting or !$captured) {
        my $left = $end - now();
        return say_it("late") if $left <= 0;
        my ($told, $logged, $came) = ready($left, 0, fileno($log), fileno($wire));
        if ($logged and heard()) {
            return if generation() ne $born;
            $captured = 1;
            for my $one (@others, @others) {
                my ($address, $port) = split /:/, $one;
                send($wire, $word, 0, pack("S n C4 x8", $AF_INET, $port, split(/\./, $address)));
            }
            say_it("captured");
        }
        if ($came and my $from = recv($wire, my $said, 64, 0)) {
            delete $waiting{join ".", (unpack("S n C4", $from))[2 .. 5]} if $said eq $word;
        }
        return if $told;
    }
}

my $child = fork();
if ($child) { waitpid($child, 0); exit }
POSIX::setsid();
$born = generation();
@cards = map { card(s{.*/}{}r) } grep { (slurp("$_/type") // 0) == 1 and hex(slurp("$_/flags")) & 1 } glob("/sys/class/net/*");
sysopen($log, "/dev/kmsg", 04000) or die "the kernel's log: $!\n";    # read only, and never wait for it
sysseek($log, 0, 2);
socket($wire, $AF_INET, $SOCK_DGRAM, 0) or die "a socket: $!\n";
bind($wire, pack("S n x12", $AF_INET, 0)) or die "a port: $!\n";
setsockopt($wire, $SOL_SOCKET, $PRIORITY, pack("L", $PAST)) or die "a priority: $!\n";
my @words = asked() or exit;
POSIX::nice(-20);
eval { keep_quiet($ARGV[0], @words); 1 } or do { chomp(my $why = $@); say_it("no: $why") };
if (generation() ne $born) {
    eval { drop($_) } for @kept;
}
else {
    eval { let_go($_) } for @kept;
    say_it("went on");
    select(undef, undef, undef, 0.5);
    eval { clear($_) } for @kept;
}
