# BBN Network Control Center (NCC): surviving software and documentation

**This is a particularly good discovery for the ARPANET reconstruction
project: the actual source code of the BBN Network Control Center
running on the Honeywell 316 has survived. It is available online.**

Even better, there is also a technical report explaining what the
software did.

The material is preserved by Dave Walden, former BBN engineer and
historian, on his website devoted to the recovery of the original IMP
software.

## 1. The actual NCC source code

The most important item is:

**NCC system 52 --- source listing, dated 5 November 1971.**

https://www.walden-family.com/impcode/ncc52.txt

This is a genuine assembly-language listing, not a later description or
reconstruction.

Some interesting things visible immediately in the source:

-   It tracks 32 IMPs.
-   It tracks 32 communication lines.
-   It knows about four hosts per IMP.
-   It maintains IMP version numbers.
-   It maintains anomaly and timeout tables.
-   It maintains separate status for the two directions of each
    communication line.
-   It has routines for generating logs and summary reports.
-   It controls the physical status lights and audible alarm.

The source even contains comments identifying the physical control
switches:

``` text
SCLEAR=1  /NCC SWITCH TO CLEAR BUZZ+FLASH
SLTEST=2  /NCC SWITCH TO TEST LAMPS
SLINEM=4  /NCC SWITCH TO DISPLAY MINUS LINE STATUS
SLINEP=10 /NCC SWITCH TO DISPLAY PLUS LINE STATUS
SBUZZ=20  /NCC SWITCH TO BUZZ ON IMP CHANGE ONLY
```

That is rather wonderful: we're looking at the actual software that
operated the NCC control panel.

Source: NCC,52,FTR, 5 November 1971, pages 1--3.

## 2. The technical documentation: BBN Report 90

This is arguably even more valuable:

**BBN Technical Report 90 --- NCC Software**

https://www.walden-family.com/impcode/bbn-tir-90-ncc-software.pdf

It documents the software architecture and operation of the NCC.

The PDF is also linked from the main archive page, although I haven't
been able to retrieve its contents directly.

## 3. A detailed contemporary description (1972)

There is another excellent document:

**The ARPANET Network Control Center**, presented at ICCC 1972.

https://www.walden-family.com/impcode/1972-nmc.pdf

This is a seven-page technical paper and explains the system in
considerable detail.

Some particularly interesting findings:

  -----------------------------------------------------------------------
  Function                            What the NCC software did
  ----------------------------------- -----------------------------------
  IMP monitoring                      Determined whether each IMP was
                                      alive

  Line monitoring                     Analysed the status of both
                                      directions of every circuit

  Failure detection                   Declared an IMP dead after three
                                      minutes without reports

  Topology                            Maintained a connectivity table

  Diagnostics                         Correlated reports from both ends
                                      of a line

  Traffic accounting                  Counted packets and messages per
                                      host

  Line statistics                     Accumulated throughput measurements

  IMP diagnostics                     Recorded memory usage, software
                                      version, switches and buffer status

  Reporting                           Generated hourly and daily reports

  Alarms                              Operated physical lights and
                                      audible alarms
  -----------------------------------------------------------------------

The paper also explains something particularly interesting: the NCC
didn't simply trust an IMP's assertion that a line was down. It compared
reports from both ends and tried to determine whether the fault was in
the IMP, its interface or the telephone circuit.

## 4. What to retrieve for the project

The archive contains a remarkable amount of material:

  Material                                Availability
  --------------------------------------- ------------------
  NCC source code, version 52 (1971)      Complete listing
  NCC source concordance                  Available
  BBN Technical Report 90                 PDF
  1972 NCC technical paper                PDF
  1973 IMP source code                    Complete listing
  IMP operating manual, BBN Report 1877   PDF

All collected here:

**BBN IMP and NCC historical software archive**

https://www.walden-family.com/impcode/

------------------------------------------------------------------------

## Recommendation

Start with the NCC 52 source listing and the 1972 technical paper.

The source code is particularly useful because it lets you reconstruct
actual behaviour rather than merely implement what a modern
network-monitoring system might do.

For example, you could reproduce:

-   The original binary trouble-report processing.
-   The one-minute check-in mechanism.
-   The three-minute IMP timeout.
-   The two-direction line-status logic.
-   The physical 32-light display.
-   The operator commands and switches.
-   The hourly and daily traffic reports.

**In other words, there is enough surviving material to attempt a
historically faithful emulation of the 1971 BBN Network Control Center
itself.**
