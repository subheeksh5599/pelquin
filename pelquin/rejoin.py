"""Runs inside a copied machine: gives it its old address back, for talking to the other copies only.

    python rejoin.py OLD_ADDRESS NEW_ADDRESS PEER_OLD=PEER_NEW...

virtax gives a copy a new address and drops every packet that is sent from another one, so the old address cannot go
back on the network card. It goes on an IP-in-IP tunnel instead, one for each other copy. A connection that was open at
the capture goes on: its packets still say the old addresses, and travel inside packets that say the new ones. The guest's
kernel does this by itself once the tunnel is there. Needs root and nothing but Python; rejoin.pl does the same with Perl.
"""
import ctypes
import fcntl
import socket
import struct
import sys

ADD_TUNNEL, CHANGE_TUNNEL, SET_ADDRESS, SET_PEER, SET_FLAGS, GET_FLAGS = 0x89F1, 0x89F3, 0x8916, 0x8918, 0x8914, 0x8913
UP, IPIP = 0x1, 4


def address(text):
    return struct.pack("=HH4s8x", socket.AF_INET, 0, socket.inet_aton(text))


def join(old, new, peers):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        for i, (peer_old, peer_new) in enumerate(peers):
            name = f"pelquin{i}".encode()
            header = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 0, 0, 0x4000, 64, IPIP, 0, socket.inet_aton(new), socket.inet_aton(peer_new))
            parm = bytearray(struct.pack("=16siHHII", name, 0, 0, 0, 0, 0) + header)
            where = (ctypes.c_char * len(parm)).from_buffer(parm)
            if name.decode() in (n for _, n in socket.if_nameindex()):  # a copy of a copy has it, with that one's addresses
                fcntl.ioctl(s, CHANGE_TUNNEL, struct.pack("16sP16x", name, ctypes.addressof(where)))
                continue
            fcntl.ioctl(s, ADD_TUNNEL, struct.pack("16sP16x", b"tunl0", ctypes.addressof(where)))
            fcntl.ioctl(s, SET_ADDRESS, struct.pack("16s16s8x", name, address(old)))
            fcntl.ioctl(s, SET_PEER, struct.pack("16s16s8x", name, address(peer_old)))
            flags = struct.unpack_from("H", fcntl.ioctl(s, GET_FLAGS, struct.pack("16s24x", name)), 16)[0]
            fcntl.ioctl(s, SET_FLAGS, struct.pack("16sH22x", name, flags | UP))


if __name__ == "__main__":
    join(sys.argv[1], sys.argv[2], [pair.split("=") for pair in sys.argv[3:]])
