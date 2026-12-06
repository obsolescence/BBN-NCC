# BBN-NCC — ARPANET node 0, the Network Control Center IMP

The surviving BBN NCC 52 software (5 November 1971) running on a simulated
Honeywell 316, with a UDP converter that lets it talk to simulated 3050 IMPs
the way the real node 0 talked to the network.

This is a work in progress.  The design record, with everything learned so
far, is in `first-plan.md` — read that first.

## Status

Working:

- The NCC 52 image (4,037 words) is extracted from the OCR'd listing and boots.
- The emulated TTY1 printer prints the real 1971 header:
  `0100    5  1971   ARPA NETWORK LOG        PAGE   1`
  and the NCC TIMEOUT RESUMED banner, then report pages.
- The front-panel device: 32 lamps, alarm, switch word, `EXAMINE NCC ...`.
- The console DDT works through the simulated TTY.
- The converter translates the 3050 IMP reports into the 1971 101 report the
  NCC accepts: IMPs 5, 6 and 12 come UP, hosts and periodic reports are
  processed, and the anomaly word tracks the IMPs' real SWS status.

Known limitations (details in `first-plan.md` sections 13-14):

- The 1971 per-line word packing is not solved: the modem fields still print
  `CONNECTED TO IMP 0` even though the 302 carries the neighbour numbers.
- `SET THROTTLE` used to stall the NCC in its INIT loop in this simulator
  build, because the RTC rescheduled itself through SIMH's calibrated clock
  and the throttle broke that.  The RTC is now instruction-driven instead
  (`RTC_INSTRUCTION_DRIVEN` at the top of `h316_rtc.c`, on by default; set it
  to 0 and rebuild for the old behaviour).  With it on, `SET THROTTLE 15%`
  boots in two seconds and the NCC prints; see `first-plan.md` section 15.
- The 3050 sends no 301 for a modem line going up or down.  Line state comes
  from the 302, and the 303 status message supplies the anomaly word.

## Layout

    first-plan.md            the design record and current status
    BBN_NCC_surviving_software_and_documentation.md
    imp/                     IMP 3050 firmware and generic config (from the
                             arpanet-zoo project) used by the neighbour IMPs
    image/                   extract_ncc52.py, the extracted ncc52.simh and
                             its coverage report
    conv/                    converter.py (3050 reports -> 1971 101) and
                             capture.py (UDP packet capture)
    run/                     SIMH configuration files:
                               ncc.ini          the NCC, tty1 to a file
                               ncc-telnet.ini   the NCC, tty1 on port 1026
                               imp5-ncc.ini     IMP 5, host line to the
                                                converter, two modem lines
                               imp6-ncc.ini     neighbours on those lines
                               imp12-ncc.ini
    sim/                     our simulator changes: h316_ncc.c (the NCC panel
                             and TTY1 device) and ncc-h316.patch
    backup/open-simh/        fallback snapshot of the full patched Open SIMH
                             tree, in case upstream or the patch sources
                             change (see backup/README.md)
    backup/arpanet-zoo-patches/
                             copies of the three arpanet-zoo H316 patches
                             needed for the build, in case that repository
                             disappears

The BBN documents used to reconstruct this (the NCC listing, TIR-90, BBN 1822)
are not included in this repository.

## Building the simulator

The NCC devices are in `sim/h316_ncc.c` plus a small patch to the H316
simulator.  The base is Open SIMH with the arpanet-zoo H316 patches:

    git clone https://github.com/open-simh/simh
    cd simh
    patch -p1 < .../arpanet-zoo/patches/h316-udp.patch
    patch -p1 < .../arpanet-zoo/patches/h316-eom.patch
    patch -p1 < .../arpanet-zoo/patches/h316-status.patch
    patch -p1 < BBN-NCC/sim/ncc-h316.patch
    patch -p1 < BBN-NCC/sim/h316-rtc.patch
    cp BBN-NCC/sim/h316_ncc.c H316/
    make h316

The resulting binary is `BIN/h316`.  Both new devices (NCC and TTY1) are
disabled by default, so a stock H316 configuration is unaffected.

If the upstream tree or the patches are no longer available in the form used
here, build from the fallback snapshot instead.  It already carries the three
zoo patches, the NCC devices and the RTC fix, so nothing needs applying:

    cd backup/open-simh
    make h316

## Running

Start the converter first, then the NCC, then the IMPs:

    cd run
    python3 ../conv/converter.py &
    /path/to/BIN/h316 ncc.ini &
    /path/to/BIN/h316 imp5-ncc.ini &
    /path/to/BIN/h316 imp6-ncc.ini &
    /path/to/BIN/h316 imp12-ncc.ini &

The NCC writes its log to `ncc-log.txt`.  For a live view of the printer,
use `ncc-telnet.ini` instead (it attaches TTY1 to port 1026) and connect with
`telnet localhost 1026`.

To see the NCC's console, run `ncc.ini` in a terminal: DDT commands such as
`E 1000` go to the simulated console, not to the SCP.  Ctrl-E interrupts the
simulation and gives the `sim>` prompt.

Ports (all 127.0.0.1): IMP 5 hi1 12004 <-> 12005 converter 12007 <-> 12006
NCC hi1; IMP 5 mi1 13005 <-> 13006 IMP 6; IMP 5 mi2 13015 <-> 13016 IMP 12.

### Running on a slow host, or as an exhibit

The RTC advances simulated time with executed instructions, not with the wall
clock.  One tick is 100 microseconds and the tick is 3200 instructions, so
`set throttle 1000/1` (one thousand instructions per millisecond, the speed
the H316's timing assumes) makes simulated time track real time.  Add it to
both the NCC and the IMP configuration: the log then prints at the pace a
1971 visitor saw, and the lamps stop flashing the periodic lamp test that a
fast-forwarded clock triggers.  Measured on a Raspberry Pi Zero 2 (ncc.local,
1024x600 display): about a quarter of one core per simulator, boot in under a
minute, panel and printer live.  Run the panel with
`NCC_PANEL_FULLSCREEN=1` on an exhibit display.

## Provenance

- NCC 52: the object code was recovered from the OCR'd BBN listing by
  `image/extract_ncc52.py`.  The corrections applied to the listing, and the
  acceptance checks, are documented in `first-plan.md`.
- The IMP 3050 firmware in `imp/` comes from the arpanet-zoo project
  (https://github.com/obsolescence/arpanet-zoo), which also supplies the H316
  simulator patches.
- The BBN documents themselves remain BBN's; they are not redistributed here.
