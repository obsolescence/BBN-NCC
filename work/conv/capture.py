#!/usr/bin/env python3
"""Capture H316 host-interface UDP packets (h316_udp.c format).

  magic (4) | sequence (4) | count (2) | count x uint16, all network order

Usage: capture.py <local-port> [count]
"""

import socket
import struct
import sys

MAGIC = 0x48333136


def main():
    port = int(sys.argv[1])
    want = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", port))
    s.settimeout(60)
    got = 0
    while got < want:
        data, addr = s.recvfrom(65535)
        magic, seq, count = struct.unpack("!IIH", data[:10])
        words = struct.unpack("!%dH" % count, data[10:10 + 2 * count])
        print(f"pkt {got}: from {addr} bytes={len(data)} magic={magic:08x} "
              f"seq={seq} count={count}")
        print("  flags=%06o  %s" % (words[0], " ".join("%06o" % w for w in words[1:17])))
        got += 1


if __name__ == "__main__":
    main()
