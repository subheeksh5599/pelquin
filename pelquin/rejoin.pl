# rejoin.py again, for machines that have no Python. Debian's own system has Perl, and with it the official PostgreSQL image.
#
#     perl rejoin.pl OLD_ADDRESS NEW_ADDRESS PEER_OLD=PEER_NEW...
use strict;
use warnings;
use Socket;

my ($ADD_TUNNEL, $CHANGE_TUNNEL, $SET_ADDRESS, $SET_PEER, $SET_FLAGS, $GET_FLAGS) = (0x89F1, 0x89F3, 0x8916, 0x8918, 0x8914, 0x8913);
my ($UP, $IPIP) = (0x1, 4);
my ($old, $new, @peers) = @ARGV;
socket(my $s, AF_INET, SOCK_DGRAM, 0) or die "socket: $!";

sub ask {
    my ($what, $request) = @_;
    ioctl($s, $what, $request) or die sprintf("ioctl %x: %s\n", $what, $!);
    return $request;
}

sub address { return pack("S S a4 x8", AF_INET, 0, inet_aton($_[0])) }

for my $i (0 .. $#peers) {
    my ($peer_old, $peer_new) = split /=/, $peers[$i];
    my $name = "pelquin$i";
    my $header = pack("C C n n n C C n a4 a4", 0x45, 0, 0, 0, 0x4000, 64, $IPIP, 0, inet_aton($new), inet_aton($peer_new));
    my $parm = pack("a16 i S S I I", $name, 0, 0, 0, 0, 0) . $header;
    if (-e "/sys/class/net/$name") {    # a copy of a copy has it, with that one's addresses
        ask($CHANGE_TUNNEL, pack("a16 P x16", $name, $parm));
        next;
    }
    ask($ADD_TUNNEL, pack("a16 P x16", "tunl0", $parm));
    ask($SET_ADDRESS, pack("a16 a16 x8", $name, address($old)));
    ask($SET_PEER, pack("a16 a16 x8", $name, address($peer_old)));
    my $flags = unpack("x16 S", ask($GET_FLAGS, pack("a16 x24", $name)));
    ask($SET_FLAGS, pack("a16 S x22", $name, $flags | $UP));
}
