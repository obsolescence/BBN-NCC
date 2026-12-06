#!/usr/bin/env python3
"""NCC virtual front panel -- BBN Network Control Center, NCC 52 (5 Nov 1971).

Draws the NCC's 32-lamp / 16-switch panel above a mockup of the Honeywell 316
front panel, with the log printer's output beside them on yellowed paper.

The panel is a separate program.  Two channels:

  - The log printer: TTY1 is attached to telnet port 1026 and the panel reads
    that stream (with minimal telnet negotiation).
  - The panel registers: the NCC device publishes lamps, switch word and alarm
    to /tmp/ncc-panel.status ten times a second and reads the switch word back
    from /tmp/ncc-panel.cmd.  Polling the SCP instead does not work: the remote
    console pauses the simulator for one command at a time, and text sent to a
    running machine lands on the NCC's own DDT console (it crashed the machine
    once).  The file is deterministic and cannot touch the console.

The lamps only ever change when the simulator's lamp register changes: there
is no animation in the panel.  Flashing on a real outage is the NCC program
toggling its own lamp bits, and that arrives as data like any other change.

Lamp and switch maps, from the NCC 52 program (see first-plan.md section 14):

  Lamps, 32 bits of device NCC (030 = lamps 0-15, 031 = lamps 16-31).  Drawn
  in four columns of eight, lamp n = IMP n.  The names beside the lamps are
  the ARPANET node names for IMP 1-32 (old arpanet/mini topology).

  NCC 52 writes each lamp word most-significant bit first: IMP 1 is bit 15
  of the first word and IMP 16 is bit 0 (SET1/SET0 build their masks from
  the sign bit down).  read_status() therefore mirrors each 16-bit half, so
  lamp n is IMP n here as well.  Measured on the emulator: IMP 5 lights bit
  11 of the word, IMP 6 lights bit 10.

  Switches, active low (up = bit clear, all off = 177777):
      1 SCLEAR   2 SLTEST   3 SLINEM   4 SLINEP   5 SBUZZ
      6 SFREZT   7 SFRZP    8 SFRZP1   9-15 spare
      16 BANK: panel-local level shift, lamps 33-64.  Bit 12 (unused by
         NCC 52) rides with it; bit 15 would be SFRZP1, which would stop
         the log printer.

The 316 half is a mockup only, drawn from photographs of the desk-case
machine; its controls are not wired to the simulator.

Fonts: the instrument labels use Swiss 721 (bundled in fonts/ as
"Swiss 721 Bold BT.ttf"); the printer pane uses Teletype33 when installed,
falling back to a monospace face.  Run with the system python (/usr/bin/
python3): its Tk has Xft and can see these fonts.  Keys: Escape quits; F11
toggles fullscreen.  The panel starts fullscreen (it is an exhibit piece);
NCC_PANEL_FULLSCREEN=0 starts it as a window on the desktop.
"""

import os
import queue
import select
import socket
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont

# ---------------------------------------------------------------- constants

HOST = "127.0.0.1"
PRN_PORT = int(os.environ.get("NCC_PANEL_PRN_PORT", "1026"))
STATUS_FILE = os.environ.get("NCC_PANEL_STATUS", "/tmp/ncc-panel.status")
CMD_FILE = os.environ.get("NCC_PANEL_CMD", "/tmp/ncc-panel.cmd")
POLL_S = 0.10                       # status file poll interval

BG = "#2A1810"                      # very dark brown, whole window
PANEL = "#3A2418"                   # raised panel faces
EDGE = "#1E120A"
DIM = "#A98F6A"
CREAM = "#E6D3B3"
LABEL = "#F2EAD3"                   # slightly yellowed white, lamp names
BRASS = "#8A6B45"
BRASS_LIGHT = "#C9A46A"
LAMP_ON = "#FFD84A"                  # bright yellow, lit
LAMP_OFF = "#4A3A10"                 # dark yellow, unlit
BTN = "#C9B48F"
BTN_TXT = "#2A1810"
PAPER = "#F3E9C8"                   # slightly yellowed paper
INK = "#1A1206"                     # printer ink
LABLPAPER = "#F7F3E6"               # white label paper for node names
RED = "#B0201A"                     # bank 2 labels (no data in NCC 52)

SWITCHES = [
    ("CLEAR", 0), ("LTEST", 1), ("LINEM", 2), ("LINEP", 3),
    ("BUZZ", 4), ("FREZT", 13), ("FRZP", 14), ("FRZP1", 15),
    ("", 5), ("", 6), ("", 7), ("", 8),
    ("", 9), ("", 10), ("", 11), ("BANK", 12),
]
BANK_SWITCH = 15

H316_LEGENDS = ["T1", "T2", "T3", "T4", "F", "I", "A", "C",
                "PI", "ML", "EA", "DP", "MP", "P"]

# IMP number -> node name, from the old arpanet/mini topology (input.txt).
# IMP 1-32 are the 32 lamps; 15 and 21 were not used.
# Bank 2 (IMPs 33-64) is the panel's level shift: NCC 52 has no data for it, so
# its lamps stay dark, but the labels name the sites the 1973 map knows.
NODE_NAMES2 = [
    "FNWC", "LBL", "UCSD", "HAWAII", "RML", "", "", "", "NORSAR", "LONDON",
    "TYMSHARE", "MIT-44", "", "", "", "", "RCC", "",
    "", "", "", "", "", "", "", "", "", "", "", "", "", "",
]
NODE_NAMES = [
    "UCLA", "SRI", "UCSB", "UTAH", "BBN", "MIT", "RAND", "SDC",
    "HARVARD", "LINCOLN", "STANFORD", "ILLINOIS", "CASE", "CARNEGIE", "",
    "AMES", "MITRE", "RADC", "NBS", "ETAC", "",
    "USC-ISI", "USC", "GWC", "DOCB", "SDAC", "BELVOIR", "ARPA",
    "ABERDEEN", "BBN2", "CCA", "XEROX",
]


def mirror16(v):
    """Reverse the 16 lamp bits of one lamp word.

    NCC 52 numbers the lamps from the sign bit down (see the map above), so
    the register arrives with IMP 1 at bit 15.  The panel draws lamp n from
    bit n-1; mirroring each half keeps lamp n = IMP n.
    """
    out = 0
    for b in range(16):
        if v & (1 << b):
            out |= 1 << (15 - b)
    return out


def pick_fonts(root):
    """Return (instrument family, printer family)."""
    fams = set(tkfont.families(root))
    ui = "DejaVu Sans"
    for f in ("Swis721 BT", "Swis721 Blk BT", "Nimbus Sans", "DejaVu Sans"):
        if f in fams:
            ui = f
            break
    else:
        print("panel: Swiss 721 not installed; using", ui, file=sys.stderr)
    prn = "Courier"
    for f in ("Teletype33", "TELETYPE 1945-1985", "Nimbus Mono PS",
              "DejaVu Sans Mono", "Courier"):
        if f in fams:
            prn = f
            break
    return ui, prn


# ------------------------------------------------------------ telnet filter

class TelnetFilter:
    """Strip telnet IAC sequences from a byte stream and answer negotiations."""

    def __init__(self):
        self.state = 0                      # 0 data, 1 IAC, 2 option, 3 SB, 4 SB-IAC
        self.cmd = 0
        self.reply = bytearray()

    def feed(self, data):
        out = bytearray()
        self.reply = bytearray()
        for b in data:
            if self.state == 0:
                if b == 0xFF:
                    self.state = 1
                else:
                    out.append(b)
            elif self.state == 1:
                if b == 0xFF:
                    out.append(0xFF)
                    self.state = 0
                elif b in (0xFB, 0xFC, 0xFD, 0xFE):
                    self.cmd = b
                    self.state = 2
                elif b == 0xFA:
                    self.state = 3
                else:
                    self.state = 0
            elif self.state == 2:
                opt = b
                if self.cmd == 0xFB:            # WILL -> DO
                    self.reply += bytes([0xFF, 0xFD, opt])
                elif self.cmd == 0xFD:          # DO -> WONT
                    self.reply += bytes([0xFF, 0xFC, opt])
                elif self.cmd == 0xFC:          # WONT -> DONT
                    self.reply += bytes([0xFF, 0xFE, opt])
                elif self.cmd == 0xFE:          # DONT -> WONT
                    self.reply += bytes([0xFF, 0xFC, opt])
                self.state = 0
            elif self.state == 3:
                if b == 0xFF:
                    self.state = 4
            elif self.state == 4:
                self.state = 0 if b == 0xF0 else 3
        return bytes(out)


def format_line(line):
    """One printer line: uppercase, control codes dropped, banners removed.
    Returns None for lines that are not printer output."""
    if line.startswith("Connected to the H316 simulator"):
        return None
    if line.startswith("Disconnected from the H316 simulator"):
        return None
    buf = []
    for ch in line:
        o = ord(ch)
        if o == 0x0C:                       # form feed: page break
            buf.append("\n")
            continue
        if o < 0x20 or o == 0x7F:
            continue
        buf.append(ch.upper())
    return "".join(buf)


class PrinterFormat:
    """Line-buffer the printer stream.

    TCP reads split where they like, including between the CR and the LF of
    one line ending.  Formatting each read on its own turns such a split into
    two newlines and the log reads double-spaced.  Hold the partial line
    until its terminator arrives.
    """

    def __init__(self):
        self.buf = ""

    def feed(self, data):
        self.buf += data.decode("latin-1")
        out = []
        while True:
            positions = [p for p in (self.buf.find("\r"), self.buf.find("\n"))
                         if p >= 0]
            if not positions:
                break
            i = min(positions)
            if self.buf[i] == "\r" and i == len(self.buf) - 1:
                break                       # may be the first half of CRLF
            line = self.buf[:i]
            j = i + 1
            if self.buf[i] == "\r" and j < len(self.buf) and self.buf[j] == "\n":
                j += 1
            self.buf = self.buf[j:]
            text = format_line(line)
            if text is not None:
                out.append(text)
        return "".join(t + "\n" for t in out)


# --------------------------------------------------------------- networking

class Net(threading.Thread):
    def __init__(self, q):
        super().__init__(daemon=True)
        self.q = q
        self._sw = None
        self._lock = threading.Lock()
        self.fmt = PrinterFormat()

    def set_sw(self, word):
        with self._lock:
            self._sw = word

    def run(self):
        f_prn = TelnetFilter()
        prn = None
        last = 0.0
        last_conn = 0.0
        while True:
            now = time.time()
            if prn is None and now - last_conn > 2.0:
                last_conn = now
                try:
                    prn = socket.create_connection((HOST, PRN_PORT), timeout=2)
                    prn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    f_prn = TelnetFilter()
                except OSError:
                    prn = None

            if prn is not None:
                r, _, _ = select.select([prn], [], [], 0.05)
            else:
                r = []
                time.sleep(0.05)

            if prn is not None and prn in r:
                try:
                    data = prn.recv(8192)
                except OSError:
                    data = b""
                if data:
                    text = self.fmt.feed(f_prn.feed(data))
                    if f_prn.reply:
                        try:
                            prn.sendall(f_prn.reply)
                        except OSError:
                            pass
                    if text:
                        self.q.put(("print", text))
                else:
                    try:
                        prn.close()
                    except OSError:
                        pass
                    prn = None

            now = time.time()
            if now - last >= POLL_S:
                last = now
                state = self.read_status()
                if state is not None:
                    self.q.put(("state",) + state)
                self.q.put(("status", state is not None, prn is not None))
                with self._lock:
                    sw = self._sw
                    self._sw = None
                if sw is not None:
                    self.write_cmd(sw)

    # ------------------------------------------------------------- status

    @staticmethod
    def read_status():
        try:
            with open(STATUS_FILE, "r") as f:
                text = f.read()
        except OSError:
            return None
        lamps = sw = None
        alarm = 0
        reg_a = 0
        for line in text.splitlines():
            parts = line.split()
            if len(parts) != 2:
                continue
            try:
                if parts[0] == "LAMPS":
                    word = int(parts[1], 8)
                    lamps = (mirror16(word & 0xFFFF) |
                             (mirror16((word >> 16) & 0xFFFF) << 16))
                elif parts[0] == "SW":
                    sw = int(parts[1], 8)
                elif parts[0] == "ALARM":
                    alarm = int(parts[1])
                elif parts[0] == "A":
                    reg_a = int(parts[1], 8)
            except ValueError:
                return None
        if lamps is None or sw is None:
            return None
        return (lamps, sw, alarm, reg_a)

    @staticmethod
    def write_cmd(word):
        tmp = CMD_FILE + ".tmp"
        try:
            with open(tmp, "w") as f:
                f.write("SW %06o\n" % word)
            os.replace(tmp, CMD_FILE)
        except OSError:
            pass


# ------------------------------------------------------------------ the UI

class Panel:
    def __init__(self, root):
        self.root = root
        root.title("NCC - BBN Network Control Center (NCC 52, 5 Nov 1971)")
        size = os.environ.get("NCC_PANEL_SIZE", "2048x1152")
        try:
            bw, bh = (int(v) for v in size.lower().split("x"))
        except ValueError:
            bw, bh = 2048, 1152
        self.base_size = (bw, bh)
        # Fullscreen by default: this is an exhibit panel.  NCC_PANEL_FULLSCREEN=0
        # starts windowed (handy when working on it at a desktop), and F11
        # toggles either way at any time.
        self.fullscreen = os.environ.get("NCC_PANEL_FULLSCREEN", "1") not in ("", "0")
        root.attributes("-fullscreen", self.fullscreen)
        if not self.fullscreen:
            root.geometry("%dx%d+0+0" % (bw, bh))
        root.minsize(640, 360)
        root.configure(bg="#000000")        # letterbox bars
        root.bind("<Escape>", lambda e: root.destroy())
        root.bind("<F11>", self.toggle_fullscreen)

        self.lamps = 0
        self.alarm = 0
        self.reg_a = 0
        # The NCC flags every IMP that changed state since the last CLEAR,
        # so at power-up all 32 lines flash until an operator presses CLEAR.
        # The panel presses it once shortly after it has data and then every
        # NCC_PANEL_AUTOCLEAR seconds (0 disables), which keeps the dead
        # lamps dark and the live ones steady, as a real operator would.
        try:
            self.clear_delay = float(os.environ.get("NCC_PANEL_AUTOCLEAR", "30"))
        except ValueError:
            self.clear_delay = 30.0
        self._clear_at = None
        self.sw_state = [False] * 16
        self.bank = False
        self.panel_ok = False
        self.prn_ok = False
        self.last_bell = 0.0
        self.cap = 10
        self.text_size = 0
        self.text_fit_width = 0
        self._redraw_job = None
        self._relayout_job = None
        self._last_size = (0, 0)
        self._lbl_cache = {}
        self._hfs_key = None

        self.ui, self.prn = pick_fonts(root)

        # The instrument + printer live in a 16:9 content frame.  Whatever
        # aspect the window takes, the frame keeps 16:9 and the root's black
        # background shows as bars above and below (or at the sides).
        self.content = tk.Frame(root, bg=BG, highlightthickness=0, bd=0)
        self.content.place(x=0, y=0, width=bw, height=bh)

        self.canvas = tk.Canvas(self.content, bg=BG, highlightthickness=0, bd=0)
        self.canvas.place(x=0, y=0, relwidth=0.54, relheight=1.0)

        self.right = tk.Frame(self.content, bg=BG)
        self.right.place(relx=0.54, y=0, relwidth=0.46, relheight=1.0)
        right = self.right
        self.text = tk.Text(right, bg=PAPER, fg=INK, insertbackground=INK,
                            selectbackground="#D8C9A0", selectforeground=INK,
                            relief="flat", bd=0, wrap="none", padx=8, pady=6,
                            width=1, height=1,
                            highlightthickness=0, state="disabled")
        sb = tk.Scrollbar(right, command=self.text.yview, width=10,
                          bg="#C9B98F", troughcolor=PAPER,
                          activebackground=BRASS, highlightthickness=0, bd=0)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

        self.canvas.bind("<Configure>", self.schedule_redraw)
        self.text.bind("<Configure>", self.on_text_configure)
        self.root.bind("<Configure>", self.schedule_relayout)

        self.q = queue.Queue()
        self.net = Net(self.q)
        self.net.start()
        Net.write_cmd(0xFFFF)          # switches down = all off, active low

        self.root.update_idletasks()
        self.relayout()
        self.redraw()
        self.pump()
        # labwc/Xwayland can drop the request even after the first re-assert,
        # so try a few times while the panel is meant to be fullscreen.
        for delay in (250, 1200, 2500):
            self.root.after(delay, self._apply_fullscreen)

    # ------------------------------------------------------------ plumbing

    def schedule_relayout(self, _event=None):
        if self._relayout_job:
            self.root.after_cancel(self._relayout_job)
        self._relayout_job = self.root.after(120, self.relayout)

    def relayout(self):
        """Centre a 16:9 content frame in the window; the rest is letterbox."""
        self._relayout_job = None
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        if w < 20 or h < 20:
            return
        if w * 9 >= h * 16:                 # wider than 16:9: side bars
            ch = h
            cw = h * 16 // 9
        else:                               # taller: top and bottom bars
            cw = w
            ch = w * 9 // 16
        x = (w - cw) // 2
        y = (h - ch) // 2
        self.content.place_configure(x=x, y=y, width=cw, height=ch)

    def schedule_redraw(self, _event=None):
        if self._redraw_job:
            self.root.after_cancel(self._redraw_job)
        self._redraw_job = self.root.after(80, self.redraw)

    def on_text_configure(self, event):
        self.fit_text(event.width)

    def fit_text(self, width):
        ref = "IMP 5: MODEM 1 CONNECTED TO IMP 0"
        size = 6
        for candidate in range(9, 4, -1):
            f = tkfont.Font(family=self.prn, size=candidate)
            if f.measure(ref) <= int(width * 0.72):
                size = candidate
                break
        if size != self.text_size:
            self.text_size = size
            self.text.configure(font=(self.prn, size))

    def pump(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "state":
                    _, lamps, sw, alarm, reg_a = msg
                    changed = (lamps != self.lamps or alarm != self.alarm)
                    a_changed = reg_a != self.reg_a
                    self.lamps = lamps
                    self.alarm = alarm
                    self.reg_a = reg_a
                    if alarm and self.last_bell == 0.0:
                        self.root.bell()
                        self.last_bell = time.time()
                    if changed:
                        self.redraw()
                    elif a_changed:
                        self.update_areg()
                elif kind == "print":
                    self.insert_print(msg[1])
                elif kind == "status":
                    _, panel_ok, prn_ok = msg
                    if panel_ok != self.panel_ok or prn_ok != self.prn_ok:
                        self.panel_ok, self.prn_ok = panel_ok, prn_ok
                        self.redraw()
        except queue.Empty:
            pass

        # The NCC flags every IMP whose state changed since the last CLEAR.
        # At power-up that is all 32 undriven lines at once, so every dead
        # lamp flashes; a real operator presses CLEAR to acknowledge.  Do it
        # once, a few seconds after the panel has data, so the dead lamps
        # stay dark and only later changes blink.
        if self.panel_ok and self._clear_at is None and self.clear_delay > 0:
            self._clear_at = time.time() + 15.0
        if (self._clear_at is not None and time.time() >= self._clear_at):
            self._clear_at = time.time() + self.clear_delay
            self.pulse_clear()

        if self.alarm:
            now = time.time()
            if now - self.last_bell >= 1.0:
                self.root.bell()
                self.last_bell = now
        else:
            self.last_bell = 0.0

        w = self.text.winfo_width()
        if w > 20 and w != self.text_fit_width:
            self.text_fit_width = w
            self.fit_text(w)

        # The window manager can resize the toplevel without Tk resizing its
        # inner frame, so a <Configure> binding is not enough: poll the size.
        size = (self.root.winfo_width(), self.root.winfo_height())
        if size != self._last_size:
            self._last_size = size
            self.relayout()

        self.root.after(50, self.pump)

    def update_areg(self):
        """Recolour the 316 data buttons for the A register.

        A whole-canvas redraw at 10 Hz cost about half a Zero 2 core; sixteen
        itemconfigure calls cost almost nothing."""
        on, off = LAMP_ON, BTN
        for i in range(16):
            self.canvas.itemconfigure("areg%d" % i,
                                      fill=on if (self.reg_a >> (15 - i)) & 1 else off)

    def insert_print(self, text):
        t = self.text
        t.configure(state="normal")
        t.insert("end", text)
        lines = int(t.index("end-1c").split(".")[0])
        if lines > 2000:
            t.delete("1.0", "%d.0" % (lines - 2000))
        t.see("end")
        t.configure(state="disabled")

    # ---------------------------------------------------------- interaction

    def _apply_fullscreen(self):
        """Set (or clear) fullscreen.  Called again shortly after the window
        is mapped: on labwc/Xwayland the request made before mapping is
        dropped, and the panel then sits in a small decorated window."""
        self.root.attributes("-fullscreen", self.fullscreen)
        if not self.fullscreen:
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            bw, bh = self.base_size
            w, h = min(bw, int(sw * 0.9)), min(bh, int(sh * 0.9))
            self.root.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, (sh - h) // 2))

    def toggle_fullscreen(self, _event=None):
        self.fullscreen = not self.fullscreen
        self._apply_fullscreen()
        return "break"

    def switch_word(self):
        """The switch register, active low: a pressed switch clears its bit."""
        word = 0xFFFF
        for j, (_label, bit) in enumerate(SWITCHES):
            if self.sw_state[j]:
                word &= ~(1 << bit)
        return word

    def pulse_clear(self):
        """Momentarily press CLEAR (switch 1, active low), then release."""
        Net.write_cmd(self.switch_word() & ~1)
        self.root.after(500, lambda: Net.write_cmd(self.switch_word()))

    def toggle(self, i):
        self.sw_state[i] = not self.sw_state[i]
        if i == BANK_SWITCH:
            self.bank = self.sw_state[i]
        self.net.set_sw(self.switch_word())
        self.redraw()

    # ------------------------------------------------------------- drawing

    def redraw(self, _event=None):
        self._redraw_job = None
        c = self.canvas
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 20 or h < 20:
            return
        c.delete("all")
        self.cap = max(6, int(h * 0.0104))
        gap = max(4, int(min(w, h) * 0.012))
        split = int(h * 0.54)
        # One legend size for the NCC switches and the H316 controls, fitted
        # to the tightest H316 row (MSTR, START) at this width.  A font
        # measure costs about 10 ms on this X server, so cache by slot width.
        slot = w * 0.96 / 15.0
        key = int(slot)
        if self._hfs_key != key:
            self._hfs_key = key
            self.hfs = 4
            for candidate in range(7, 3, -1):
                f = tkfont.Font(family=self.ui, size=candidate)
                if (f.measure("MSTR") <= slot * 0.86 - 3
                        and f.measure("START") <= slot * 0.92 - 3):
                    self.hfs = candidate
                    break
        self.draw_ncc(gap, gap, w - 2 * gap, split - 2 * gap)
        self.draw_h316(gap, split + gap, w - 2 * gap, h - split - 2 * gap)
        # Tk defers canvas painting to idle; with the pump's timers running the
        # paint can be starved and the window stays blank.  Flush it now.
        self.canvas.update_idletasks()

    def draw_ncc(self, x, y, w, h):
        c = self.canvas
        c.create_rectangle(x, y, x + w, y + h, fill=PANEL, outline=EDGE, width=2)

        # 32 lamps, four columns of eight, column-major.  Lamp n = IMP n,
        # with the node name beside it.
        lx0 = x + w * 0.035
        ly0 = y + h * 0.025
        lw, lh = w * 0.93, h * 0.515
        cell_w = lw / 4
        cell_h = lh / 8
        r = min(cell_w, cell_h) * 0.30
        # Node names on the white labels use the same face and size as the
        # front-panel lettering (the switch legends, sized in redraw), so the
        # labels grow with it.
        lbl_size = self.hfs
        ent = self._lbl_cache.get(lbl_size)
        if ent is None:
            f = tkfont.Font(family=self.ui, size=lbl_size)
            ent = (f,
                   max(f.measure(n) for n in NODE_NAMES if n) + 6,
                   f.metrics("linespace") + 2)
            if len(self._lbl_cache) > 40:
                self._lbl_cache.clear()
            self._lbl_cache[lbl_size] = ent
        lbl_font, lbl_w, lbl_h = ent

        # black dividers between the four lamp columns
        for k in (1, 2, 3):
            sx = lx0 + lw * k / 4
            c.create_line(sx, ly0 - h * 0.012, sx, ly0 + lh + h * 0.012,
                          fill="#000000", width=2)

        for i in range(32):
            col, row = divmod(i, 8)
            cx = lx0 + cell_w * (col + 0.5)
            cy = ly0 + cell_h * (row + 0.5)
            lx = cx - cell_w * 0.17
            on = (not self.bank) and bool((self.lamps >> i) & 1)
            c.create_oval(lx - r - 1, cy - r - 1, lx + r + 1, cy + r + 1,
                          fill=EDGE, outline="")
            c.create_oval(lx - r, cy - r, lx + r, cy + r,
                          fill=LAMP_ON if on else LAMP_OFF,
                          outline="#120B06")
            if on:
                c.create_oval(lx - r * 0.5, cy - r * 0.55,
                              lx - r * 0.1, cy - r * 0.15,
                              fill="#FFF4C2", outline="")
            name = NODE_NAMES2[i] if self.bank else NODE_NAMES[i]
            if name:
                tx = lx + r + cell_w * 0.05
                c.create_rectangle(tx - 2, cy - lbl_h / 2,
                                   tx + lbl_w, cy + lbl_h / 2,
                                   fill=LABLPAPER, outline="#C9B98F")
                c.create_text(tx + (lbl_w - 2) / 2, cy, text=name,
                              anchor="center", fill=RED if self.bank else INK,
                              font=lbl_font)

        # 16 switches, two rows of eight.
        sx0, sy0 = x + w * 0.04, y + h * 0.565
        sw, sh = w * 0.92, h * 0.255
        for i in range(16):
            row, col = divmod(i, 8)
            cx = sx0 + sw * (col + 0.5) / 8
            cy = sy0 + sh * (row + 0.5) / 2
            bw, bh = sw / 8 * 0.56, sh / 2 * 0.56
            tag = "sw%d" % i
            c.create_rectangle(cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2,
                               fill="#33200F", outline=EDGE, tags=tag)
            on = self.sw_state[i]
            ly = cy - bh * 0.18 if on else cy + bh * 0.18
            c.create_line(cx, cy + bh * 0.28, cx, ly,
                          fill=BRASS_LIGHT if on else BRASS, width=3, tags=tag)
            c.create_oval(cx - bh * 0.13, ly - bh * 0.13,
                          cx + bh * 0.13, ly + bh * 0.13,
                          fill=BRASS_LIGHT if on else BRASS,
                          outline="#120B06", tags=tag)
            label = SWITCHES[i][0]
            if label:
                c.create_text(cx, cy + bh * 0.55, text=label, fill=CREAM,
                              font=(self.ui, self.hfs),
                              anchor="n", tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda _e, i=i: self.toggle(i))

        # Nameplate at the bottom of the panel, left-aligned.
        c.create_text(x + w * 0.025, y + h * 0.885, text="NETWORK CONTROL CENTER",
                      anchor="w", fill=CREAM,
                      font=(self.ui, self.cap, "bold"))
        c.create_text(x + w * 0.025, y + h * 0.945, text="NCC 52   5 NOV 1971",
                      anchor="w", fill=DIM,
                      font=(self.ui, max(5, int(self.cap * 0.62))))

    def draw_h316(self, x, y, w, h):
        c = self.canvas
        c.create_rectangle(x, y, x + w, y + h, fill=PANEL, outline=EDGE, width=2)

        c.create_text(x + w * 0.025, y + max(2, int(h * 0.012)),
                      text="HONEYWELL 316", anchor="nw", fill=CREAM,
                      font=(self.ui, self.cap, "bold"))
        # Legend size shared with the NCC switches (set in redraw).
        row_w = w * 0.96
        slot = row_w / 15.0
        hfs = self.hfs

        # Lamp row: T1 T2 T3 T4 F I A C PI ML EA DP MP P.
        lx0, lw = x + w * 0.05, w * 0.90
        ly = y + h * 0.255
        r = min(lw / len(H316_LEGENDS), h * 0.075) * 0.28
        for i, lab in enumerate(H316_LEGENDS):
            cx = lx0 + lw * (i + 0.5) / len(H316_LEGENDS)
            c.create_text(cx, ly - r * 2.4, text=lab, fill=CREAM,
                          font=(self.ui, hfs))
            c.create_oval(cx - r, ly - r, cx + r, ly + r,
                          fill=LAMP_OFF, outline="#120B06")

        # Data entry buttons: 1-16 with the group legends, then CLEAR.
        bx0, bw = x + w * 0.055, w * 0.79
        by = y + h * 0.505
        bh = h * 0.10
        n = 16
        for i in range(n):
            cx = bx0 + bw * (i + 0.5) / n
            # On a 316 the data entry buttons are illuminated: pressing
            # REGISTER A displays the A register through them.  We show A
            # always, most significant bit on button 1.
            lit = bool((self.reg_a >> (15 - i)) & 1)
            c.create_rectangle(cx - bw / n * 0.34, by - bh / 2,
                               cx + bw / n * 0.34, by + bh / 2,
                               fill=LAMP_ON if lit else BTN, outline=EDGE,
                               tags=("areg%d" % i,))
            c.create_text(cx, by, text=str(i + 1), fill=BTN_TXT,
                          font=(self.ui, hfs))
        c.create_rectangle(x + w * 0.865, by - bh / 2, x + w * 0.965, by + bh / 2,
                           fill=BTN, outline=EDGE)
        c.create_text(x + w * 0.915, by, text="CLEAR", fill=BTN_TXT,
                      font=(self.ui, hfs))

        gy = by + bh * 0.95
        for name, a, b in (("F", 0, 0), ("T", 1, 3), ("OP", 4, 6),
                           ("S", 7, 9), ("ADDRESS", 10, 15)):
            ca = bx0 + bw * (a + 0.5) / n
            cb = bx0 + bw * (b + 0.5) / n
            c.create_text((ca + cb) / 2, gy, text=name, fill=DIM,
                          font=(self.ui, hfs))

        # Control row: power, sense 1-4, register buttons, MSTR/FETCH/P+1,
        # MA, START.  Layout only; nothing here is wired.
        items = [("t", "PWR"), ("t", "S1"), ("t", "S2"), ("t", "S3"),
                 ("t", "S4"), ("b", "A"), ("b", "B"), ("b", "OP"),
                 ("b", "P/Y"), ("b", "M"), ("b", "MSTR"), ("b", "FCH"),
                 ("b", "P1"), ("t", "MA"), ("b", "START")]
        cy = y + h * 0.828
        cx0 = x + w * 0.02
        reg_cx = cx0 + slot * 7.5
        c.create_text(reg_cx, cy - h * 0.100, text="REGISTER", fill=CREAM,
                      font=(self.ui, hfs))
        for idx, (kind, label) in enumerate(items):
            cx = cx0 + slot * (idx + 0.5)
            if kind == "t":
                bw2, bh2 = slot * 0.30, h * 0.050
                c.create_rectangle(cx - bw2 / 2, cy - bh2 / 2,
                                   cx + bw2 / 2, cy + bh2 / 2,
                                   fill="#33200F", outline=EDGE)
                c.create_line(cx, cy + bh2 * 0.30, cx, cy + bh2 * 0.05,
                              fill=BRASS, width=2)
                c.create_oval(cx - bh2 * 0.16, cy - bh2 * 0.02,
                              cx + bh2 * 0.16, cy + bh2 * 0.30,
                              fill=BRASS, outline="#120B06")
                c.create_text(cx, cy + bh2 * 0.80, text=label, fill=DIM,
                              font=(self.ui, hfs),
                              anchor="n")
            elif kind == "b":
                bw2 = slot * (1.15 if label == "START" else 0.86)
                bh2 = h * 0.070
                c.create_rectangle(cx - bw2 / 2, cy - bh2 / 2,
                                   cx + bw2 / 2, cy + bh2 / 2,
                                   fill=BTN, outline=EDGE)
                c.create_text(cx, cy, text=label, fill=BTN_TXT,
                              font=(self.ui, hfs))

def main():
    root = tk.Tk()
    Panel(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
