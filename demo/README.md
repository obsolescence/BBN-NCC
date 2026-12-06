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
    python3 demo/demo.py --imps 12              # only the first 12, to measure
    python3 demo/demo.py --panel                # and the virtual panel
    python3 demo/demo.py --no-ncc               # the network alone

Ports: IMP n's line k is UDP 14000 + (n-1)*8 + k-1 on 127.0.0.1, and the NCC
host interface uses the usual 12004/12005 pair.  IMP 5 gets host 0 (the NCC);
the other 76 hosts of the map are not run.

Every IMP runs at 1 MIPS (`SET THROTTLE 1000/1`), so the network keeps its
1973 pace for as long as the machine can carry it.  The launcher prints the
CPU the whole set costs every `--monitor` seconds, which is how the ceiling of
a given machine is measured: a machine that cannot keep up shows a load above
its core count, and the simulated time in the NCC's log falls behind the wall.

`Ctrl-C` stops everything that was started.

## Which machine carries 42 IMPs?

Measured on a Pi Zero 2 (4× 1 GHz Cortex-A53, 415 MB): one IMP costs 19% of a
core at 1 MIPS, so 42 IMPs want about 8 cores — the 1973 map does not fit.  A
Pi 4 carries about 3 cores' worth of that, a Pi 5 about 1.5.  Until the H316
emulator is taught to idle (see the ncc-emulation skill), the Zero 2 is an
11-IMP machine: the 1972-73 backbone of the zoo's `network.json`.
