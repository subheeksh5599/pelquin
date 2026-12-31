# quiet.py again, for machines that have no Python.
#
#     perl quiet.pl SECONDS
use strict;
use warnings;
use Errno;
use POSIX ();

my $TABLE = "pelquin\0";
my ($RULES, $QUEUE) = (10 << 8, 3 << 8);
my ($NEW_TABLE, $DELETE_TABLE, $NEW_CHAIN, $NEW_RULE) = ($RULES, $RULES + 2, $RULES + 3, $RULES + 6);
my ($CREATE, $APPEND) = (0x400, 0x800);
my ($OUTGOING_CARD, $MARK, $ACCEPT, $KEEP, $PAST, $AT_MOST) = (5, 3, 1, 3, 0x70656C71, 20000);
my ($AF_INET, $AF_NETLINK, $SOCK_DGRAM, $SOCK_RAW, $SOL_SOCKET) = (2, 16, 2, 3, 1);
$SIG{PIPE} = "IGNORE";

sub slurp {
    open(my $f, "<", $_[0]) or return undef;
    my $text = <$f>;
    chomp $text if defined $text;
    return $text;
}

sub now { return (split / /, slurp("/proc/uptime"))[0] }    # in steps of 10 ms; Debian's smallest Perl has no better clock

sub attribute {
    my ($kind, @data) = @_;
    my $data = join "", @data;
    return pack("S S", length($data) + 4, $kind) . $data . "\0" x (-length($data) % 4);
}

sub number { return attribute($_[0], pack("N", $_[1])) }

sub one { my ($name, @data) = @_; return attribute(1, attribute(1, "$name\0"), attribute(2, @data)) }

sub rule {
    my ($says, $look_at, $value) = @_;
    my $found = "";
    $found = one("meta", number(1, 1), number(2, $look_at)) . one("cmp", number(1, 1), number(2, 0), attribute(3, attribute(1, pack("L", $value)))) if $look_at;
    my $does = $says == $KEEP
        ? one("target", attribute(1, "NFQUEUE\0"), number(2, 3), attribute(3, pack("S S S x2", 0, 1, 1)))
        : one("immediate", number(1, 0), attribute(2, attribute(2, number(1, $says))));
    return join "", attribute(1, $TABLE), attribute(2, $TABLE), attribute(4, $found, $does);
}

my ($rules, $queue);
my $count = 0;

sub ask {
    my ($s, @messages) = @_;
    my $out = "";
    for (@messages) {
        my ($kind, $flags, $family, $data) = @$_;
        my $body = pack("C C n", $family, 0, $kind == 16 || $kind == 17 ? 10 : 0) . $data;
        $out .= pack("L S S L L", 16 + length($body), $kind, 1 | $flags, ++$count, 0) . $body;
    }
    my $last = $count - ($messages[-1][0] == 17 ? 1 : 0);
    send($s, $out, 0, pack("S S L L", $AF_NETLINK, 0, 0, 0)) or die "netlink: $!\n";
    while (1) {
        my $ready = "";
        vec($ready, fileno($s), 1) = 1;
        select($ready, undef, undef, 1) or die "the kernel does not answer\n";
        defined(recv($s, my $data, 65536, 0)) or die "netlink: $!\n";
        for (my $at = 0; $at < length($data);) {
            my ($size, $what, undef, $number) = unpack("L S S L", substr($data, $at));
            if ($what == 2) {
                my $error = -unpack("l", substr($data, $at + 16));
                if ($error) { $! = $error; die "$!\n" }
                return if $number == $last;
            }
            $at += ($size + 3) & ~3;
        }
    }
}

sub change { ask($rules, [16, 0, 0, ""], (map { [$_->[0], $_->[1] | 4, 1, $_->[2]] } @_), [17, 0, 0, ""]) }

sub keep {
    ask($queue, [$QUEUE + 2, 4, 0, attribute(1, pack("C C n", 1, 0, 0))]);
    ask($queue, [$QUEUE + 2, 4, 0, attribute(2, pack("N C", 0, 1)) . number(3, $AT_MOST) . number(4, 4) . number(5, 4)]);
    change([$NEW_TABLE, $CREATE, attribute(1, $TABLE) . number(2, 2)],
        [$NEW_CHAIN, $CREATE, attribute(1, $TABLE) . attribute(3, $TABLE) . attribute(4, number(1, 4), number(2, 300)) . attribute(7, "filter\0")],
        [$NEW_RULE, $CREATE | $APPEND, rule($ACCEPT, $MARK, $PAST)],
        map { [$NEW_RULE, $CREATE | $APPEND, rule($KEEP, $OUTGOING_CARD, $_)] } @_);
}

sub release {
    eval { ask($queue, [$QUEUE + 3, 4, 0, attribute(2, pack("N N", $ACCEPT, 0x7FFFFFFF))]); 1 } or $!{ENOENT} or die $@;
}

sub let_go {
    change([$NEW_RULE, $CREATE, rule($ACCEPT)]);
    release();
}

sub drop { change([$DELETE_TABLE, 0, attribute(1, $TABLE)]) }

sub say_it { syswrite(STDOUT, "$_[0]\n") }

sub generation { return slurp("/sys/kernel/virtax/restored") // "" }

my ($log, $wire, $born, $kept, @cards);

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
    keep(@cards);
    $kept = 1;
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
@cards = map { slurp("$_/ifindex") } grep { (slurp("$_/type") // 0) == 1 and hex(slurp("$_/flags")) & 1 } glob("/sys/class/net/*");
sysopen($log, "/dev/kmsg", 04000) or die "the kernel's log: $!\n";    # read only, and never wait for it
sysseek($log, 0, 2);
socket($wire, $AF_INET, $SOCK_DGRAM, 0) or die "a socket: $!\n";
bind($wire, pack("S n x12", $AF_INET, 0)) or die "a port: $!\n";
setsockopt($wire, $SOL_SOCKET, 36, pack("L", $PAST)) or die "a mark: $!\n";
socket($_, $AF_NETLINK, $SOCK_RAW, 12) or die "netlink: $!\n" for $rules, $queue;
setsockopt($queue, $SOL_SOCKET, 33, pack("l", 32 << 20));
my @words = asked() or exit;
POSIX::nice(-20);
eval { keep_quiet($ARGV[0], @words); 1 } or do { chomp(my $why = $@); say_it("no: $why") };
if (generation() eq $born) {
    eval { let_go() } if $kept;
    say_it("went on");
    select(undef, undef, undef, 0.5);
    eval { release() } if $kept;
}
eval { drop() } if $kept;
