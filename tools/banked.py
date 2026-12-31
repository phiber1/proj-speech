#!/usr/bin/env python3
"""banked.py: the player with its voice in the MCX32-SD's flash, banked
8K at a time into $C000-$DFFF (register $06), the rest of the machine's
RAM left to the program.

The page-dispatch loop is mktest.py's (64 routines at $6000-$9FFF, a data
byte their page number); what changes:

  the play list   3 bytes an entry: the bank, then the address (a sound's
                  start in its bank's window, plus the bytes skipped);
                  an address of 0 ends it
  the control     ($A000) takes the next entry, switches its bank in, and
                  sets the stack pointer there; it writes 14 speaker bits
                  of its own while it works (no long pause), and lasts
                  three idle chunks (111 cycles), so silence stays periodic
  the end         ($A100) and the list's end put BASIC's bank back
  the voice       not in the program: bank images (VOICE7..VOICE15), the
                  first 16 bytes of the first one a signature the player
                  checks before speaking

use() makes mktest's encoders plan around this control routine's bits;
call it before encoding anything for the banked player.

Public domain (Unlicense)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mktest as mk                                 # noqa: E402

BANKS = list(range(7, 16))      # the voice's flash banks (the guide: 0-5 the firmware's; 6 left free)
WINDOW = 0xC000                 # where $06 maps a bank
SIGNATURE = b"AL2 VOICE V1\0\0\0\0"     # (16 bytes at the first bank's start)
# the control routine's 14 bits: (cycles from the write before, bit), the
# first from the segment's last data write; two must be 1s (B holds the bank,
# then the data byte); the bits those whose difference from three idle
# chunks the TV passes least (on 54 of 118 cycles, as three idle chunks)
CTL_BITS = [(11, 0), (7, 1), (7, 1), (7, 0), (8, 0), (11, 1), (6, 1), (12, 0), (7, 1), (4, 0), (6, 0), (7, 1),
            (12, 1), (6, 0)]
CTL = sum(c for c, _ in CTL_BITS)       # (111: three idle chunks)

# SPEECH_CTL=grid: the control routine on the idle pattern's own rhythm.  The
# routine above writes its 14 bits at irregular gaps, and against the idle
# pattern (or a voice) that leaves a burst of high frequencies at every entry:
# a tick, 105 a second through pauses and once a pitch period in speech, heard
# as a buzz (no choice of its bits or of the idle bits before it does better:
# all searched).  This one spans four chunks (148 cycles) and writes the idle
# pattern exactly where the idle pattern would: each chunk four back-to-back
# writes, a 10-cycle gap, two writes, a 3-cycle gap; its work fills the gaps
# exactly.  No end-of-list test (every store sets Z, so a test can't survive
# the writes between): a list ends on an entry pointing at a byte of the end
# routine's page (ENDBYTE, in the program).
GRID = os.environ.get("SPEECH_CTL") == "grid"
# SPEECH_REST=1: silence is the speaker at rest (all 0s) instead of the idle pattern (a
# third... half up): the voice's average level follows its loudness instead (each stored
# period just above rest by its own swing), so a line starts and ends with no jump to hide
REST = os.environ.get("SPEECH_REST") == "1"
if REST:
    mk.IDLE = 0
# SPEECH_IDLE=chunk: the idle pattern (and so the pauses' level, and the grid routine's bits):
# a level nearer rest makes the jump at a line's ends smaller; the voice is then centered on
# it, with less room (sc01card scales it to fit)
if os.environ.get("SPEECH_IDLE"):
    mk.IDLE = int(os.environ["SPEECH_IDLE"], 0)


def idle_level(chunk=None):
    """the idle pattern's average level, in the encoder's units (-1 rest .. +1)"""
    c = mk.IDLE if chunk is None else chunk
    holds = [4, 4, 4, 14, 4, 7]
    return 2 * sum(h for j, h in enumerate(holds) if (c >> (5 - j)) & 1) / 37 - 1
if GRID:
    _IDLE = [(mk.IDLE >> (5 - j)) & 1 for j in range(6)]
    if os.environ.get("SPEECH_CTL_BITS") == "mid":     # (experiment: the routine's bits the idle pattern's even at rest)
        _IDLE = [0, 0, 0, 1, 1, 0]
    _offs = [4, 8, 12, 16, 30, 34]
    _w = [37 * k + o - 34 for k in range(1, 5) for o in _offs]
    CTL_BITS = [(t - (_w[i - 1] if i else 0), _IDLE[i % 6]) for i, t in enumerate(_w)]
    CTL = sum(c for c, _ in CTL_BITS)   # (148: four idle chunks)


def use():
    """mktest's encoders and timeline: this control routine's bits"""
    mk.CTL_BITS[:] = CTL_BITS
    mk.CTL = CTL


def pack(sounds):
    """{name: chunks} into the banks: {name: (bank, address)}, the biggest
    first, each whole in one bank (its escape after it)"""
    room = {b: [WINDOW + (len(SIGNATURE) if b == BANKS[0] else 0), WINDOW + 0x2000] for b in BANKS}
    where = {}
    for n in sorted(sounds, key=lambda n: -len(sounds[n])):
        ln = len(sounds[n]) + 1
        fits = [b for b in BANKS if room[b][1] - room[b][0] >= ln]
        if not fits:
            raise RuntimeError(f"banked: no room for {n} ({ln} bytes)")
        b = min(fits, key=lambda b: room[b][1] - room[b][0])
        where[n] = (b, room[b][0])
        room[b][0] += ln
    return where


def images(sounds, where, finals=()):
    """the banks' contents: {bank: 8192 bytes} (erased flash $FF where unused)"""
    img = {b: bytearray(b"\xff" * 0x2000) for b in BANKS}
    img[BANKS[0]][:len(SIGNATURE)] = SIGNATURE
    for n, (b, a) in where.items():
        data = bytes(mk.PAGE0 + c for c in sounds[n]) + bytes([mk.ESC_END if n in finals else mk.ESC])
        img[b][a - WINDOW:a - WINDOW + len(data)] = data
    return img


def program(play, where, asm, code=0x0400, final=None):
    """the player (asm): its routines, control and end routines, and the
    play list; the voice is in the banks (where: name -> (bank, address))"""
    M = mk.MODE
    st = ["staa" if b else "stab" for _, b in CTL_BITS]
    assert GRID or (CTL_BITS[5][1] == 1 and CTL_BITS[12][1] == 1)
    b0, a0 = where[play[0][0]]
    L = ["; made by tools/banked.py (don't edit): the banked player", "                cpu     6801",
         "seqp            equ     $90", "sptmp           equ     $92", "",
         f"                org     ${code:04X}",
         "start:          tpa",           # (BASIC's state kept: its mask, stack, bank, the bytes we borrow)
         "                psha",
         "                sts     savesp",
         "                sei",
         "                ldd     seqp",
         "                std     savedp",
         "                ldd     sptmp",
         "                std     savedp+2",
         "                ldaa    $06",
         "                staa    savebnk",
         f"                ldab    #{BANKS[0]}",  # (the voice's signature checked: not there, back to BASIC)
         "                stab    $06",
         "                ldx     #sig",
         f"                ldd     #${WINDOW:04X}",
         "                std     sptmp",
         "chk:            ldaa    0,x",
         "                pshx",
         "                ldx     sptmp",
         "                cmpa    0,x",
         "                pulx",
         "                bne     nosig",
         "                inx",
         "                pshx",
         "                ldx     sptmp",
         "                inx",
         "                stx     sptmp",
         "                pulx",
         "                cpx     #sig+16",
         "                bne     chk",
         "                ldx     #plist",  # (straight into the first segment: no control bits before it)
         "                stx     seqp",
         f"                ldab    #{b0}",
         "                stab    $06",
         f"                ldx     #${a0 + play[0][1]:04X}",
         "                txs",
         f"                ldaa    #${M | 0x80:02X}",
         "                pulb",
         "                stab    js+1",
         f"                ldab    #${M:02X}",
         "js:             jmp     $0000",
         "nosig:          ldaa    savebnk", # (no voice installed: BASIC as it was, and a 1 in result)
         "                staa    $06",
         "                ldaa    #1",
         "                staa    result",
         "                ldd     savedp",
         "                std     seqp",
         "                ldd     savedp+2",
         "                std     sptmp",
         "                pula",
         "                tap",
         "                rts",
         "sig:            fcb     " + ",".join(f"${c:02X}" for c in SIGNATURE),
         "result:         fcb     0",        # (0 spoke; 1 the voice wasn't installed)
         "savesp:         rmb     2",
         "savedp:         rmb     4",
         "savebnk:        rmb     1",
         "plist:"]
    for k in range(0, len(play), 8):
        row = []
        for n, sk in play[k:k + 8]:
            b, a = where[n]
            row.append(f"{b},${(a + sk) >> 8:02X},${(a + sk) & 255:02X}")
        L.append("                fcb     " + ",".join(row))
    L.append("                fcb     0,0,0")
    L += routines()
    open(asm, "w").write("\n".join(L) + "\n")


def grid_ctl(M):
    """the control routine on the idle rhythm (see GRID): four chunks of
    W W W W [10] W W [3], W a write of the idle pattern's bit"""
    st = ["staa" if b else "stab" for _, b in CTL_BITS]
    w = [f"                {x}    $BFFF" for x in st]
    gap10 = [["                ldx     seqp",            # (4: the next entry)
              "                inx",                     # (3)
              "                inx"],                    # (3)
             ["                ldab    0,x",             # (4: its bank)
              "                fcb     $F7,$00,$06",     # (4: stab $0006, extended: the gap's length)
              f"                ldab    #${M:02X}"],      # (2: B the mode again, for the 0 writes)
             ["                fcb     $FF,$00,$90",     # (5: stx seqp, extended)
              "                ldx     1,x"],            # (5: its address)
             ["                pulb",                    # (4: its first data byte)
              "                stab    jc+1",            # (4)
              f"                ldab    #${M:02X}"]]      # (2)
    gap3 = ["                inx",                       # (3)
            "                brn     *",                 # (3)
            "                txs",                       # (3: S = X - 1, as PULB wants)
            "jc:             jmp     $0000"]             # (3: into the sound)
    L = ["ctl:"]
    for k in range(4):
        L += w[6 * k:6 * k + 4] + gap10[k] + w[6 * k + 4:6 * k + 6] + [gap3[k]]
    return L


def routines():
    """the player's 64 routines ($6000-$9FFF), its control routine ($A000)
    and its end ($A100): the labels savesp, savedp, savebnk (BASIC's state)
    and seqp/sptmp theirs to define"""
    M = mk.MODE
    st = ["staa" if b else "stab" for _, b in CTL_BITS]
    L = []
    for v in range(64):
        bits = [(v >> (5 - j)) & 1 for j in range(6)]
        s6 = ["staa" if b else "stab" for b in bits]
        L += [f"                org     ${mk.PAGE0 + v:02X}00"]
        L += [f"                {s}    $BFFF" for s in s6[:4]]
        L += ["                pulb", f"                stab    j{v}+1", f"                ldab    #${M:02X}"]
        L += [f"                {s}    $BFFF" for s in s6[4:]]
        L += [f"j{v}:".ljust(16) + "jmp     $0000"]
    L += [f"                org     ${mk.ESC:02X}00",
          *(grid_ctl(M) if GRID else [
          "ctl:            ldx     seqp",
              f"                {st[0]}    $BFFF",
              "                inx",
              f"                {st[1]}    $BFFF",
              "                inx",
              f"                {st[2]}    $BFFF",
              "                inx",
              f"                {st[3]}    $BFFF",
              "                stx     seqp",
              f"                {st[4]}    $BFFF",
              "                ldab    0,x",      # (the entry's bank)
              "                stab    $06",
              f"                {st[5]}    $BFFF",
              f"                ldab    #${M:02X}",
              f"                {st[6]}    $BFFF",
              "                ldx     1,x",      # (its address: 0 ends the list)
              "                beq     done",
              f"                {st[7]}    $BFFF",
              "                txs",              # (S = X - 1, as PULB wants)
              f"                {st[8]}    $BFFF",
              f"                {st[9]}    $BFFF",
              "                nop",
              f"                {st[10]}    $BFFF",
              "                brn     *",
              f"                {st[11]}    $BFFF",
              "                pulb",
              "                stab    jc+1",
              f"                {st[12]}    $BFFF",
              f"                ldab    #${M:02X}",
              f"                {st[13]}    $BFFF",
              "jc:             jmp     $0000",
          ]),
          "done:           stab    $BFFF",    # (the speaker off: at rest)
          "rest:           lds     savesp",   # (back to BASIC as it was: its bank too)
          "                ldaa    savebnk",
          "                staa    $06",
          "                ldd     savedp",
          "                std     seqp",
          "                ldd     savedp+2",
          "                std     sptmp",
          "                pula",
          "                tap",
          "                rts",
          f"                org     ${mk.ESC_END:02X}00",
          "fin:            stab    $BFFF",    # (B: the mode, the speaker off, 7 cycles after the last bit)
          "                jmp     rest"]
    return L


def speaker(asm):
    """an include for a program making its play lists as it runs: speak (X:
    a play list, 3 bytes an entry as program()'s, its last sound one that
    ends (a final); interrupts off while it speaks, BASIC's state kept), the
    signature (v_sig, 16 bytes) and the routines; the include's own code
    assembles where it is put, the routines at $6000-$A1FF"""
    M = mk.MODE
    L = ["; made by tools/banked.py (don't edit): the banked player, speak (X: a play list)",
         "seqp            equ     $90", "sptmp           equ     $92",
         "speak:          tpa",
         "                psha",
         "                sts     savesp",
         "                sei",
         "                ldd     seqp",
         "                std     savedp",
         "                ldd     sptmp",
         "                std     savedp+2",
         "                ldaa    $06",
         "                staa    savebnk",
         "                stx     seqp",     # (the first entry played straight away)
         "                ldab    0,x",
         "                stab    $06",
         "                ldx     1,x",
         "                txs",
         f"                ldaa    #${M | 0x80:02X}",
         "                pulb",
         "                stab    sp_js+1",
         f"                ldab    #${M:02X}",
         "sp_js:          jmp     $0000",
         "v_sig:          fcb     " + ",".join(f"${c:02X}" for c in SIGNATURE),
         "savesp:         rmb     2",
         "savedp:         rmb     4",
         "savebnk:        rmb     1",
         "sp_here:        set     *"]
    L += routines()
    L += ["                org     sp_here"]
    open(asm, "w").write("\n".join(L) + "\n")
