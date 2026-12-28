#!/usr/bin/env python3
"""Disassemble 0.BIN with literals resolved: dis.py ADDR [COUNT] (hex address; stops after an rts when COUNT is omitted)."""
import pathlib, struct, sys
R = pathlib.Path(__file__).resolve().parents[2]; sys.path.insert(0, str(R / "tools/recomp"))
from sh2 import decode
B = (R / "input/work/files/0.BIN").read_bytes(); BASE = 0x06004000
def u(f, p): return struct.unpack_from(f, B, p - BASE)[0]
def text(p):
    b = B[p - BASE:p - BASE + 24].split(b"\0")[0]
    return ' "%s"' % b.decode() if len(b) > 3 and all(32 <= c < 127 for c in b) else ""
p = int(sys.argv[1], 16); n = int(sys.argv[2]) if len(sys.argv) > 2 else 0; k = 0
while (k < n) if n else (k < 400):
    i = decode(u(">H", p), p); s = "????"
    if i:
        a = [("r%d" % i.m) if i.m is not None else "", ("r%d" % i.n) if i.n is not None else ""]
        s = "%-9s %s" % (i.name, ",".join(x for x in a if x))
        if i.imm is not None: s += " #%d" % i.imm
        if i.disp is not None: s += " +%d" % i.disp
        if i.name == "movl_pc":
            v = u(">I", i.target); s += " =%08X" % v + (text(v) if BASE <= v < BASE + len(B) else "")
        elif i.name == "movw_pc": s += " =%d (%04X)" % (u(">h", i.target), u(">H", i.target))
        elif i.target is not None: s += " ->%08X" % i.target
    print("%08X %04X  %s" % (p, u(">H", p), s)); p += 2; k += 1
    if not n and k > 1 and u(">H", p - 4) == 0x000B: break
