# quiet.py again, for machines that have no Python.
#
#     perl quiet.pl SECONDS
use strict;
use warnings;
use POSIX ();

my ($NEW, $DELETE, $GET) = (36, 37, 38);
my ($ROOT, $OURS) = (0xFFFFFFFF, 0x70650000);
my ($CREATE, $CHANGE, $DUMP) = (0x500, 0x100, 0x300);
my ($AF_PACKET, $AF_NETLINK, $SOCK_RAW) = (17, 16, 3);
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
    my ($kind, $flags, $index, $body) = @_;
    my $message = pack("C x3 l L L L", 0, $index, $OURS, $ROOT, 0) . ($body // "");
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
    my ($index) = @_;
    for my $m (ask($GET, $DUMP, $index)) {
        my (undef, $card, $handle, $parent) = unpack("C x3 l L L", $m);
        next if $card != $index or $parent != $ROOT;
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
    ask($NEW, $CREATE, $card->{index}, limit(6, $card->{most}));
    for (1 .. 20) {
        nudge($card, $card->{most} - 200);
        return if (queue($card->{index}))[1];
    }
    die "the card does not keep its packets\n";
}

sub drop { ask($DELETE, 0, $_[0]{index}) }

sub let_go {
    my ($card) = @_;
    ask($NEW, $CHANGE, $card->{index}, limit(1 << 30, 1 << 20));
    my $end = now() + 1;
    while (1) {
        nudge($card, 46);
        last if !(queue($card->{index}))[1] or now() > $end;
        select(undef, undef, undef, 0.001);
    }
    drop($card);
}

sub say_it { syswrite(STDOUT, "$_[0]\n") }

sub generation { return slurp("/sys/kernel/virtax/restored") // "" }

sub watch {
    my ($seconds, $born, $kept) = @_;
    my $end = now() + $seconds;
    sysopen(my $log, "/dev/kmsg", 04000) or die "the kernel's log: $!\n";    # read only, and never wait for it
    sysseek($log, 0, 2);
    my @names = grep { (slurp("$_/type") // 0) == 1 and hex(slurp("$_/flags")) & 1 } glob("/sys/class/net/*");
    for my $card (map { card(s{.*/}{}r) } @names) {
        my ($handle) = queue($card->{index});
        return say_it("no: $card->{name} has a queue of its own") if $handle and $handle != $OURS;
        push @$kept, $card;
        keep($card);
    }
    say_it("quiet");
    my $listening = 1;
    while (1) {
        my $left = $end - now();
        return say_it("late") if $left <= 0;
        my $ready = "";
        vec($ready, 0, 1) = 1;
        vec($ready, fileno($log), 1) = 1 if $listening;
        select($ready, undef, undef, $left);
        if ($listening and vec($ready, fileno($log), 1)) {
            next unless defined sysread($log, my $line, 8192);
            if ($line =~ /virtax[^;]*: (resumed|carried) \d+:/) {
                say_it("captured") if $1 eq "resumed";
                $listening = 0;
            }
        }
        elsif (vec($ready, 0, 1)) { return }
        return if generation() ne $born;
    }
}

my $child = fork();
if ($child) { waitpid($child, 0); exit }
POSIX::setsid();
my ($born, @kept) = (generation());
eval { watch($ARGV[0], $born, \@kept); 1 } or do { chomp(my $why = $@); say_it("no: $why") };
for my $card (@kept) {
    eval { generation() eq $born ? let_go($card) : drop($card) };
}
say_it("went on");
