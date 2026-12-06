# NCC virtual panel

A separate program that draws the BBN Network Control Center's front panel —
the 32 lamps and 16 switches — above a mockup of the Honeywell 316 front
panel, with the log printer's output beside them on a sheet of yellowed paper.

The 316 half is a mockup: its controls are drawn from photographs of the
desk-case machine and are not wired to the simulator.  The NCC half is live.

## Running

1. Start the simulator with the panel configuration (from `ncc/work/run`):

       ../sim/open-simh-ncc/BIN/h316 ncc-panel.ini

   That file sets `SET REMOTE TELNET=1025` (a console for manual use) and
   `ATTACH TTY1 1026` (the log printer), so both are on localhost.

2. Start the panel:

       /usr/bin/python3 ncc/panel/panel.py

   Use the **system** python: its Tk has Xft and can see Swiss 721 and
   Teletype33.  The Hermes/venv python's Tk cannot.

   `NCC_PANEL_SIZE=900x506` changes the window size (default `2048x1152`,
   16:9).  The panel starts fullscreen with no window decorations, 16:9
   content letterboxed inside it - what a dedicated exhibit display wants.
   F11 toggles between fullscreen and a window on the desktop; Escape closes
   it.  `NCC_PANEL_FULLSCREEN=0` starts it windowed.

## Window and scaling

The instrument and the printer always keep a 16:9 layout and scale with the
window.  The window may be resized freely; when its shape is not 16:9 the
root's black background shows as bars at the sides (window too wide) or above
and below (window too tall), and the content stays 16:9 inside them.

Scaling only works if redraws are cheap.  Every font measurement costs about
10 ms on this X server, so the panel measures the lamp labels and the legend
size once per size and caches the result; without that cache a redraw took
0.4 s and the window manager's resize events were starved (the window grew
while its contents stayed at the old size).

## What is live and what is not

- 32 lamps: live from the NCC lamp register.  They only change when the
  simulator's data changes; the panel has no animation of its own.  The NCC
  program flashes a lamp by toggling its own bit, and that arrives as data.
  Normally the lamps are IMP 1-32, named on white paper labels beside them
  (UCLA, SRI, ... from the old arpanet/mini topology); switches 3 and 4 page
  them to the minus/plus directions of the lines, and switch 2 is the lamp
  test.  The program writes each 16-lamp word most-significant bit first
  (IMP 1 = bit 15); the panel mirrors each half when it reads the status
  file, so lamp n is IMP n.  Measured: IMP 5 lights bit 11.
- 16 switches: live.  Active low, up = bit clear, all off = 177777.  The map
  is in the source: switches 1-5 are CLEAR, LTEST, LINEM, LINEP, BUZZ; 6-8 are
  FREZT, FRZP, FRZP1; 9-15 spare; 16 is BANK.
- Switch 16 (BANK) is panel-local: it selects lamps 33-64.  NCC 52 has only
  32 IMPs, so the second bank is dark.  Bit 12 (unused by the program) rides
  with it; bit 15 would be SFRZP1, which would stop the log printer.
- Alarm: the panel rings the bell while the NCC alarm bit is 1 and repeats it
  once a second; switch 1 (CLEAR) silences it.

## Printer

The right-hand pane is the TTY1 stream on yellowed paper in black typewriter
letters.  The stream is formatted a whole line at a time: a carriage return
becomes a newline, a form feed becomes a page break, DEL padding and other
control codes are dropped, and the telnet connection banners are filtered
out.  A partial line is held until its terminator arrives, so a CRLF split
across two TCP reads does not become two newlines (that made the log read
double-spaced).  2000 lines are kept.

## How the panel gets its data

Polling the SCP does not work: the remote console pauses the simulator for
one command at a time, and text sent to a running machine lands on the NCC's
own DDT console (it crashed the machine once).  Instead the NCC device in the
simulator publishes its registers to a small file and reads the switch word
back from another, ten times a second:

    /tmp/ncc-panel.status   LAMPS <octal>, SW <octal>, ALARM <0/1>
    /tmp/ncc-panel.cmd      SW <octal>

Both are replaced atomically (write + rename), so the panel never reads a
half-written file.  The printer still arrives over telnet (port 1026), and
the simulator keeps the remote console on 1025 for manual use.

## Fonts

The instrument labels use Swiss 721 Bold BT and the printer pane Teletype33.
Teletype33 is free and ships in `panel/fonts/`.  Swiss 721 is a commercial
Bitstream face and is not redistributed here; install it from your own copy.
Put both in `~/.local/share/fonts` and run `fc-cache`; the panel looks them
up by name.  Without Swiss 721 it falls back to the system sans for the
labels and keeps Teletype33 for the printer.

## Files

    panel.py                 the whole program
    fonts/                   optional local font copies (not tracked)
    ../work/run/ncc-panel.ini  simulator configuration with the telnet ports


## Lamps, labels and the 316's A register

- Lamps are dark yellow when unlit and bright yellow when lit.  The lamp word
  is `ITAB XOR (TOFI AND TOFW)`: the NCC flags every IMP whose state changed
  since the last CLEAR, so at power-up all 32 undriven lines flash together.
  A real operator presses CLEAR to acknowledge; the panel does it for the
  exhibit 15 s after it has data and then every `NCC_PANEL_AUTOCLEAR` seconds
  (default 30, 0 disables), which keeps dead lamps dark and live ones steady.
- The 32 node names use the same face and size as the front-panel lettering
  (the switch legends), and their white plates are measured from that font.
- The 316's sixteen illuminated data buttons show the CPU's A register, most
  significant bit on button 1, as pressing REGISTER A does on the real
  machine.  The device publishes A in the status file once per 100 ms; the
  panel recolours the sixteen button rectangles in place, so a live A costs
  almost no CPU (a full canvas redraw cost half a Zero 2 core).

## Switches and the bank

All sixteen switches are clickable.  A pressed switch clears its own bit in
the switch register (active low): CLEAR = 177776, LTEST = 177775, FREZT =
157777, BANK = 167777.  The periodic CLEAR pulse rewrites the register from
the same helper, so it never undoes a switch the operator has set.

Switch 16 (BANK) is panel-local on bit 12 and shifts the display to the upper
bank: lamps 33-64, for which NCC 52 has no data, so they stay dark, and the
node labels become the 1973 map's sites for those IMP numbers in red
(FNWC, LBL, UCSD, HAWAII, RML, NORSAR, LONDON, TYMSHARE, MIT-44, RCC; the rest
of 33-64 are blank).
