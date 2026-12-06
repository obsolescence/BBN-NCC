/* h316_ncc.c: BBN Network Control Center devices for the H316 simulator

   The NCC 52 software (5 Nov 1971) runs on a 12K Honeywell 316 that the
   stock simulator cannot fully represent.  Two devices are missing:

     NCC    030/031   front panel: 16 switches, 32 lamps, audible alarm
     TTY1   010       log Teletype, output only (the ASR-35 log printer)

   Both are disabled by default, so a stock H316 configuration is unchanged;
   a configuration that wants them says "SET NCC ENABLED" / "SET TTY1 ENABLED".

   Panel protocol, decoded from the NCC 52 listing:

     INA 030 fn0   A = switches (active low, all off = 0177777); skips.
                   NCCSWS at 0o2507 is "INA 030 / JMP .-1", so the device
                   must skip or the machine spins forever.
     OTA 030 fn1   lamps 0-15
     OTA 031 fn1   lamps 16-31
     OCP 030 fn0   alarm on    (NCCBZN, 0o2606)
     OCP 031 fn0   alarm off   (NCCBZF, 0o2604)

   TTY1 protocol, from the listing's own device map:

     OCP fn0/fn1   start input/output, no-op
     SKS fn1       skip when not busy (always ready)
     SKS fn4       skip when no interrupt (never interrupts)
     INA fn0       no input on TTY1, returns 0
     OTA fn0       emit the character

   Attach for TTY1:  ATTACH TTY1 1026        serve a telnet viewer
                     ATTACH TTY1 ncc-log.txt append the log to a file

   SCP:
     EXAMINE NCC                switches, lamps, alarm
     DEPOSIT NCC SW 177775      set the switch register (lamp test on)
     SET NCC SWITCH=177777      same, as a modifier
*/

#include "h316_defs.h"
#include "sim_tmxr.h"

extern int32 PC;                                        /* for debug messages */
extern int32 AR;                                        /* A register, for the panel */
extern int32 dev_int, dev_enb;                          /* interrupt state */
extern uint32 rtc_ticks, rtc_irqs;                      /* RTC services, requests */
extern uint16 rtc_last_count;                           /* RTC clock register */
extern uint16 M[MAXMEMSIZE];                            /* memory, for probes */
extern uint16 dev_ext_enb, dev_ext_int;                 /* extended interrupts */

/* ---------------- panel: switches, lamps, alarm ---------------- */

#define NCC         030
#define NCC_LAMP_HI 031

/* Virtual panel bridge.  The panel program cannot poll the SCP while the
   machine runs: the remote console pauses the simulator for one command at a
   time, and text typed at a running machine reaches the NCC's own DDT console.
   Instead the device publishes its registers to a small file and reads the
   switch word back from another, at 10 Hz.  The files are fixed so the panel
   needs no configuration; writes are atomic (write + rename). */
#define PANEL_STATUS "/tmp/ncc-panel.status"
#define PANEL_CMD    "/tmp/ncc-panel.cmd"

#define DBG_IOT     0x0001

static uint16 ncc_sw = 0177777;         /* switches, active low, all off */
static uint32 ncc_scans = 0;            /* INA 030 fn0: the 25 ms scan ran */
static uint32 ncc_lampw = 0;            /* OTA 030/031: lamps were refreshed */
static uint32 ncc_lamps = 0;            /* bit 0-15 = 030, bit 16-31 = 031 */
static int32  ncc_alarm = 0;

int32 ncc_io (int32 inst, int32 fnc, int32 dat, int32 dev);
t_stat ncc_reset (DEVICE *dptr);
t_stat ncc_svc (UNIT *uptr);
t_stat ncc_set_sw (UNIT *uptr, int32 val, CONST char *cptr, void *desc);
t_stat ncc_show_sw (FILE *st, UNIT *uptr, int32 val, CONST void *desc);

DIB ncc_dib = { NCC, 2, IOBUS, IOBUS, INT_V_NONE, INT_V_NONE, &ncc_io, 0 };

UNIT ncc_unit = { UDATA (&ncc_svc, UNIT_IDLE, 0) };

REG ncc_reg[] = {
    { ORDATA (SW, ncc_sw, 16) },
    { ORDATA (LAMPS, ncc_lamps, 32) },
    { FLDATA (ALARM, ncc_alarm, 0) },
    { NULL }
    };

MTAB ncc_mod[] = {
    { MTAB_XTD|MTAB_VDV|MTAB_VALR, 0, "SWITCH", "SWITCH",
      &ncc_set_sw, &ncc_show_sw, NULL, "Sets the panel switch register" },
    { 0 }
    };

DEBTAB ncc_debug[] = {
    { "IOT", DBG_IOT },
    { 0 }
    };

DEVICE ncc_dev = {
    "NCC", &ncc_unit, ncc_reg, ncc_mod,
    1, 10, 31, 1, 8, 8,
    NULL, NULL, &ncc_reset,
    NULL, NULL, NULL,
    &ncc_dib, DEV_DISABLE | DEV_DEBUG, 0, ncc_debug
    };

int32 ncc_io (int32 inst, int32 fnc, int32 dat, int32 dev)
{
    switch (inst) {

    case ioINA:                                         /* read switches */
        if (fnc == 0) {
            ncc_scans++;
            return IOSKIP (ncc_sw);
            }
        break;

    case ioOTA:                                         /* lamps: write and skip */
        if (fnc == 1) {
            if (dev == NCC)
                ncc_lamps = (ncc_lamps & 0xFFFF0000u) | (dat & 0177777);
            else ncc_lamps = (ncc_lamps & 0177777) | ((uint32)(dat & 0177777) << 16);
            ncc_lampw++;
            sim_debug (DBG_IOT, &ncc_dev, "lamps = %011o (PC=%06o)\n",
                       ncc_lamps, PC - 1);
            return IOSKIP (dat);                        /* NCCLT1/2 are OTA + JMP .-1 */
            }
        break;

    case ioOCP:                                         /* alarm on/off */
        if (fnc == 0) {
            ncc_alarm = (dev == NCC);
            sim_debug (DBG_IOT, &ncc_dev, "alarm %s (PC=%06o)\n",
                       ncc_alarm? "on": "off", PC - 1);
            return dat;
            }
        break;
        }

    sim_debug (DBG_IOT, &ncc_dev,
               "unexpected I/O: instruction=%o function=%02o dev=%02o (PC=%06o)\n",
               inst, fnc, dev, PC - 1);
    return dat;                                         /* ignore, keep running */
}

t_stat ncc_reset (DEVICE *dptr)
{
    ncc_lamps = 0;                                      /* switches stay put */
    ncc_alarm = 0;
    if (!(ncc_dev.flags & DEV_DIS))                     /* only when enabled */
        sim_activate_after (&ncc_unit, 100000);         /* panel bridge, 100 ms */
    return SCPE_OK;
}

/* Panel bridge service.  Publish the registers, read the switch word back.
   The files are replaced atomically so the panel never sees a half write. */

t_stat ncc_svc (UNIT *uptr)
{
    FILE *f;
    char line[128];
    unsigned int v;

    if ((f = fopen (PANEL_CMD, "r")) != NULL) {
        if ((fgets (line, sizeof line, f) != NULL) &&
            (sscanf (line, "SW %o", &v) == 1))
            ncc_sw = (uint16) v;
        fclose (f);
        }

    if ((f = fopen (PANEL_STATUS ".tmp", "w")) != NULL) {
        /* A is published for the 316 half of the panel: its sixteen
           illuminated data buttons show the A register, as pressing
           REGISTER A does on the real machine.  One integer at 10 Hz
           costs nothing next to the emulated CPU. */
        fprintf (f, "LAMPS %011o\nSW %06o\nALARM %d\nA %06o\n"
                 "SCANS %u\nLAMPW %u\nPC %06o\nRTC %u\nENB %o\n"
                 "XENB %o\nXINT %o\n"
                 "M1707 %06o\nM0503 %06o\nM0470 %06o\nM2705 %06o\nM0127 %06o\n"
                 "RTCI %u\nRCNT %06o\nV102 %06o\nV100 %06o\nV063 %06o\n",
                 (unsigned int) ncc_lamps, (unsigned int) ncc_sw,
                 (int) ncc_alarm, (unsigned int) (AR & 0177777),
                 (unsigned int) ncc_scans, (unsigned int) ncc_lampw,
                 (unsigned int) (PC & 0177777),
                 (unsigned int) rtc_ticks, (unsigned int) (dev_enb & 0177777),
                 (unsigned int) dev_ext_enb, (unsigned int) dev_ext_int,
                 (unsigned int) M[01707], (unsigned int) M[00503],
                 (unsigned int) M[00470], (unsigned int) M[02705],
                 (unsigned int) M[00127], (unsigned int) rtc_irqs,
                 (unsigned int) rtc_last_count,
                 (unsigned int) M[00102], (unsigned int) M[00100],
                 (unsigned int) M[00063]);
        fclose (f);
        rename (PANEL_STATUS ".tmp", PANEL_STATUS);
        }

    sim_activate_after (uptr, 100000);                  /* 100 milliseconds */
    return SCPE_OK;
}

t_stat ncc_set_sw (UNIT *uptr, int32 val, CONST char *cptr, void *desc)
{
    t_stat r;
    uint32 v;

    if (cptr == NULL)
        return SCPE_ARG;
    v = (uint32) get_uint (cptr, 8, 0177777, &r);
    if (r != SCPE_OK)
        return r;
    ncc_sw = (uint16) v;
    return SCPE_OK;
}

t_stat ncc_show_sw (FILE *st, UNIT *uptr, int32 val, CONST void *desc)
{
    fprintf (st, "switch=%06o", ncc_sw);
    return SCPE_OK;
}

/* ---------------- TTY1: output-only log printer ---------------- */

#define TTY1        010
#define TTY1_OUT_WAIT 1000                              /* printing delay, instrs */

static TMLN tty1_ldsc[4] = { { 0 }, { 0 }, { 0 }, { 0 } };
static TMXR tty1_desc = { 4, 0, 0, tty1_ldsc };

/* The TTY interrupt line is shared with the console (h316_stddev.c).  TTY1
   reports its own pending state through SKS fn4, and the output-done
   interrupt comes one printing delay after OTA, not instantly: the NCC's
   TTOUT1 does "JST TTDBK1" after the OTA and only then returns through the
   interrupt, so an immediate interrupt would resume at a stale address. */

static int32 tty1_int = 0;
static int32 tty1_out_pending = 0;

extern int32 tty_con_int_pending (void);                /* h316_stddev.c */

int32 tty1_int_pending (void)
{
return tty1_int;
}

static void tty1_int_set (void)
{
tty1_int = 1;
SET_INT (INT_TTY);
}

static void tty1_int_clr (void)
{
tty1_int = 0;
if (!tty_con_int_pending ())
    CLR_INT (INT_TTY);
}

static void tty1_putc (int32 ch);

int32 tty1_io (int32 inst, int32 fnc, int32 dat, int32 dev);
t_stat tty1_svc (UNIT *uptr);
t_stat tty1_reset (DEVICE *dptr);
t_stat tty1_attach (UNIT *uptr, CONST char *cptr);
t_stat tty1_detach (UNIT *uptr);

DIB tty1_dib = { TTY1, 1, IOBUS, IOBUS, INT_V_NONE, INT_V_NONE, &tty1_io, 0 };

UNIT tty1_unit = { UDATA (&tty1_svc, UNIT_ATTABLE + UNIT_IDLE, 0), KBD_POLL_WAIT };

REG tty1_reg[] = {
    { DRDATA (TIME, tty1_unit.wait, 24), REG_NZ + PV_LEFT },
    { NULL }
    };

DEBTAB tty1_debug[] = {
    { "IOT", DBG_IOT },
    { 0 }
    };

DEVICE tty1_dev = {
    "TTY1", &tty1_unit, tty1_reg, NULL,
    1, 10, 31, 1, 8, 8,
    NULL, NULL, &tty1_reset,
    NULL, &tty1_attach, &tty1_detach,
    &tty1_dib, DEV_DISABLE | DEV_DEBUG | DEV_MUX, 0, tty1_debug
    };

int32 tty1_io (int32 inst, int32 fnc, int32 dat, int32 dev)
{
    switch (inst) {

    case ioOCP:                                         /* start in/out */
        if ((fnc == 0) || (fnc == 1)) {
            tty1_int_clr ();                            /* clears the interrupt */
            return dat;
            }
        break;

    case ioSKS:                                         /* ready / interrupt */
        if (fnc == 1)                                   /* !busy */
            return IOSKIP (dat);
        if (fnc == 4)                                   /* !interrupt: local flag */
            return tty1_int ? dat : IOSKIP (dat);
        break;

    case ioINA:                                         /* no input on TTY1 */
        if (fnc == 0)
            return 0;
        break;

    case ioOTA:                                         /* print, skip, interrupt later */
        if (fnc == 0) {
            tty1_putc (dat);
            tty1_int_clr ();
            tty1_out_pending = 1;
            sim_activate (&tty1_unit, TTY1_OUT_WAIT);
            return IOSKIP (dat);                        /* TTOUT1 is OTA + JMP .-1 */
            }
        break;
        }

    sim_debug (DBG_IOT, &tty1_dev,
               "unexpected I/O: instruction=%o function=%02o dev=%02o (PC=%06o)\n",
               inst, fnc, dev, PC - 1);
    return dat;
}

static void tty1_putc (int32 ch)
{
    int i;

    ch = sim_tt_outcvt (ch & 0377, TT_MODE_7B | TTUF_KSR);
    if (ch < 0)                                         /* not printable */
        return;
    if ((tty1_unit.flags & UNIT_ATT) == 0)
        return;
    if (tty1_unit.tmxr) {                               /* all viewers get it */
        for (i = 0; i < tty1_desc.lines; i++)
            if (tty1_ldsc[i].conn)
                tmxr_putc_ln (&tty1_ldsc[i], ch);
        }
    else if (tty1_unit.fileref) {
        fputc (ch, tty1_unit.fileref);
        fflush (tty1_unit.fileref);                     /* survive a kill */
        }
}

t_stat tty1_svc (UNIT *uptr)
{
    if (tty1_out_pending) {                             /* character printed */
        tty1_out_pending = 0;
        tty1_int_set ();
        }
    if ((uptr->flags & UNIT_ATT) && uptr->tmxr) {
        tmxr_poll_conn (&tty1_desc);                    /* accept a viewer */
        tmxr_poll_tx (&tty1_desc);                      /* flush the log */
        tmxr_poll_rx (&tty1_desc);
        while ((tmxr_getc_ln (&tty1_ldsc[0]) & TMXR_VALID) != 0)
            ;                                           /* input is discarded */
        }
    sim_activate (uptr, uptr->wait);
    return SCPE_OK;
}

t_stat tty1_reset (DEVICE *dptr)
{
    sim_activate (&tty1_unit, tty1_unit.wait);
    return SCPE_OK;
}

t_stat tty1_attach (UNIT *uptr, CONST char *cptr)
{
    /* all digits means a TCP port for a telnet viewer, anything else a file */
    if ((cptr != NULL) && (*cptr != 0) &&
        (strspn (cptr, "0123456789") == strlen (cptr)))
        return tmxr_attach (&tty1_desc, uptr, cptr);
    sim_switches |= SWMASK ('A');                       /* append to the log */
    return attach_unit (uptr, cptr);
}

t_stat tty1_detach (UNIT *uptr)
{
    if (uptr->tmxr)
        return tmxr_detach ((TMXR *) uptr->tmxr, uptr);
    return detach_unit (uptr);
}
