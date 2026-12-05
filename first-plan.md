# BBN NCC (IMP 5, node 0) — findings and first plan

Status: 2026-12-05. Steps 0-2 complete: the image extracts, the two missing
devices are built, and NCC 52 boots, prints its log and answers DDT. Step 3
(the converter to a live IMP) is next.
Everything here is derived from the surviving listings/documents and from the
zoo's emulator sources; claims that still need a live check are marked
[VERIFY]. The work is local to this checkout and excluded from the repo
(ncc/work/ is in .git/info/exclude).

## 0. Sources

- NCC system 52 listing:
  https://www.walden-family.com/impcode/ncc52.txt
  (OCR, 111 pages, 4,037 object words, dated 5 Nov 1971)
- NCC 52 concordance: https://www.walden-family.com/impcode/ncc52conc.txt
- BBN TIR-90, NCC software (Nov 1976; later NCC, useful for concepts):
  https://www.walden-family.com/impcode/bbn-tir-90-ncc-software.pdf
- ICCC 1972 paper, "The Network Control Center for the ARPA Network":
  https://www.walden-family.com/impcode/1972-nmc.pdf
- 1971 IMP matching firmware, IMPSYS 2514 (22 Dec 1971):
  https://www.walden-family.com/impcode/imp2514.txt
  and imp2514conc.txt
- 1973 IMP 3050 listing (the firmware the zoo runs):
  run/ext/open-simh/H316/tests/c-listing-ps.txt
- H316 emulator sources: run/ext/open-simh/H316/ (h316_hi.c, h316_udp.c,
  h316_rtc.c, h316_cpu.c, h316_stddev.c).
- Local study copies (temporary cache):
  /home/x/.hermes/profiles/siggy/cache/scratch/ncc-study/
  ncc52.txt, imp2514.txt, tir90.txt, nmc1972.txt, the PDFs.

## 1. What the NCC is

- 12K Honeywell 316, attached as host 0 on IMP 5 (BBN), with the standard
  BBN 1822 host interface — the same interface card as the IMPs.
- It monitors the network; it never sends data messages back to the IMP.
- It receives a binary trouble report from each IMP, issued by the IMP's
  statistics package as a message from fake host 3 (STATISTIC1) to host 0 of
  IMP 5.
- Two ASR-35 Teletypes: console (report printer + operator input + DDT) at
  device 04; log-only printer at device 010.
- Lightbox: 32 display lamps, 16 switches (active-low), programmable alarm.
- Front panel controls and the alarm are the reason the NCC is a nice museum
  exhibit: its state is visible without reading a log.

The 1972 paper matches the source: 1-minute check-ins, 3-minute IMP timeout,
5-way per-end line status, a 5x5 transition table, hourly/daily summaries,
lights and alarm. The source contains the same tables.

## 2. Hardware map (as used by NCC 52)

Device addresses and functions (all octal):

    device  address  functions used by the NCC
    TTY     004      OCP fn0 start input, fn1 start output, SKS fn1 !busy,
                     SKS fn4 !interrupt, INA fn0 read, OTA fn0 write
    TTY1    010      same functions; output only ("NO INPUT ON TTY1")
    panel   030      INA fn0 switches (INCLRA), OTA fn1 lamps low,
                     OCP fn0 alarm on
    panel   031      OTA fn1 lamps high, OCP fn0 alarm off
    RTC     040      OCP fn0 clock on (CLKON)
    WDT     026      OCP fn0 kick (PUNCH WDT)
    IMP     041      OCP fn0 task interrupt (software interrupt for BTRP)
    HI1     070      OCP fn1 start input, fn4 un-crosspatch, fn5 enable;
                     RX DMC control block at 0o50 (DMC channel 13)
    MI1     071      OCP fn1 un-crosspatch, fn4 start input; RX DMC at 0o20
                     (dial-up controller; unused, can be disabled)

Interrupt vectors (low memory):

    0o63  TINT   standard interrupt vector (TTY), handler at 0o10000
    0o64  HIPR   MI1 receive (extended bit 15)
    0o100 HIPR   HI1 receive (extended bit 3)
    0o102 TOR    RTC (extended bit 1)
    0o103 BTRP   IMP task (extended bit 0)

This is an exact match for the SIMH H316 devices: HI1 RX uses DMC channel 13
and extended interrupt bit 3; MI1 RX uses DMC channel 1 and bit 15; the RTC
uses bit 1; the IMP device's task interrupt is bit 0. No hi-device protocol
change is needed: H1IN/H1UNXP/H1ENAB are the same fn1/fn4/fn5 the IMP side
already implements.

Memory layout: code and tables from 0 upward, literal pools in the FIN blocks,
zero area 0o11000-0o27774 (12K = 0o27777 max). Start address 0o1000 = JMP INIT.

Clock: RTC interrupt every 25.6 ms. Set RTC INTERVAL=100 (39.0625 Hz in
SIMH). 2344 ticks (octal 4450) = 60 s; the flasher toggles every 10 ticks =
256 ms, matching the paper's "quarter-second" flash. This confirms the RTC
setting.

NCC switches (1971 source): SCLEAR=1, SLTEST=2, SLINEM=4, SLINEP=10,
SBUZZ=20, SFREZT=20000, SFRZP=40000, SFRZP1=100000 (bit values). The switches
are active-low: all off reads 0o177777. The lamp test is switch bit 2 cleared
(0o177775), which forces all 32 lamps on.

## 3. The report format

NCC 52 expects one 56-word buffer (offsets from the buffer start; the first
two words are the interface header and the 1822 leader):

    word 0   interface header (ignored)
    word 1   leader word 1: FORIMP (0o40000) + source host 3 (0o300) + source IMP
    word 2   leader word 2 (link/id/subtype; ignored by the NCC)
    word 3   report code; the NCC checks 0o101
    word 4   anomaly word
    word 5   free buffer count
    word 6   S+F count
    word 7   REAS count
    word 8   IMP version (offset BVERS=8 decimal)
    word 9   host being tested (HLNM)
    word 10  host-test NOPs sent (HLSNT)
    word 11  host-test NOPs received (HLRCV)
    word 12  total routing messages sent (RTSNT)
    word 13..22  5 modem entries x 2 words
    word 23..54  4 hosts x 8 throughput flavors
    word 55  checksum: sum of words 3..55 = 0 (two's complement)

The per-modem word 1 packing (decoded from both generations):

    bit 15      line down
    bit 14      looped
    bits 8-13   reported neighbor IMP number
    bits 0-7    line error count

The second word of each modem entry is the line throughput count.

The NCC's line lookup: key = (modem number << 5) | reporting IMP, compared
against the two bytes of the MODLNS topology table (byte = modem*32 + IMP).
The other end's IMP number is compared against the reported neighbor IMP
(masked to 6 bits), so the table's other-end interface number is
informational.

### 3a. The 1971/ncc vs 1973/imp skew

- IMP 2514 (Dec 1971) sends exactly the layout above, code 0o102.
- NCC 52 checks code 0o101 (constant at 0o3701 = 000101).
- IMP 3050 (Sep 1973, the zoo's firmware) sends two messages with a different
  layout, codes 0o301 (trouble) and 0o302 (statistics).

Conclusion: NCC 52 cannot parse IMP 3050 reports. The surviving NCC and the
surviving 1971 IMP are structurally compatible except for the one code word;
the 1973 IMP is a different generation.

## 4. The NCC's built-in topology (Nov 1971)

MODLNS at 0o7000 is the actual line table, decoded from the MOD macro
(A,B,C,D = modem A, IMP B — modem C, IMP D):

    line   end A       end B        line   end A       end B
    01     1,5         2,7          12     4,7         2,11
    02     1,6         2,30         13     3,5         1,9
    03     2,6         2,12         14     3,6         1,10
    04     2,4         2,8          15     3,4         1,12
    05     3,7         1,8          16     2,10        1,13
    06     3,1         1,7          17     2,13        1,14
    07     2,1         1,3          18     2,14        1,17
    08     2,2         2,3          19     2,9         1,15
    09     1,1         1,2          20     1,11        1,16
    10     3,2         1,4          21     2,15        2,17
    11     4,2         2,16         30     2,5         1,30

Lines 22-29 and 31-32 are zero/unused. 18 IMPs: 1-17 and 30; 21 populated
lines. For this network set NITP=-18, NLTP=-21 (negative counts). IMP 30 is
worth checking against the 1971 map; it may be a TIP/test machine.

Important: this table describes the network the NCC expects. The NCC's IMP
status and host-throughput tables do not need it, but its line status,
transition table and line lamps do. Against the zoo's 3050 network, this table
does not describe the zoo's lines, so line status would be wrong until the
table is patched/generated for the target network.

The source also has the site name table (IMP00, UCLA, SRI, UCSB, ...) at
0o7122, used by the summaries.

## 5. Emulator fit

Present in the SIMH H316 already:

- 12K CPU (SET CPU 12K is supported).
- RTC, WDT, one console TTY.
- IMP device at 041 with the task interrupt.
- HI1-HI4 host interfaces at 070-075 with UDP and DMC control blocks.
- MI1-MI5 modem interfaces.
- Extended interrupt masks and standard interrupts.
- DMC control-word mechanism (DMC_BASE=0o20, two words per channel).

Missing / to add (step 1):

- Panel device at 030/031. This is mandatory even for a bare boot: the RTC
  handler does INA 030; JMP .-1 and spins forever unless the device returns
  skip. It also needs OTA 030/031 (lamps) and OCP 030/031 (alarm).
- Second TTY at 010. Also mandatory: startup enters the log-TTY print routine,
  which polls SKS TTNB1 and INA TTINA1; without the device it spins. The log
  TTY is output-only; a minimal polled device is enough.
- Device 010 currently belongs to the disabled MT device. Ensure TTY1 wins
  the I/O table entry in the NCC build, or drop MT from that build.

No hi-device change is needed. The hi device is symmetric: the NCC's H1IN
starts a receive; when IMP 5's hi1 sends a report, the NCC's hi device writes
the words into the DMC buffer at 0o50 and raises the RX interrupt; HIPR
processes it. The periodic ready-bit patch (h316-udp.patch) applies to both
sides; the NCC's H1ENAB sets `enabled`, so the NCC sends its ready bit to
IMP 5 and IMP 5 sees host 0 up.

## 6. Converter: feasibility (the live-zoo path)

Yes. The 3050's 301+302 pair contains what the NCC needs; the converter is a
small protocol adapter, not a research project.

Placement:

    IMP 5 hi1  <--UDP-->  converter  <--UDP-->  NCC hi1

One process, two UDP sockets. It terminates host 0 of IMP 5 and presents a
host-0 interface to the NCC. It forwards the ready bit both ways and
translates only the report messages.

H316 hi UDP wire format (h316_udp.c): 32-bit magic "H316", 32-bit sequence,
16-bit count, then count 16-bit words, all network byte order; the first data
word is the hi flags word (FINAL=1, READY=2). The receiver drops packets with
sequence < expected and resyncs on 0. The converter must maintain increasing
sequence numbers per direction.

3050 301 message layout (word offsets in the delivered buffer; [VERIFY]
against a live capture):

    3 code 0o301
    4 anomaly
    5 RSFNCC
    6,7,8 halt PC, A, X
    9 free
    10 REAS
    11 S+F
    12 allocate
    13 version
    14 HOST34
    15 TIPVER
    16 HLNM
    17 HLSNT
    18 HLRCVD
    19..33 5 lines x (routing missed, RTSSNT, error/neighbor word)
    34 line speeds
    35..37 trap P, A, X
    38 checksum

3050 302 message layout:

    3 code 0o302
    4..13 5 lines x (THRUPT, THRUPW)
    14..53 4 hosts x 10 throughput flavors
    54 checksum

Mapping to the NCC's 56-word report (NCC word numbers):

    3  = 0o101
    4  = 301 anomaly
    5  = 301 free
    6  = 301 S+F
    7  = 301 REAS
    8  = 301 version
    9  = 301 HLNM
    10 = 301 HLSNT
    11 = 301 HLRCVD
    12 = sum of the 5 x 301 RTSSNT
    13..22 = per line: 301 error/neighbor word, 302 THRUPT
    23..54 = per host (4): the first 8 of its 10 302 flavors
    55 = checksum = (-sum(words 3..54)) & 0xFFFF
    0..2 = interface header + 1822 leader, rewritten as
           FORIMP | host 3 | source IMP (source IMP from the 301 leader)

Why the per-line word maps: the 3050 builds it as
`0o200 if down, XOR neighbor IMP, XOR 0o100 if looped, swap bytes, XOR E321`,
which yields bit 15 down, bit 14 looped, bits 8-13 neighbor, low byte errors —
exactly what the NCC decodes. The 1971 2514 builds the same word.

The 8 old throughput flavors are the first 8 of the 3050's 10 (the extra two
are word counts). The only field with no direct 3050 total is RTSNT; sum the
five per-line RTSSNT values (they are clipped at 377).

Status: feasible, ~200-300 lines of Python (stdlib only), no emulator or NCC
changes; the NCC stays unmodified because the converter emits code 0o101.
Main risk is confirming the counter conventions and the report cadence
(TRBF) against a live capture, not the code volume.

Topology caveat: the converter fixes the report format, not the NCC's view of
the network. The NCC's line status uses MODLNS; against the live zoo (3050
network) the 1971 table must be replaced by a table generated from the zoo's
network.json (byte = modem*32 + IMP per line, 32 entries). IMP status and
host-throughput summaries work without that; line status, transitions and
line lamps do not. For the live-zoo demo, generate and patch MODLNS.

Report cadence: the 3050's SWCH sets TRBF=0o4000; confirm it keeps reports
inside the NCC's 3-minute IMP timeout. Almost certainly yes (the paper says
one minute) [VERIFY].

## 7. Plan

### Step 0 — image extraction (prerequisite, no emulator)

Parse ncc52.txt into a .simh deposit script:

- Lines matching `ADDR  VALUE  SOURCE` with a 6-digit octal value.
- Skip BSS lines (address only, no value).
- Include the FIN literal pools (e.g. 0o10760 FIN, 0o10761 = 0o1006 JMPDOT).
- Check coverage 0o0-0o27774, no duplicate addresses, word count ~4,037.
- Spot checks: 0o3701 = 000101; 0o7000 = 022507 (MOD line 1);
  0o10761 = 001006.

Deliverable: ncc/work/image/ncc52.simh + extraction script + coverage log.
Acceptance: the script regenerates the same image; spot checks pass; the
image has no gaps in the code/literal regions.

### Step 1 — hardware + distinct simulator build (done 2026-12-05; see 11)

- Add the panel device: switch register (default 0o177777), two lamp
  registers, alarm state; INA 030 returns skip; OTA 030/031 returns skip.
  Optional: status file for the lamps/switches (for a later web UI).
- Add the TTY1 device at 010: polled output-only (SKS fn1 busy, OCP fn0/fn1,
  OTA fn0, INA fn0, SKS fn4 no-interrupt); write to a log file.
- Copy run/ext/open-simh to ncc/work/sim/open-simh-ncc, add the patch
  (ncc/work/sim/h316-ncc.patch), build h316-ncc. The zoo's IMP binary and
  configs stay untouched.
- Acceptance: the built h316-ncc runs a trivial program; the NC's panel and
  TTY1 do not crash; the IMP h316 build is unchanged.

### Step 2 — first boot of the NCC alone

Config:

    SET CPU 12K NOHSA DMA=0 DMC EXTINT=16
    SET RTC ENABLED INTERVAL=100 QUANTUM=32
    SET WDT ENABLED DELAY=0
    SET IMP ENABLED
    SET TTY ENABLED
    SET TTY1 ENABLED
    SET NCC ENABLED
    SET MI1 DISABLED (all MI disabled)
    SET HI1 ENABLED (unattached is fine)
    SET HI2..4 DISABLED
    DEPOSIT CPU STOP_DEV 0
    DEPOSIT NCC SW 177777
    do ncc/work/image/ncc52.simh
    DEPOSIT PC 1000
    RUN

Acceptance:

- Startup reaches the BACK loop, no I/O hang.
- Console TTY: DDT accepts commands (examine/deposit memory).
- Log TTY: the startup form feed / log output appears in the file.
- RTC tick: the panel scan runs; lamp test (SW=0o177775 before run) lights
  all 32 lamps.
- Set date/time and NITP=-18 / NLTP=-21 via DDT or deposits; the timeout
  scan runs without errors.
- No unknown-I/O traps beyond the deliberately disabled MI1.

### Step 3 — converter (live-zoo path)

3a. Offline: capture one real 3050 301/302 pair from IMP 5's hi1 (converter
    monitor mode or a saved capture). Synthesize the 1971 message and check
    it against the NCC's parser: type, checksum, field offsets and the
    IMP-status log. No live attach.
3b. Standalone IMP 5: run a copy of the zoo's IMP 5 (3050) with hi1 enabled
    and attached to the converter; the NCC's other side attached to the
    converter. Confirm reports from IMP 5, IMP up, host 0 up, no timeout.
3c. Live patch-in: enable hi1 on the live zoo's IMP 5, attach the converter,
    let the NCC see all IMPs' reports. Generate and patch MODLNS for the zoo's
    network before drawing conclusions from line status. Supervise the
    converter; if it dies, host 0 goes down and reports fall back per the
    README.

Acceptance:
- 3a: synthesized message accepted; NCC logs the IMP/report, no checksum or
  type error.
- 3b: NCC tracks IMP 5 across several report intervals; no false timeout;
  host 0 stays up.
- 3c: NCC sees all zoo IMPs; IMP status and host throughput match the zoo;
  line status matches after MODLNS is patched; the lights/log are sensible.

### Step 4 — optional: the faithful 1971 segment

NCC 52 + IMP 2514 (Dec 1971) on the NCC's own Nov 1971 topology. This is the
time-machine version. It needs the 2514 image extracted (6,507 object words),
the 2514-specific IMP config (HOST34 at 0o1207, not 0o1005), and a one-word
code patch or a converter between the 2514 and the NCC if the 0o101/0o102
skew bites. Not on the critical path for the live-zoo converter; keep it as
the reference exhibit.

## 8. Local layout and git exclusion

    ncc/first-plan.md          this document (untracked)
    ncc/work/listings/         ncc52.txt, imp2514.txt, PDFs, notes
    ncc/work/image/            extractor, ncc52.simh, coverage log
    ncc/work/sim/              open-simh-ncc copy, h316-ncc.patch, binary
    ncc/work/run/              ncc.simh, console/log captures, panel status
    ncc/work/conv/             converter, captured 3050 reports, tests

Not added to git. Consider adding `ncc/work/` to `.git/info/exclude` (local,
not a repo commit) so `git add .` cannot pick it up. When the work is ready,
the reusable parts (extractor, patch, converter) can be proposed to the repo
deliberately.

## 9. Open questions / risks

- OCR digit errors in both listings. The NCC's BTR checksum and the known spot
  values are the first tests; the 2514 image has its own validation later.
- The 0o101/0o102 code skew. The converter emits 0o101, so the NCC stays
  unmodified; the 1971 segment needs a one-word patch or a converter.
- Counter conventions (free/REAS/S+F, RTSNT, THRUPT) and the 3050 report
  cadence. Confirm from a live capture.
- The delivered 3050 leader's host field. The converter rewrites it to
  FORIMP+host 3+source IMP; confirm the source IMP in the leader.
- TTY1 interrupt sharing. Implement TTY1 as output-only, no standard
  interrupt; the console TTY keeps the shared INT_TTY.
- Panel switch polarity. Active-low assumed; the lamp test validates.
- The NCC's NOMVER: 3050 versions will be logged as version changes; set
  NOMVER to 3050 for the live path or accept the log noise.
- The NCC's MODLNS table must describe the monitored network for line status;
  the live zoo needs a generated table (see 6). IMP status and host
  throughput are topology-independent.
- Live IMP 5 has hi1 disabled today to keep host 0 free. The converter
  occupies host 0; the zoo's README fallback (reports to host 0 of the
  lowest-numbered other IMP when IMP 5 is down) still applies.
- The NCC's date/time and NITP/NLTP are runtime settings; the first boot
  needs them set via DDT or deposits.
- The 1971 IMP 2514 image is not assembled yet; the listing's object words
  are complete enough to deposit directly, with reassembly as the fallback.

## 10. Reference values (verified from the listings)

    NCC code check constant        0o3701 = 000101
    2514 report code               0o6732 = 000102
    NCC FIN marker                 0o10760 = 177777
    NCC literal JMPDOT             0o10761 = 001006
    NCC MODLNS line 1              0o7000 = 022507
    NCC start                      PC 0o1000 = JMP INIT
    NCC BACK loop                  0o721
    NCC next-input                  HSTINT 0o6632
    NCC host interrupt              HIPR 0o6614
    NCC BTR processor               0o3000
    NCC timeout routine             0o2000
    RTC tick                        25.6 ms; 2344 ticks/min
    RTC setting                     SET RTC INTERVAL=100 QUANTUM=32
    Panel switch all off            0o177777
    Lamp test switch                0o177775 (SLTEST bit cleared)
    M1INBP (MI1 RX DMC)             0o20
    H1INBP (HI1 RX DMC)             0o50

## 12. Step 2 — the NCC boots (2026-12-05)

### The boot

    ncc/work/run/ncc.ini   12K, DMA=0, DMC, EXTINT=16; RTC INTERVAL=100
                           QUANTUM=32; WDT; TTY1 at 010; NCC panel; MT and CLK
                           disabled; HI1 enabled unattached; MI all disabled;
                           STOP_DEV=0; SS4=1; switches 0o177777; date/time and
                           NITP=-18, NLTP=-21 deposited after the image.

After INIT the machine idles at JMPDOT (0o1006). That is not a hang: the TTY
output queue is a jump chain whose terminator is JMPDOT, and the main program
is interrupt-driven (RTC, IMP, TTY). The CPU history shows the RTC handler at
0o2000 running on every tick and the timeout scan at 0o2471.

The log TTY prints its header, with the clock set through the deposits:

    <CR><FF><DEL x16>0100    5  1971   ARPA NETWORK LOG        PAGE   1
         NCC TIMEOUT RESUMED *****

DDT on the console answers (fed through the simulated TTY, not the SCP):

    E 1000  -> 002666   (JMP INIT)
    E 7000  -> 022507   (MODLNS line 1)

Lamp test: switch register 0o177775 lights all 32 lamps (LAMPS =
0o37777777777), verified at the idle breakpoint.

### The TTY interrupt is shared — and the emulator did not model it

The listing is explicit: `10000 TINT: 0 /TTY INTERRUPT, COMMON TO TTY AND
TT--`, dispatching with SKS fn4 on 004 and 010 (ISTTY, ISTTY1). The stock
emulator has one global INT_TTY bit, so each device's SKS fn4 would see the
other's interrupt and the dispatch would skip both handlers. The fix is a
pending flag per device with INT_TTY as their OR: SKS fn4 on 004 tests the
console flag, SKS fn4 on 010 tests the TTY1 flag. This touches
h316_stddev.c (console) as well as h316_ncc.c; a single-TTY machine behaves
exactly as before.

TTY1 raises its output-done interrupt one printing delay after OTA
(TTY1_OUT_WAIT = 1000 instructions), not instantly. TTOUT1 does `JST TTDBK1`
after the OTA and the interrupt resumes at the address stored there; an
immediate interrupt would resume at a stale address and corrupt the chain.

### Device behaviour the boot pinned down

- **The lamp write must skip.** TOLITS is `NCCLT2 / JMP .-1` (and NCCLT1 the
  same): OTA 030/031 return IOSKIP. Without it the NCC loops on the lamp
  register forever. INA 030 already had to skip (NCCSWS at 0o2507).
- **Buzzer polarity** is as corrected in 11: OCP 030 = on, OCP 031 = off.
- TTY1 is not "no interrupt" as this plan first guessed: it is
  output-only but its interrupt is the TTY line shared with the console.

### Still open

- The NCC has not yet seen an IMP; reports, timeouts and the converter are
  Step 3.
- DDT was exercised with E; deposits go through the same input path.
- The disassembler still prints `OTA 0,MT` for 010 because the static I/O
  name table maps the number to mag tape.

## 13. Step 3 — the converter, and a live IMP 5 (2026-12-05)

### What the converter does

`ncc/work/conv/converter.py` (stdlib Python, no third party) sits between an
IMP's host interface and the NCC's:

    IMP 5 hi1 12004 -> 12005   converter   12007 -> 12006   NCC hi1

Both simulators attach with `SET HIn NOCONVERT`, so the wire carries the 1971
short-leader form instead of the emulator's long-leader conversion.

Wire packet (h316_udp.c): magic "H316", sequence, count, then count words,
all network order. Word 0 is the interface flags (FINAL=1, READY=2).

The converter forwards everything (including the ready bit), and rewrites
report messages: a 3050 301 (trouble) and 302 (statistics) become the 1971
report with code 0o101.

### The buffer layout that cost an hour

The hi device strips the flags word before delivering a message, and BTRP's
buffer starts at a *link* word supplied by the NCC itself:

    BTRBEG = 0o17300   the link word (written by HIPR/HSTINT)
    0o17301            first delivered word  = WPTR+1 = BHEAD
    0o17303            third delivered word  = WPTR+3 = BCODE

BHEAD=1 and BCODE=3, so the wire packet must be exactly 56 words and must
*not* carry the extra "interface header" the earlier plan sketch assumed:

    0  flags (FINAL|READY)          stripped by the receiver
    1  leader 1: FORIMP | host 3 | source IMP
    2  leader 2 (ignored by NCC 52)
    3  code 0o101
    4..54  the report body
    55 checksum, so that the sum of buffer words 3..55 is zero

### Evidence it works

The NCC's log, from a real run (IMP 5 fast, no modem lines):

    0101  IMP  5: UP *****
          IMP  5: HOST 1 TEST ON *****
          IMP  5: HOST TEST  0/ 0
          IMP  5: MODEM 1 CONNECTED TO IMP  0
          ... MODEM 5

`IMP 5: UP` is BTR, after BTRCHK accepted the leader, the code and the
checksum: the 1971 report reached the NCC and updated its tables.

### The 301 problem

The 3050 sends only the 302 in steady state (one every TRBF=0o4000 RTC ticks,
about 84 s of IMP time; at full speed one every ~10 s of wall time). The 301
trouble report is event driven. The NCC's per-line "CONNECTED TO IMP n" field
comes from the 301, so an isolated IMP with no line events shows IMP 0 on
every modem. That is why a neighbour must exist and be killed/restarted: the
line down/up events are what produce 301s.

### The throttle, measured

SIMH's throttle is a percentage of the host's measured peak instruction rate,
not a simulated-time control; the IMP's RTC-relative timing is unchanged by
it. But the NCC's boot is instruction-bound, and on a loaded host the
calibration can go badly wrong:

    no throttle    log header in <40 s
    50%            still in INIT's clear loop (0o675) after 250 s
    15%            still at 0o675 after 60 s

The mini network's 35 IMPs are unaffected because their tasks are short.
Open: measure the 90% case and decide whether the NCC should run throttled at
all, or unthrottled with the heat accepted.

### Next

- Bring up IMP 6 and IMP 12 as neighbours, then kill and restart one, and
  watch for a 301 in the converter and a line event in the NCC's log.
- Check the NCC's IMP-state lights and a second timeout scan once the
  reports arrive before the scan, to see IMP 5 spared.

## 14. The 303 status message, and the switch experiment (2026-12-05)

### What the 3050 actually sends

The listing builds only two report codes (`LDA (301)` at `0o22057`, `LDA (302)`
at `0o22226`), but on the wire every IMP sends *three* message types to host 0
each report cycle.  The third is code `0o303`, 35 words, sent alongside the
302.  Wire dump from IMP 5:

    flags  L1=040305  L2=000000  code=000303
    100101 000000 000000 000014 100000 000116 000000 000000 000000
    003050 177774 000000 177777        (tail words 17..34 not decoded yet)

Known fields:

    w4   SWS anomaly word (same bits the 301 carries as its anomaly field)
    w7   a count or IMP number that changes (000014 seen)
    w8   100000, w9 000116 - not decoded
    w13  0o3050, the IMP type
    w14  177774, the HOST34 configurator word
    w16  177777, end marker

SWS bits, from the 3050 listing ("BITS IN SWS"):

    100000 HOST 0 UP   40000 HOST 1 UP   20000 HOST 2 UP   10000 HOST 3 UP
      4000 VDH UP        2000 M.GENERATOR 1000 STATISTICS    400 SNAPSHOT
       200 TRACE          100 MEM PROTECT OFF
        20 OVERRIDE        10 SS 1 ON        4 SS 2 ON        2 SS 3 ON
         1 SS 4 ON

### The 301 is real, but not a line report

`SWCH` (0o22320) fires the 301 only when `RSFNCC` (0o3560, the restart place
for the NCC) or `HLTLOC` (0o746, the halt PC) is non-zero, or when the host
test status changes; `HLTNCC` fires one on a serious malfunction (200
retransmissions, then the line is killed).  A modem line going up or down
does **not** produce a 301: the line state travels in the 302's per-line
pairs.  That is why the kill/restart experiment produced nothing, and why the
converter must take the NCC's line data from the 302.

### The switches

The four H316 sense switches are settable from the SCP, but not with `SET`:
this build answers `Non-existent parameter - SS1`.  `DEPOSIT CPU SS3 1` works
and `EXAMINE CPU SS3` reads it back.  The 3050 reads them as SS1-SS4 with its
own meanings: SS2 = "all hosts are up" test, SS3 = nice stop then reload or
restart (`SW3FG`), SS4 = override.  They are almost certainly **not** the four
named IMP panel toggles (HALT INHIBIT, WDT, AUTO RESTART, MEMORY PROTECT),
which are hardware control lines rather than software-readable sense switches.

Experiment: with the network up (`IMP 5: UP`, `HOST 1 TEST ON`), stop IMP 5
with Ctrl-E, `deposit cpu ss3 1`, continue.  The next 303 changed its SWS from
`100101` to `100103` - HOST 0 UP + MEM PROTECT OFF + SS4, plus the SS3 bit.
The switch is read and reported.  No 301 was produced; the 301 needs a
restart/reload or a malfunction, not a sense switch.

### Converter changes

`converter.py` now:

- recognizes `0o303`, caches the last one (`last["303"]`), and counts them;
- uses its w4 SWS word as the 101's anomaly field (body offset 0) when no 301
  has been seen, so the NCC's anomaly is live every cycle instead of zero;
- does **not** emit a second 101 for the 303: the 302 still drives the report
  cadence, and the 303 is cached for the next report;
- logs `anomaly` from `rep[4]` (it used to print `rep[5]`, the free-buffer
  word, labelled "anomaly");
- documents the 56-word packet correctly; the old module docstring still
  described a 57-word packet with an interface-header word that does not
  exist (BTRBEG is the link word, data starts at 0o17301).

Verified: the converter logs `101 to NCC (imp 5, anomaly 100101, free 000000,
303+302)` and the NCC still prints `IMP 5: UP` and `HOST 1 TEST ON`.

### Still open

- The 303's remaining fields (w7, w8, w9, and words 17..34).
- Whether NCC 52 displays the anomaly word anywhere in its log or lamps.
- The 1971 per-line word packing: the modem fields still print
  `CONNECTED TO IMP 0` even though the 302 carries the neighbour numbers
  (IMP 5 reports line 1 = IMP 6, line 2 = IMP 12).  The neighbour value we
  write into the 101's line word is not what the NCC's printer decodes.

## 15. Why the NCC cannot be throttled (2026-12-05)

Measured on the panel configuration, NCC alone (no converter, no IMPs),
printer attached on 1026.  The host runs the H316 at full speed unless noted.

    nothrottle      log header in 1.1 s, one core busy
    15% 50% 90%     no output in 60 s; SIGTERM at PC 0o675 (INIT's clear loop)
    5000K 500K 50K  same as the percentages
    2000/1 10000/1  bridge ticks at 10 Hz, CPU 12-18%, but no NCC output;
                    SIGTERM at PC 0o10170, the main loop
    10% CPU quota   boots and prints (header and NCC TIMEOUT RESUMED)

### The percentage modes do not throttle, and they stop the clock

The panel bridge writes its status file from a `sim_activate_after` service
every 100 ms.  With any of `SET THROTTLE 15%`, `50%`, `90%`, `5000K`, `500K`
or `50K`, that file is not written once in 8 s (7.6-10 writes/s unthrottled)
while the simulator still burns a full core.  Nothing periodic runs: not the
bridge, not the RTC, not the remote console.  The x/t form (`2000/1`) is the
only mode that both slows the CPU and keeps the services alive.

Cause: the H316 RTC is a hand-rolled device that calls the legacy
`sim_rtc_init` / `sim_rtc_calb(..., 0)` API without registering a SIMH timer
unit, and schedules itself with `sim_activate_after(usec)`.  SIMH's throttle
defers until the calibrated timer has produced `rtc->calibrations >= 3`,
which this RTC never does, so it never reaches its throttling state; while it
is armed the microseconds-to-instructions conversion used by every
`sim_activate_after` returns values that leave the service never (or
instantly) scheduled.  The CPU stays pegged because no sleeping state is ever
entered.

### The NCC is clock-driven

Its timeout scan counts with TOTICK (0o2705 = -4450) and the log's timestamps
come from the same clock, so when the RTC stops the machine runs its main
loop and prints nothing.  That is what the x/t runs show: INIT completes, the
program idles, the printer stays empty.  With the RTC disabled the program
also reaches the main loop and prints nothing.

### A slow host is fine; the throttle command is not

`systemd-run --user --scope -p CPUQuota=10%` with `SET NOTHROTTLE` (no
throttle command at all) boots the NCC and prints the header and
`NCC TIMEOUT RESUMED` within a minute and a half.  The simulator only needs
the simulated clock to keep working, not a fast CPU.

### The polling comments, and one arithmetic error

- `hi_tx_service` repeats the IMP's ready state "about once a second on every
  idle link".  The counter adds the RTC quantum (32) per service against a
  threshold of 1,000,000; at 312.5 services/s that is 100 s, not 1 s.  The
  repeat is a hundred times too slow, which matters when a host restarts and
  has to learn that the IMP is up.
- `hi_poll_tx` counts the transmit-done delay down by the RTC quantum.  That
  is consistent in simulated time, but it inherits the RTC's problems.
- `hi_rx_service` polls every `HI_POLL_DELAY` = 1000 instructions.  That is
  host-speed independent and not part of this failure.

### Answers

1. The simulator cannot be throttled here because `SET THROTTLE` (%/K/M)
   breaks the calibrated clock that every periodic service depends on, and
   the NCC lives on those services.  It is a clock failure, not a CPU
   shortage.
2. A Pi 2 is a slow host, and a slow host works: run it with `SET NOTHROTTLE`
   and give it time.  The NCC's clock will run slower than wall time, so its
   log timestamps drift, but it boots and prints.
3. The pain point is the H316 RTC and its use of SIMH's calibration API, not
   the NCC program.  Patching the NCC would fight timing that is correct for
   a real 316.

### Fix, in order of preference

- Make the RTC instruction-driven: `sim_activate(uptr, uptr->wait)` with
  `wait = RTC_INTERVAL*RTC_QUANTUM` instead of
  `sim_activate_after(uptr, 1000000/rtc_tps)`.  Simulated time then advances
  with instructions at any host speed, and throttling only changes wall
  speed.
- Do the same for `ncc_svc` (the panel bridge) and any other
  `sim_activate_after` user in this simulator.
- Fix the ready repeat: `status_timer` should reach about 312 quanta per
  second, not 1,000,000.
- Then `SET THROTTLE n/1` (or % once the calibration is sane) can be used,
  and the Pi 2 runs with `SET NOTHROTTLE` and a clock that scales.

### Still unverified

- The exact value `sim_activate_after` computes under the percentage modes
  (the services stop; whether the delay is zero, negative or huge is not
  instrumented yet).
- The host's instruction rate; the 1.1 s boot and the 10 % quota run put it
  in the tens of MIPS, but it has not been measured.
- Whether the ready-state repeat at 100 s is the only artefact of the quantum
  units in the host interface.

### The fix, implemented and tested (same day)

`h316_rtc.c` now has `RTC_INSTRUCTION_DRIVEN` (default 1; set it to 0 to get
the old calibrated scheduling back).  In that mode the RTC is a plain
instruction-scheduled unit:

- `rtc_reset` activates the unit with `sim_activate(interval*quantum)`
  instead of registering it as a SIMH clock unit;
- `rtc_service` reschedules with `sim_activate(interval*quantum)` instead of
  `sim_rtc_calb` + `sim_activate_after`;
- CLKON and the interval/quantum setters no longer touch the calibrated clock.

Measured after the change:

    nothrottle      log header in 2.0 s, as before
    15%             log header in 2.0 s, CPU about 30 % (it used to be
                    100 % and the machine never printed)
    15% / 50% / 2000-1   bridge status file 17 / 17 / 20 updates per second
                    (it used to be 0 for the percentage modes)
    full chain at 15%    converter + IMP 5 + NCC + panel: the log prints
                    (IMP 5 modem records, page header), the lamps update,
                    the NCC process uses about 25 % of a core

The bridge's `sim_activate_after(100 ms)` now runs through SIMH's legacy
fallback path, which gives 17-20 updates per second instead of 10; harmless.

The IMP configuration's comment that the NCC "has to run unthrottled" is
obsolete: it can be throttled now.  `SET NOTHROTTLE` remains the right choice
on a slow host (a Pi), where no throttle is needed at all.

### The ready repeat, and the ITS reconnect problem

Same code, different bug, and it may explain a symptom outside this project.
`hi_tx_service` repeats the IMP's ready state on every idle link; the
comment says "about once a second", but `status_timer += quantum` (32) per
RTC service against a threshold of 1,000,000 means once every 100 s.

The ready line is a level on the real 1822 and can only travel in datagrams
here, so a host that restarts with an idle network has no way to learn the
IMP is up until the repeat arrives - up to 100 s later.  That is a candidate
for why a restarted ITS takes so long to reconnect.

`patches/linux-ncp-ready.patch` supports the reading: it was written to
accept a flag-word-only datagram and its comment says "the patched H316
repeats it once a second".  The host side matches that intent; the IMP side
does not deliver it.

Checked against the zoo's own tree: `h316_hi.c` is byte-identical between
`run/ext/open-simh/H316` and the NCC copy, so this is not a stale checkout -
the 1,000,000 threshold comes from the zoo's own `patches/h316-udp.patch`,
which added the repeat with the "about once a second" comment.  The KL10
AN20 interface (patch 0004) calls the IMP stale after 60 s without a packet,
so with a 100 s repeat that line would flap between ready and not-ready.

Unproven link in the chain: whether ITS's MIT interface gates its first
transmit on the IMP-ready bit (IMPR is defined and tested in kx10_imp.c but
the path that sets it has not been traced), and how long ITS actually waits
after a restart.  Fix, if confirmed: threshold 10,000 ticks (1e6/rtc_interval)
or count RTC services, behind a #define; and send the ready datagram when a
host link comes up, which makes reconnects instant regardless of the timer.
Note: `~/Documents/x5/arpanet2/notes/READY-REPEAT-AND-ITS-RECONNECT.txt`.
