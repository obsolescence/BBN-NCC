#!/usr/bin/env python3
"""Demo mode: the September 1973 ARPANET on one machine, NCC 52 as host 0.

Reads a topology (demo/arpanet-1973.json, a copy of aap/arpanet-zoo's
networks/arpanet-1973.json), writes one SIMH configuration per IMP, starts
them, then the converter and the NCC, and optionally the virtual panel.

    demo.py                 all 42 IMPs of the September 1973 map
    demo.py --imps 12       the 12 IMPs nearest IMP 5, to measure
    demo.py --list          show what the topology holds and stop
    demo.py --no-ncc        IMPs only (a network without its NCC)
    demo.py --stop          stop a running demo

Mode A (the NCC as a host of a remote IMP 5) needs none of this: run the NCC
and the converter alone, with the converter's IMP side moved to the remote
machine (see demo/README.md).

Ports: every modem line gets one UDP port at 127.0.0.1, base + (imp-1)*8 +
(line-1), so the port of a line is known on both ends: IMP n's line k is
14000 + (n-1)*8 + k-1.  The NCC's host interface uses the fixed 12004/12005
pair of work/run/pi-ncc.ini and pi-imp5.ini.

Each IMP runs at the H316's 1 MIPS (SET THROTTLE 1000/1), so the whole
network keeps 1971-73 pace as long as the machine can carry it.

Supervision (a demo must restart cleanly, every time):

  - every child gets PR_SET_PDEATHSIG, so a killed launcher takes the chain
    with it instead of leaving simulators holding the ports;
  - a lock file in the log directory refuses a second copy of the demo;
  - before starting, every port the run needs is checked: a leftover from an
    earlier run is killed, a foreign program is reported and the start is
    abandoned;
  - the NCC's printer port is confirmed ("Listening on port 1026") before the
    demo is declared started, because an NCC without a printer still looks
    alive but never services its host interface;
  - stopping goes clients first (panel, reader), then the NCC, the converter
    and the IMPs, so the NCC's sockets close passively and no TIME_WAIT is
    left on the server side.
"""

import argparse
import ctypes
import fcntl
import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# HOST34 (location 1005): how the IMP's seven interfaces split between modem
# lines and hosts.  (modem lines, host interfaces) as HOST34[(modems, hosts)].
HOST34 = {"177774": (3, 4), "000004": (4, 3), "000000": (5, 2)}

PR_SET_PDEATHSIG = 1

# Names are used to stop the chain in a safe order: clients first, so the
# NCC's connections close from the far end, then the NCC itself.
STOP_ORDER = ("panel", "reader", "ncc", "converter", "imp")


def host34(nmodems, nhosts):
    for value, (m, h) in HOST34.items():
        if nmodems <= m and nhosts <= h:
            return value
    raise SystemExit("IMP 3050 cannot serve %d modem lines and %d hosts"
                     % (nmodems, nhosts))


def load(path):
    with open(path) as f:
        topo = json.load(f)
    imps = sorted(topo["imps"], key=lambda i: i["number"])
    return imps, [tuple(ln["imps"]) for ln in topo["lines"]]


def nearest(pairs, imps, count):
    """The `count` IMPs nearest IMP 5, so that the set is one network.

    The first N IMPs by number are a fragmented corner of the 1973 map:
    among IMPs 1-12 there are five lines in three separate pieces, and IMP
    5's own piece is only {5, 9} - a demo built that way shows two lamps and
    nothing else.  Walking out from IMP 5 keeps every started IMP reachable.
    """
    every = {i["number"] for i in imps}
    if not count or count >= len(every):
        return every
    adj = {}
    for a, b in pairs:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    start = 5 if 5 in every else next(iter(every))
    keep, queue = {start}, [start]
    while queue and len(keep) < count:
        n = queue.pop(0)
        for m in sorted(adj.get(n, ())):
            if m not in keep:
                keep.add(m)
                queue.append(m)
                if len(keep) >= count:
                    break
    return keep


def assign(pairs, keep):
    """Keep the lines among `keep`, numbering each end's lines from 1.

    The IMP firmware numbers its modem interfaces 1..n and the SIMH units
    have to match, so the numbers are compact within the started set, not
    the full map's numbering.
    """
    order = {n: [] for n in keep}
    for a, b in pairs:
        if a in keep and b in keep:
            order[a].append(b)
            order[b].append(a)
    lines = []
    for a, b in pairs:
        if a in keep and b in keep:
            lines.append({"a": a, "b": b,
                          "ka": order[a].index(b) + 1,
                          "kb": order[b].index(a) + 1})
    return lines


def lines_of(imp, lines):
    out = []
    for ln in lines:
        if ln["a"] == imp:
            out.append((ln["ka"], ln["b"], ln["kb"]))
        elif ln["b"] == imp:
            out.append((ln["kb"], ln["a"], ln["ka"]))
    out.sort()
    return out


def port(base, imp, k):
    return base + (imp - 1) * 8 + (k - 1)


def config_text(imp, site, k_lines, base, code, ncc_host):
    """The SIMH configuration of one IMP."""
    o = ["; IMP %s (%s), generated by demo/demo.py: do not edit"
         % (imp, site)]
    o.append("do %s/impconfig.simh" % code)
    o.append("set imp num=%s" % imp)
    o.append("do %s/impcode.simh" % code)
    # impconfig enables mi1 and hi1; the demo decides the modem lines.
    for k in range(1, 6):
        o.append("set mi%d disabled" % k)
    nhosts = 1 if imp == 5 and ncc_host else 0
    o.append("dep 1005 %s" % host34(len(k_lines), nhosts))
    # As in the zoo: reports for a down NCC go to host 0 of another IMP
    # (nothing there, so they are dropped at once), and priority messages
    # are delivered in order.
    o.append("dep 3623 000000")
    o.append("dep 6512 101000")
    for k, peer, peer_k in k_lines:
        o.append("; modem line %d to IMP %d" % (k, peer))
        o.append("set mi%d enabled" % k)
        o.append("attach -u mi%d %d:127.0.0.1:%d"
                 % (k, port(base, imp, k), port(base, peer, peer_k)))
    if imp == 5 and ncc_host:
        o.append("; host 0: the NCC, through the converter")
        o.append("set hi1 enabled")
        o.append("set hi1 noconvert")
        o.append("attach hi1 %s" % ncc_host)
    o.append("set throttle 1000/1")
    o.append("go")
    return "\n".join(o) + "\n"


def _die_with_parent():
    """Ask the kernel to SIGTERM this child when its parent dies.

    Without it a killed launcher leaves the simulators running; they keep
    ports 1025/1026 and every modem port, and the next start dies with
    "Address already in use".  That is the show-stopper this guards against.
    """
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)
    except (OSError, AttributeError):
        pass


def spawn(name, cmd, cwd, log, env=None):
    os.makedirs(os.path.dirname(log), exist_ok=True)
    f = open(log, "wb")
    # stdin is a pipe that is never written or closed: the SCP exits on
    # stdin EOF, which would stop the NCC at its first prompt.
    p = subprocess.Popen(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT,
                         stdin=subprocess.PIPE, env=env,
                         preexec_fn=_die_with_parent)
    return {"name": name, "proc": p, "log": log}


def socket_owners():
    """(proto, port) -> set of pids, from /proc."""
    inode_pid = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        fd_dir = "/proc/%s/fd" % pid
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(os.path.join(fd_dir, fd))
            except OSError:
                continue
            if target.startswith("socket:["):
                inode_pid[target[8:-1]] = int(pid)
    owners = {}
    for proto in ("tcp", "tcp6", "udp", "udp6"):
        try:
            rows = open("/proc/net/" + proto).read().splitlines()[1:]
        except OSError:
            continue
        base = proto[:3]
        for row in rows:
            f = row.split()
            if len(f) < 10:
                continue
            try:
                port = int(f[1].rsplit(":", 1)[1], 16)
            except (IndexError, ValueError):
                continue
            pid = inode_pid.get(f[9])
            if pid is not None:
                owners.setdefault((base, port), set()).add(pid)
    return owners


def cmdline(pid):
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            text = f.read().replace(b"\0", b" ").decode("latin-1")
        return " ".join(text.split())
    except OSError:
        return ""


def preflight(pairs, binary):
    """Free the ports this run needs, or refuse to start.

    A leftover from an earlier run of this project is killed; anything else
    is reported by pid and command line, and the start is abandoned — a demo
    that silently runs against another program's port is worse than no demo.
    """
    owners = socket_owners()
    mine, foreign = [], []
    for proto, port in sorted(set(pairs)):
        for pid in owners.get((proto, port), ()):
            if pid == os.getpid():
                continue
            cmd = cmdline(pid)
            if binary in cmd or ROOT + "/" in cmd or "demo/demo.py" in cmd:
                mine.append((pid, proto, port, cmd))
            else:
                foreign.append((pid, proto, port, cmd))
    if foreign:
        print("refusing to start: these ports are held by other programs:")
        for pid, proto, port, cmd in foreign:
            print("  %s/%d: pid %d  %s" % (proto, port, pid, cmd[:70]))
        print("stop them, or pick other ports, and try again")
        return False
    for pid, proto, port, cmd in mine:
        print("  clearing a leftover from an earlier run: pid %d, %s/%d"
              % (pid, proto, port))
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    if mine:
        time.sleep(1.0)
        for pid, proto, port, cmd in mine:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(0.3)
    return True


def wait_for_line(log, good, bad, timeout):
    """True once `good` appears in log; False on `bad` or timeout."""
    end = time.time() + timeout
    text = ""
    while time.time() < end:
        try:
            with open(log, errors="replace") as f:
                text = f.read()
        except OSError:
            text = ""
        if bad in text:
            return False
        if good in text:
            return True
        time.sleep(0.1)
    return False


def acquire_lock(logdir):
    os.makedirs(logdir, exist_ok=True)
    path = os.path.join(logdir, "demo.lock")
    # "a+" and not "w": a second copy must not truncate the pid of the demo
    # that is already running (it needs it back for --stop).
    f = open(path, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.seek(0)
        other = f.read().strip() or "?"
        raise SystemExit("a demo is already running (pid %s); "
                         "use demo.py --stop first" % other)
    f.seek(0)
    f.truncate()
    f.write("%d\n" % os.getpid())
    f.flush()
    return f


def do_stop(logdir):
    path = os.path.join(logdir, "demo.lock")
    try:
        with open(path) as f:
            pid = int(f.read().strip())
    except OSError:
        print("no demo running (no %s)" % path)
        return 0
    except ValueError:
        print("no demo running (%s holds no pid)" % path)
        return 0
    try:
        os.kill(pid, 0)
    except OSError:
        print("no demo running (stale %s)" % path)
        return 0
    print("stopping demo, pid %d" % pid)
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return 0
    for _ in range(120):
        try:
            os.kill(pid, 0)
        except OSError:
            print("stopped")
            return 0
        time.sleep(0.1)
    print("no answer, killing")
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    return 0


def cpu_seconds(pid):
    """utime+stime of a process, from /proc."""
    try:
        with open("/proc/%d/stat" % pid) as f:
            fields = f.read().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    except (OSError, IndexError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--topology", default=os.path.join(HERE, "arpanet-1973.json"))
    ap.add_argument("--imps", type=int, default=0,
                    help="start the N IMPs nearest IMP 5 (a connected set)")
    ap.add_argument("--base", type=int, default=14000, help="first modem UDP port")
    ap.add_argument("--binary", default=os.path.join(ROOT, "backup", "open-simh", "BIN", "h316"))
    ap.add_argument("--code", default=os.path.join(ROOT, "imp"))
    ap.add_argument("--ncc-ini", default=os.path.join(ROOT, "work", "run", "pi-ncc.ini"))
    ap.add_argument("--ncc-host", default="12004:127.0.0.1:12005",
                    help="IMP 5's hi1 attach: local port:converter host:port")
    ap.add_argument("--no-ncc", action="store_true", help="IMPs only")
    ap.add_argument("--panel", action="store_true", help="also start the panel")
    ap.add_argument("--logdir", default="/tmp/ncc-demo")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--stop", action="store_true", help="stop the running demo")
    ap.add_argument("--monitor", type=int, default=15, help="seconds between reports")
    args = ap.parse_args()

    if args.stop:
        return do_stop(args.logdir)

    imps, pairs = load(args.topology)
    lines = assign(pairs, {i["number"] for i in imps})
    if args.list:
        print("%d IMPs, %d lines" % (len(imps), len(lines)))
        for i in imps:
            print("  IMP %-2d %-10s lines: %s"
                  % (i["number"], i.get("site", ""),
                     " ".join("mi%d->IMP %d (port %d)"
                              % (k, p, port(args.base, i["number"], k))
                              for k, p, _ in lines_of(i["number"], lines))))
        return 0

    keep = nearest(pairs, imps, args.imps)
    imps = [i for i in imps if i["number"] in keep]
    lines = assign(pairs, keep)
    if not os.path.exists(args.binary):
        raise SystemExit("no simulator at %s (build backup/open-simh first)" % args.binary)
    if not os.path.exists(args.ncc_ini):
        raise SystemExit("no NCC configuration at %s" % args.ncc_ini)

    lock = acquire_lock(args.logdir)
    wanted = [("udp", p) for ln in lines
              for p in (port(args.base, ln["a"], ln["ka"]),
                        port(args.base, ln["b"], ln["kb"]))]
    if not args.no_ncc:
        wanted += [("tcp", 1025), ("tcp", 1026),
                   ("udp", 12004), ("udp", 12005),
                   ("udp", 12006), ("udp", 12007)]
    if not preflight(wanted, args.binary):
        return 1

    procs = []

    print("%d IMPs, %d lines; logs in %s" % (len(imps), len(lines), args.logdir))
    for i in imps:
        n = i["number"]
        path = os.path.join(args.logdir, "imp%d.simh" % n)
        with open(path, "w") as f:
            f.write(config_text(n, i.get("site", ""), lines_of(n, lines),
                                args.base, args.code, None if args.no_ncc else args.ncc_host))
        procs.append(spawn("imp", [args.binary, path], args.logdir,
                           os.path.join(args.logdir, "imp%d.log" % n)))
        print("  IMP %-2d %-10s %d lines"
              % (n, i.get("site", ""), len(lines_of(n, lines))))

    if not args.no_ncc:
        procs.append(spawn("converter",
                           [sys.executable, os.path.join(ROOT, "work", "conv", "converter.py")],
                           ROOT, os.path.join(args.logdir, "conv.log")))
        ncc = spawn("ncc", [args.binary, args.ncc_ini], os.path.join(ROOT, "work", "run"),
                    os.path.join(args.logdir, "ncc.log"))
        procs.append(ncc)
        # The NCC must always have a tty1 line attached: without one its
        # program blocks on the first printer write and never services the
        # host interface, so IMP 5 never reports and the lamps stay dark.
        # The reader keeps a line open and records the ARPA NETWORK LOG.
        reader = ("import socket,sys,time\n"
                  "p=sys.argv[1]\n"
                  "for i in range(150):\n"
                  "    try:\n"
                  "        s=socket.create_connection(('127.0.0.1',1026),timeout=1); break\n"
                  "    except OSError: time.sleep(0.2)\n"
                  "else: sys.exit(1)\n"
                  "s.settimeout(1)\n"
                  "f=open(p,'wb')\n"
                  "while True:\n"
                  "    try: d=s.recv(4096)\n"
                  "    except socket.timeout: continue\n"
                  "    if not d: break\n"
                  "    f.write(d); f.flush()\n")
        procs.append(spawn("reader", [sys.executable, "-c", reader,
                                      os.path.join(args.logdir, "printer.log")],
                           args.logdir, os.path.join(args.logdir, "reader.log")))
        print("  converter, NCC 52 and the printer reader started")
        if args.panel:
            # A launcher started from ssh has no DISPLAY; the Pi's kiosk
            # session is Xwayland on :0, and its authority file sits in $HOME.
            env = dict(os.environ)
            if "DISPLAY" not in env:
                env["DISPLAY"] = ":0"
            if "XAUTHORITY" not in env:
                auth = os.path.expanduser("~/.Xauthority")
                if os.path.exists(auth):
                    env["XAUTHORITY"] = auth
            procs.append(spawn("panel", [sys.executable, os.path.join(ROOT, "panel", "panel.py")],
                               os.path.join(ROOT, "panel"),
                               os.path.join(args.logdir, "panel.log"), env=env))
            print("  panel started on %s" % env.get("DISPLAY"))

    def stop(*_, code=0):
        print("\nstopping")
        for item in sorted(procs, key=lambda e: STOP_ORDER.index(e["name"])):
            p = item["proc"]
            if p.poll() is None:
                try:
                    p.send_signal(signal.SIGTERM)
                except OSError:
                    pass
        for item in procs:
            p = item["proc"]
            if p.poll() is None:
                try:
                    p.kill()
                except OSError:
                    pass
        print("stopped")
        sys.exit(code)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    if not args.no_ncc:
        # An NCC without its printer port still runs and looks alive, but it
        # never services the host interface: fail now, visibly.
        if not wait_for_line(os.path.join(args.logdir, "ncc.log"),
                             "Listening on port 1026",
                             "Can't open network port", 10.0):
            print("the NCC did not open its printer port 1026; see %s"
                  % os.path.join(args.logdir, "ncc.log"))
            stop(code=1)

    # Report the CPU the network costs, so the ceiling of a machine shows.
    start = time.time()
    last = {e["proc"].pid: cpu_seconds(e["proc"].pid) for e in procs}
    while True:
        time.sleep(args.monitor)
        now = {}
        for e in procs:
            c = cpu_seconds(e["proc"].pid)
            now[e["proc"].pid] = c
        dt = args.monitor
        used = sum(max(0.0, now[pid] - last[pid]) for pid in now if now[pid] is not None)
        alive = sum(1 for e in procs if e["proc"].poll() is None)
        try:
            with open("/proc/loadavg") as f:
                loadavg = f.read().split()[0]
        except OSError:
            loadavg = "?"
        print("%5ds  %d/%d alive  CPU %.0f%% of one core (%.1f cores)  load %s"
              % (time.time() - start, alive, len(procs), 100.0 * used / dt,
                 used / dt, loadavg))
        last = now


if __name__ == "__main__":
    sys.exit(main())
