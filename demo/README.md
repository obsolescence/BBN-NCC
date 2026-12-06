# Two deployment modes

The NCC runs in one of two shapes.  Both use the same two programs — the
NCC 52 simulator with the host interface through `work/conv/converter.py` —
and differ only in where the IMP 5 comes from.

## Mode A: the NCC as a host of a remote IMP 5

The NCC and the converter run on this machine; IMP 5 (the 3050 firmware)
runs somewhere else, e.g. inside an arpanet-zoo instance on a server.

On the NCC machine:

    python3 work/conv/converter.py --imp-bind 0.0.0.0:12005 \
                                   --imp-peer <remote>:<its host-interface port>
    cd work/run && ../../backup/open-simh/BIN/h316 pi-ncc.ini

On the remote machine, IMP 5's host interface (host 0) must point back at
this machine:

    set hi1 enabled
    set hi1 noconvert
    attach -u hi1 <local port>:<ncc machine address>:12005

`pi-ncc.ini` is unchanged: its own hi1 talks to the converter on
127.0.0.1:12007/12006 as always.  Open UDP 12005 on the NCC machine for the
remote IMP.

Timing across two machines is friendly because both sides pace themselves
with `SET THROTTLE 1000/1` (1 MIPS) against their own clocks: simulated time
is real time on both, so they stay in step within NTP.  A machine that cannot
sustain 1 MIPS falls behind in simulated time, and the NCC's timeouts will
notice — that is the signal that the host is too slow, not a configuration
error.

## Mode B: the whole September 1973 network on this machine

`demo/demo.py` reads `demo/arpanet-1973.json` (a copy of the September 1973
logical map from aap/arpanet-zoo, `networks/arpanet-1973.json`; 42 IMPs,
46 lines, 77 hosts — only the IMPs are run), writes one SIMH configuration
per IMP into `--logdir`, starts them, then the converter and NCC 52, and
optionally the panel:

    python3 demo/demo.py --list                 # what the topology holds
    python3 demo/demo.py                        # all 42 IMPs, NCC, converter
    python3 demo/demo.py --imps 12              # the 12 IMPs nearest IMP 5
    python3 demo/demo.py --panel                # and the virtual panel
    python3 demo/demo.py --no-ncc               # the network alone

`--imps N` takes the N IMPs *nearest IMP 5* (breadth first over the map), not
the first N by number: the first twelve IMPs form three unconnected pieces
with five lines between them, and IMP 5's piece is only {5, 9}, so such a set
reports two IMPs and nothing else.  Walking out from IMP 5 keeps the started
network in one piece - twelve IMPs give eleven lines.

Ports: IMP n's line k is UDP 14000 + (n-1)*8 + k-1 on 127.0.0.1, and the NCC
host interface uses the usual 12004/12005 pair.  IMP 5 gets host 0 (the NCC);
the other 76 hosts of the map are not run.  Line numbers are compacted within
the started set, because the IMP firmware numbers its modem interfaces 1..n
and the SIMH units have to match.

Every IMP runs at 1 MIPS (`SET THROTTLE 1000/1`), so the network keeps its
1973 pace for as long as the machine can carry it.  The launcher prints the
CPU the whole set costs every `--monitor` seconds, which is how the ceiling of
a given machine is measured: a machine that cannot keep up shows a load above
its core count, and the simulated time in the NCC's log falls behind the wall.

`Ctrl-C` or `demo.py --stop` stops everything that was started.

### A demo has to restart every time

Four things make a restart work, because a demo that comes up with dark lamps
is worse than a demo that refuses to start:

- Every child is started with `PR_SET_PDEATHSIG`: if the launcher is killed
  (a lost ssh, a closed terminal, `kill -9`), the simulators die with it
  instead of sitting on the ports.
- A lock file in `--logdir` refuses a second copy of the demo
  (`a demo is already running (pid N); use demo.py --stop first`).
- Before anything starts, every port the run needs (1025, 1026, the four
  host-interface ports and each modem port) is checked.  A leftover from an
  earlier run of this project is killed; a foreign program is reported by pid
  and command line and the start is abandoned.
- The NCC's printer listener is confirmed (`Listening on port 1026`) before
  the demo counts as started.  An NCC that cannot open 1026 keeps running and
  looks alive, but it never services its host interface, so IMP 5 never
  reports and the lamps stay dark.

Stopping goes clients first (panel, reader), then the NCC, the converter and
the IMPs, so the NCC's sockets close from the far end and no TIME_WAIT is
left on the server side.

### The printer port and `attach -u`

SIMH only sets `SO_REUSEADDR` on a listening socket when the attach command
carries the `-u` switch (`sim_master_sock` in `sim_sock.h` checks
`sim_switches & SWMASK('U')`).  The configs therefore say

    attach -u tty1 1026

Without it, a viewer killed a moment earlier leaves a connection in
TIME_WAIT on the server side, and the next NCC fails with `Address already in
use` — no printer, no lamps.  With it, the NCC can be restarted seconds after
the panel was killed.  (A live process on the port still wins; that is what
the preflight is for.)

The NCC also needs a tty1 line attached from the start: without a viewer its
program blocks on the first printer write.  `demo.py` always keeps a reader
connected and records the ARPANET log to `<logdir>/printer.log`.

## Which machine carries 42 IMPs?

Measured on a Pi Zero 2 (4× 1 GHz Cortex-A53, 415 MB): one IMP costs 19% of a
core at 1 MIPS, so 42 IMPs want about 8 cores — the 1973 map does not fit.  A
Pi 4 carries about 3 cores' worth of that, a Pi 5 about 1.5.  Until the H316
emulator is taught to idle (see the ncc-emulation skill), the Zero 2 is an
11-IMP machine: the 1972-73 backbone of the zoo's `network.json`.
