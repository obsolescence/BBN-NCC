#!/usr/bin/env python3
"""NCC converter: IMP 3050 reports (301/302/303) to the 1971 NCC report.

Topology (all on 127.0.0.1):

    IMP 5 hi1   12004 --> 12005  (this program, imp side)
    this program 12007 --> 12006  (NCC side)
    NCC hi1     12006 --> 12007

Both simulators attach with SET HIn NOCONVERT, so the wire carries the 1971
short-leader format.  The hi device strips the leading flags word before it
delivers a message to memory.  There is no separate interface-header word:
BTRBEG (0o17300) is the link word supplied by the NCC and the first delivered
word lands at 0o17301, which is BTRP's BHEAD.  So the wire packet is 56 words:

    [0] flags (FINAL|READY), stripped by the receiver
    [1] leader 1: FORIMP | host 3 | source IMP   (BHEAD, buffer word 1)
    [2] leader 2: ignored by NCC 52              (buffer word 2)
    [3] code 0o101                               (BCODE, buffer word 3)
    [4..54] the 1971 report body, 51 words
    [55] checksum, so that buffer words 3..55 sum to zero

The 3050 sends three message types to host 0:

    0o301  trouble report (TRBL, 0o22057 in the 3050 listing).  Event driven:
           SWCH fires it only when RSFNCC (0o3560) or HLTLOC (0o746) is
           non-zero, when the host test status changes, or on a serious
           malfunction (HLTNCC: 200 retransmissions, then kill the line).
           It is NOT sent for a modem line going up or down, and it is rare.
    0o302  statistics: per-line throughput pairs and host throughputs, every
           TRBF = 0o4000 RTC ticks (about 84 s of IMP time).
    0o303  periodic status/hello, sent alongside the 302 every cycle.  Its
           word 4 is the SWS anomaly word (the same bits the 301 carries as
           its anomaly field): host-up bits, MEM PROTECT, SS1-SS4, statistics
           and trace switches.  Later words include the IMP type (0o3050) and
           the HOST34 configurator word (177774); the exact offsets are not
           fully decoded, so only the SWS word is used here.

The 1971 NCC's 101 report has the anomaly word at body offset 0.  We take it
from the 301 when one has been seen, otherwise from the 303's SWS word, which
arrives every cycle.  Everything else (free buffers, S+F, REAS, host test,
NOP counts, version) only exists in the 301 and stays zero until one is seen.

Evidence for the 303 SWS field: raising H316 sense switch 3 on IMP 5 from the
SCP (`deposit cpu ss3 1') changed the 303's word 4 from 0o101 to 0o103,
exactly the SS3 bit from the 3050's SWS table.

Usage: converter.py [--no-translate] [--quiet] [--verbose]
                    [--imp-bind H:P] [--imp-peer H:P]
                    [--ncc-bind H:P] [--ncc-peer H:P]

The defaults are the single-machine rig drawn above.  For mode A (the NCC on
this machine, IMP 5 on another) move the IMP side: --imp-bind 0.0.0.0:12005
--imp-peer <remote>:<its port>, and attach the remote IMP's hi1 to
<this machine>:12005.
"""

import select
import socket
import struct
import sys
import time

MAGIC = 0x48333136
PFLG_FINAL = 0o1
PFLG_READY = 0o2

# Endpoints.  The defaults are the single-machine rig; each can be moved with
# a command-line option, which is what the two deployment modes need:
#
#   demo (mode B): all local, the defaults.
#   remote (mode A): the IMP 5 runs elsewhere, so --imp-peer points at that
#   machine and --imp-bind listens on a reachable address; the remote IMP's
#   hi1 then attaches to <this host>:<imp-bind port>.
IMP_BIND = ("127.0.0.1", 12005)   # where the IMP side listens
IMP_PEER = ("127.0.0.1", 12004)   # where we send to the IMP
NCC_BIND = ("127.0.0.1", 12007)   # where the NCC side listens
NCC_PEER = ("127.0.0.1", 12006)   # where we send to the NCC

REPORT_301 = 0o301
REPORT_302 = 0o302
REPORT_303 = 0o303
REPORT_101 = 0o101

# SWS anomaly bits (3050 listing, "BITS IN SWS"), for the documentation above.
# 100000 HOST 0 UP   40000 HOST 1 UP   20000 HOST 2 UP   10000 HOST 3 UP
#   4000 VDH UP        2000 M.GENERATOR 1000 STATISTICS    400 SNAPSHOT
#    200 TRACE          100 MEM PROTECT OFF
#     20 OVERRIDE        10 SS 1 ON        4 SS 2 ON        2 SS 3 ON
#      1 SS 4 ON


def decode(data):
    if len(data) < 10:
        return None
    magic, seq, count = struct.unpack("!IIH", data[:10])
    if magic != MAGIC or len(data) != 10 + 2 * count:
        return None
    return seq, list(struct.unpack("!%dH" % count, data[10:]))


def encode(seq, words):
    return (struct.pack("!IIH", MAGIC, seq, len(words)) +
            struct.pack("!%dH" % len(words), *words))


class Peer:
    def __init__(self, name, bind, dest):
        self.name = name
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(bind)
        self.sock.setblocking(False)
        self.dest = dest
        self.txseq = 0

    def send(self, words):
        self.sock.sendto(encode(self.txseq, words), self.dest)
        self.txseq += 1


def build_101(w301, w302, w303, src_imp):
    """Build the 1971 101 report the NCC expects (56 wire words).

    The NCC's report body (its buffer words 4..54) is laid out as:

        0     anomaly word
        1-4   free buffers, S+F, REAS, version
        5-8   host under test, host NOPs sent/received, line error total
        9-18  per line: error/neighbour word, throughput word  (5 lines)
        19-50 host throughput tables (4 hosts x 8 words)

    Sources, in order of preference:

      * 301 (trouble, rare): anomaly, free, S+F, REAS, version, host test,
        NOP counts, line error/neighbour words.
      * 303 (status, every cycle): only its word 4, the SWS anomaly word, is
        understood.  It is used when no 301 has been seen, so the NCC's
        anomaly field is live rather than zero.
      * 302 (statistics, every cycle): per-line throughput pairs at words
        4+2i/5+2i, and the host throughput tables at words 14+10h.

    The 302's per-line pair is (throughput, neighbour IMP); the neighbour is
    written into the error/neighbour word so the NCC's "CONNECTED TO IMP n"
    prints the real neighbour.  The exact 1971 packing of that word is still
    not verified against a real 1971 301 (which the 3050 no longer sends for
    line events), so treat the neighbour display as provisional.
    """
    body = [0] * 51                        # NCC buffer words 4..54
    if w301:
        body[0] = w301[4]                  # anomaly
        body[1] = w301[9]                  # free buffers
        body[2] = w301[11]                 # S+F
        body[3] = w301[10]                 # REAS
        body[4] = w301[13]                 # version
        body[5] = w301[16]                 # host under test
        body[6] = w301[17]                 # host NOPs sent
        body[7] = w301[18]                 # host NOPs received
        body[8] = sum(w301[20 + 3 * i] for i in range(5)) & 0o177777
        lines = [w301[21 + 3 * i] for i in range(5)]
    else:
        # No 301 (it is event driven and rare): take the anomaly word from
        # the 303's SWS field.  0o101/0o103 seen in practice = HOST 0 UP plus
        # MEM PROTECT OFF plus whatever sense switches are set.
        body[0] = (w303[4] if w303 else 0) & 0o177777
        if w302:
            # (throughput, neighbour) per line; keep the neighbour.
            lines = [w302[5 + 2 * i] for i in range(5)]
        else:
            lines = [0] * 5

    if w302:
        thru = [w302[4 + 2 * i] for i in range(5)]
        hosts = [w302[14 + 10 * h: 14 + 10 * h + 8] for h in range(4)]
    else:
        thru = [0] * 5
        hosts = [[0] * 8 for _ in range(4)]

    for i in range(5):                     # NCC 13..22: error/neighbor, thru
        body[9 + 2 * i] = lines[i]
        body[10 + 2 * i] = thru[i]
    for h in range(4):                     # NCC 23..54
        body[19 + 8 * h: 19 + 8 * h + 8] = hosts[h]

    r = [PFLG_FINAL | PFLG_READY,
         0o40000 | 0o300 | (src_imp & 0o77), 0,
         REPORT_101] + body
    r.append((-sum(r[3:55])) & 0o177777)   # NCC buffer words 3..55 sum to zero
    return r


def endpoint(spec):
    """'host:port' (or ':port' for all interfaces) to a (host, port) tuple."""
    host, _, port = spec.rpartition(":")
    return (host or "127.0.0.1", int(port))


def main():
    translate = "--no-translate" not in sys.argv
    quiet = "--quiet" in sys.argv
    verbose = "--verbose" in sys.argv
    options = {"--imp-bind": IMP_BIND, "--imp-peer": IMP_PEER,
               "--ncc-bind": NCC_BIND, "--ncc-peer": NCC_PEER}
    args = list(sys.argv[1:])
    i = 0
    while i < len(args):
        a = args[i]
        for name in options:
            if a == name and i + 1 < len(args):
                options[name] = endpoint(args[i + 1]); i += 1; break
            if a.startswith(name + "="):
                options[name] = endpoint(a.split("=", 1)[1]); break
        i += 1

    imp = Peer("imp", options["--imp-bind"], options["--imp-peer"])
    ncc = Peer("ncc", options["--ncc-bind"], options["--ncc-peer"])

    last = {}
    pending = {}
    state = {"n301": 0, "n302": 0, "n303": 0, "n101": 0, "fwd": 0}

    def log(msg):
        if not quiet:
            print("%s %s" % (time.strftime("%H:%M:%S"), msg), flush=True)

    def emit():
        w301 = last.get("301")
        w302 = pending.pop("302", None)
        w303 = last.get("303")
        src = (w301 or w302 or [0, 0])[1] if (w301 or w302) else 0
        src = src & 0o77
        rep = build_101(w301, w302, w303, src)
        ncc.send(rep)
        state["n101"] += 1
        log("  -> 101 to NCC (imp %d, anomaly %06o, free %06o, %s%s)"
            % (src, rep[4], rep[5],
               "301" if w301 else ("303" if w303 else "--"),
               "+302" if w302 else ""))

    log("converter up: imp %s:%d<-%s:%d, ncc %s:%d<-%s:%d, translate=%s"
        % (options["--imp-peer"][0], options["--imp-peer"][1],
           options["--imp-bind"][0], options["--imp-bind"][1],
           options["--ncc-peer"][0], options["--ncc-peer"][1],
           options["--ncc-bind"][0], options["--ncc-bind"][1], translate))

    try:
        while True:
            r, _, _ = select.select([imp.sock, ncc.sock], [], [], 1.0)
            for sock in r:
                data, addr = sock.recvfrom(65535)
                got = decode(data)
                if got is None:
                    log("bad packet from %s" % (addr,))
                    continue
                _, words = got

                if sock is imp.sock:          # IMP -> NCC
                    code = words[3] if len(words) > 3 else 0
                    if verbose:
                        log("  <- IMP len=%d flags=%o code=%o %s"
                            % (len(words), words[0], code,
                               " ".join("%06o" % (w & 0o177777)
                                        for w in words[1:17])))
                    if translate and code in (REPORT_301, REPORT_302,
                                              REPORT_303):
                        if code == REPORT_301:
                            last["301"] = words
                            state["n301"] += 1
                            emit()
                        elif code == REPORT_302:
                            pending["302"] = words
                            state["n302"] += 1
                            emit()
                        else:
                            # 303: periodic status, sent with the 302 each
                            # cycle.  Cache its SWS word; do not emit again or
                            # every cycle would produce two 101 reports.
                            last["303"] = words
                            state["n303"] += 1
                        continue
                    ncc.send(words)            # NOPs, ready bit, anything else
                    state["fwd"] += 1
                else:                          # NCC -> IMP
                    imp.send(words)            # ready bit and NOPs
                    state["fwd"] += 1
    except KeyboardInterrupt:
        pass
    finally:
        log("done: 301=%d 302=%d 303=%d 101=%d forwarded=%d"
            % (state["n301"], state["n302"], state["n303"],
               state["n101"], state["fwd"]))


if __name__ == "__main__":
    main()
