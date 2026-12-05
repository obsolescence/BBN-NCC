# Open SIMH source snapshot (fallback)

This directory is a complete snapshot of the simulator tree as it was built
for the NCC: upstream Open SIMH, plus the arpanet-zoo H316 patches
(`h316-udp.patch`, `h316-eom.patch`, `h316-status.patch`), plus the NCC device
(`sim/h316_ncc.c`) and its small patch (`sim/ncc-h316.patch`).

It exists **in case of problems**: if upstream Open SIMH changes, if the
arpanet-zoo patch files disappear, or if a future checkout no longer matches
what this project was tested against, the project can still be rebuilt from
this snapshot exactly as it was.

The canonical build recipe is still the one in the top-level README —
clone upstream, apply the patches, copy `h316_ncc.c` in.  This snapshot is
the fallback, not the preferred source.

The three arpanet-zoo H316 patches themselves are also kept, as copies, in
`../arpanet-zoo-patches/` — in case the arpanet-zoo repository or its patch
files ever become unavailable.

What is included: all sources and data, but no `.git` history and no build
products (`BIN/`, `*.o`).  To build from the snapshot:

    cd backup/open-simh
    make h316

and the binary appears at `backup/open-simh/BIN/h316`.

It is about 114 MB, mostly the other simulators and their test data; only
`H316/` and the top-level files are needed for the NCC build.
