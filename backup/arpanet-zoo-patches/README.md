# arpanet-zoo H316 patches (copies)

These are copies of the three H316 patches from the arpanet-zoo project
(https://github.com/obsolescence/arpanet-zoo, directory `patches/`), kept
here in case that repository or its patch files become unavailable.

The build in the top-level README applies these to a fresh Open SIMH clone,
then `sim/ncc-h316.patch` on top:

    patch -p1 < h316-udp.patch      # UDP links between simulator instances:
                                    #   repeat the ready state so a late host
                                    #   learns the IMP is up; tolerate a link
                                    #   with no listener ("connection refused")
    patch -p1 < h316-eom.patch      # end-of-message flag on the last word of
                                    #   a transfer, not a separate empty one
    patch -p1 < h316-status.patch   # write interface state to $H316_STATUS
                                    #   for external tools (arpa status)

The rest of arpanet-zoo's patches (KL10, PDP-11, TENEX, NCP) are not needed
to build BBN-NCC.
