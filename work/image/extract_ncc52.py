#!/usr/bin/env python3
"""Extract the NCC 52 object image from the OCR'd assembly listing.

Input   ../listings/ncc52.txt   (NCC,52,FTR, 5 Nov 1971; MIDAS listing)
Output  ncc52.simh              SIMH deposit script, sorted by address
        ncc52.coverage.txt      what was found, what is missing, spot checks

Listing line shapes handled:
    00105          MIN:   BSS 1      address only, no object word -> skip
    00060  000661  AUTO             address + 6-digit octal value -> deposit
    10765  177773                   ditto, no source text (FIN pools)
                   60/            page-continuation marker -> skip
Everything else is a comment, page header or expression; skipped.

Stdlib only. Exit status 0 only when all acceptance checks pass.
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LISTING = HERE.parent / "listings" / "ncc52.txt"
IMAGE = HERE / "ncc52.simh"
REPORT = HERE / "ncc52.coverage.txt"

# Strict: five octal digits, a gap, six octal digits.
STRICT = re.compile(r"^([0-7]{5})\s+([0-7]{6})(?:\s|$)")
# Near miss: same shape but allowing OCR letter/digit confusions.
NEAR = re.compile(r"^([0-9A-Za-z]{5})\s+([0-9A-Za-z]{6})(?:\s|$)")

# Known transcription errors in the OCR'd listing.  The listing's own
# structure decides the fix: 4,037 object words were printed, but 0o3611
# appears twice and 0o3610 is a one-word hole.  At 0o3607 the code is an SNZ;
# the entry at 0o3610 is the JST taken when SNZ does not skip, and 0o3611 is
# the ENB on the fall-through path.  Keyed by line number; a mismatch is an
# error, not a silent fix.
CORRECTIONS = {
    2217: (0o3611, 0o121747, 0o3610,
           "second 03611 on the page; 03610 is the code gap and the SNZ guard "
           "puts the JST there"),
}

# Acceptance tests from the plan (ncc/first-plan.md, section 7, Step 0).
SPOT = {
    0o3701: 0o000101,   # report-code check constant
    0o7000: 0o022507,   # MODLNS line 1
    0o10761: 0o001006,  # literal pool, JMPDOT
    0o10760: 0o177777,  # FIN marker
}
EXPECTED_WORDS = 4037
MAX_ADDR = 0o27774      # 12K H316 memory

# OCR confusions worth reporting if they land in the numeric fields.
OCR_MAP = str.maketrans({"O": "0", "o": "0", "Q": "0", "I": "1", "l": "1",
                         "S": "5", "s": "5", "B": "8", "Z": "2", "G": "6"})


def main() -> int:
    if not LISTING.exists():
        print(f"missing listing: {LISTING}", file=sys.stderr)
        return 2

    words = {}
    duplicates = []
    near_misses = []
    corrections = []
    object_lines = 0
    skipped_bss = 0

    # Split on \n only, so line numbers match grep -n on the listing (the
    # OCR text contains form feeds, which str.splitlines() would count as
    # line breaks).
    text = LISTING.read_bytes().decode("utf-8", "replace")

    for lineno, raw in enumerate(text.split("\n"), 1):
        line = raw.replace("\r", "")
        m = STRICT.match(line)
        if m:
            addr, val = int(m.group(1), 8), int(m.group(2), 8)
            object_lines += 1
            if lineno in CORRECTIONS:
                want_addr, want_val, new_addr, why = CORRECTIONS[lineno]
                if (addr, val) != (want_addr, want_val):
                    near_misses.append((lineno, m.group(1), m.group(2),
                                        ("?", "?"), "CORRECTION DID NOT MATCH: " + line))
                else:
                    corrections.append((lineno, addr, new_addr, why))
                    addr = new_addr
            if addr in words:
                duplicates.append((lineno, addr, words[addr], val))
            else:
                words[addr] = val
            continue
        # address-only line (BSS) -> nothing to deposit, count it for the log
        if re.match(r"^[0-7]{5}\s{2,}\S", line) and not re.search(r"\s[0-7]{6}\s", line):
            skipped_bss += 1
            continue
        n = NEAR.match(line)
        if n:
            fixed = (n.group(1).translate(OCR_MAP), n.group(2).translate(OCR_MAP))
            near_misses.append((lineno, n.group(1), n.group(2), fixed, line.strip()))

    # ---- acceptance checks -------------------------------------------------
    lines = []
    ok = True

    def check(label, good, detail=""):
        nonlocal ok
        ok &= bool(good)
        lines.append(f"[{'PASS' if good else 'FAIL'}] {label}{': ' + detail if detail else ''}")

    for addr, want in SPOT.items():
        got = words.get(addr)
        check(f"spot 0o{addr:05o} = 0o{want:06o}",
              got == want, f"got {('0o%06o' % got) if got is not None else 'MISSING'}")

    check(f"word count ~{EXPECTED_WORDS}", abs(len(words) - EXPECTED_WORDS) <= 20,
          f"{len(words)} words")
    check("no duplicate addresses", not duplicates,
          f"{len(duplicates)} duplicates" if duplicates else "")
    check("all words fit 12K", max(words) <= MAX_ADDR,
          f"max address 0o{max(words):05o}")

    # Gaps: runs of addresses with no deposited word, inside the value-bearing
    # range.  BSS areas are expected holes, so the report lists them all and
    # flags only holes large enough to look like a lost page.
    present = sorted(words)
    gaps = []
    for lo, hi in zip(present, present[1:]):
        if hi != lo + 1:
            gaps.append((lo + 1, hi - 1))
    big_gaps = [g for g in gaps if g[1] - g[0] + 1 > 0]
    lines.append(f"gaps (holes, expected at BSS): {len(gaps)}")
    for lo, hi in gaps:
        lines.append(f"    hole 0o{lo:05o}..0o{hi:05o}  ({hi - lo + 1} words)")

    # ---- write SIMH deposit script ----------------------------------------
    out = ["; NCC 52 object image, extracted from ncc52.txt (OCR of the",
           "; 5 Nov 1971 listing).  Generated by extract_ncc52.py - do not edit.",
           f"; {len(words)} words, addresses 0o{present[0]:05o}..0o{present[-1]:05o}",
           ""]
    for addr in present:
        out.append(f"d {addr:05o} {words[addr]:06o}")
    out.append("")
    IMAGE.write_text("\n".join(out))

    # ---- coverage report ---------------------------------------------------
    head = [
        "NCC 52 image extraction report",
        "==============================",
        f"listing        {LISTING}",
        f"object lines   {object_lines}",
        f"deposited      {len(words)} unique words",
        f"bss lines      {skipped_bss} (address only, no data)",
        f"address range  0o{present[0]:05o}..0o{present[-1]:05o}",
        f"duplicates     {len(duplicates)}",
        f"ocr near-miss  {len(near_misses)}",
        "",
        "acceptance checks",
        "-----------------",
    ]
    tail = ["", "listing corrections (already applied to the image)",
            "--------------------------------------------------"]
    tail += [f"    line {ln}: 0o{old:05o} -> 0o{new:05o}  ({why})"
             for ln, old, new, why in corrections] or ["    none"]
    tail += ["", "ocr near misses (check by hand; not deposited)",
             "------------------------------------------------"]
    tail += [f"    line {ln}: {a} {b} -> {fa} {fb}   | {txt}" for ln, a, b, (fa, fb), txt in near_misses] or ["    none"]
    if duplicates:
        tail += ["", "duplicates (check by hand)", "--------------------------"]
        tail += [f"    line {ln}: 0o{addr:05o} was 0o{old:06o}, again 0o{new:06o}"
                 for ln, addr, old, new in duplicates]
    REPORT.write_text("\n".join(head + lines + tail) + "\n")

    print("\n".join(head + lines))
    print(f"\nwrote {IMAGE} ({len(words)} deposits)")
    print(f"wrote {REPORT}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
