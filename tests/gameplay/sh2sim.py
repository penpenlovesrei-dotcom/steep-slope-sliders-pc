"""Small SH-2 simulator, for tests only: runs functions of 0.BIN over a snapshot of the console's memory.

It shares the instruction decoder with the recompiler (tools/recomp/sh2.py) but none of the generated C++, so it
gives a second opinion on what the game's code computes. Basic blocks are turned into Python functions on first use.
An instruction or an address it does not know raises: nothing is skipped in silence.
"""
import pathlib
import struct
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/recomp"))
from sh2 import decode  # noqa: E402

BASE, CODE_END, STOP = 0x06004000, 0x0604F908, 0xDEAD0000
_I, _H, _B = struct.Struct(">I"), struct.Struct(">H"), struct.Struct(">B")
T, PR, MACH, MACL, GBR, Q, MM = 16, 17, 18, 19, 20, 21, 22          # places in Cpu.r after r0-r15


def s32(v):
    return v - 0x100000000 if v & 0x80000000 else v


def _sx8(v):
    return v | 0xFFFFFF00 if v & 0x80 else v


def _sx16(v):
    return v | 0xFFFF0000 if v & 0x8000 else v


class Cpu:
    def __init__(self, high, low, code):
        """high: 1 MB at 06000000. low: 1 MB at 00200000. code: 0.BIN, for the instructions."""
        self.high, self.low, self.code = bytearray(high), bytearray(low), code
        self.r = [0] * 23
        self.r[GBR] = 0x060FFC00
        self.div = {}
        self.stubs = {}                              # address -> value for r0, or a function of the registers giving it, run in its place
        self.blocks = {}
        self.count = 0

    # --- memory -------------------------------------------------------------
    def _at(self, a):
        k = a & 0x1FFFFFFF
        if 0x06000000 <= k < 0x06100000:
            return self.high, k - 0x06000000
        if 0x00200000 <= k < 0x00300000:
            return self.low, k - 0x00200000
        raise RuntimeError("address %08X is not simulated" % a)

    def l4(self, a):
        if a >> 20 == 0x60:
            return _I.unpack_from(self.high, a & 0xFFFFF)[0]
        if a >= 0xFFFFFF00:
            return self.div[a & 0xDF]
        m, o = self._at(a)
        return _I.unpack_from(m, o)[0]

    def l2(self, a):
        m, o = self._at(a)
        return _sx16(_H.unpack_from(m, o)[0])

    def l1(self, a):
        m, o = self._at(a)
        return _sx8(m[o])

    def s4(self, a, v):
        if a >> 20 == 0x60:
            _I.pack_into(self.high, a & 0xFFFFF, v)
        elif a >= 0xFFFFFF00:
            self._div_write(a & 0xDF, v)
        else:
            m, o = self._at(a)
            _I.pack_into(m, o, v)

    def s2(self, a, v):
        m, o = self._at(a)
        _H.pack_into(m, o, v & 0xFFFF)

    def s1(self, a, v):
        m, o = self._at(a)
        m[o] = v & 0xFF

    def _div_write(self, reg, v):
        """The SH7604 division unit: DVSR 00, DVDNT 04, DVCR 08, DVDNTH 10, DVDNTL 14, copies of the result at 18 and 1C (all mirrored 20 higher)."""
        d = self.div
        d[reg] = v
        if reg not in (0x04, 0x14):
            return
        if reg == 0x04:
            d[0x10] = 0xFFFFFFFF if v & 0x80000000 else 0
        n = s32(d[0x10]) << 32 | v
        by = s32(d[0x00])
        q = 0 if not by else abs(n) // abs(by)
        if by and (n < 0) != (by < 0):
            q = -q
        if not by or not -0x80000000 <= q <= 0x7FFFFFFF:
            d[0x08] = d.get(0x08, 0) | 1
            q, rem = (-0x80000000 if (n < 0) != (by < 0) else 0x7FFFFFFF), 0
        else:
            rem = n - q * by
        d[0x04] = d[0x14] = q & 0xFFFFFFFF
        d[0x10] = rem & 0xFFFFFFFF
        d[0x18], d[0x1C] = d[0x10], d[0x14]

    # --- translation ----------------------------------------------------------
    def _op(self, i):
        """One instruction, branches excepted, as Python source."""
        n, m, imm, d = i.n, i.m, i.imm, i.disp
        N, M = "r[%s]" % n, "r[%s]" % m
        k = i.name
        F = 0xFFFFFFFF
        u = lambda f, a: struct.unpack_from(f, self.code, a - BASE)[0]
        if k == "movl_pc": return "%s=%d" % (N, u(">I", i.target))
        if k == "movw_pc": return "%s=%d" % (N, _sx16(u(">H", i.target)))
        if k == "mova": return "r[0]=%d" % i.target
        if k == "mov_i": return "%s=%d" % (N, imm & F)
        if k == "add_i": return "%s=(%s+%d)&%d" % (N, N, imm, F)
        if k == "cmp_eq_i": return "r[16]=r[0]==%d" % (imm & F)
        simple = {
            "mov": "{N}={M}", "add": "{N}=({N}+{M})&F", "sub": "{N}=({N}-{M})&F", "and": "{N}&={M}", "or": "{N}|={M}",
            "xor": "{N}^={M}", "not": "{N}={M}^F", "neg": "{N}=-{M}&F", "tst": "r[16]=not {N}&{M}",
            "cmp_eq": "r[16]={N}=={M}", "cmp_hs": "r[16]={N}>={M}", "cmp_hi": "r[16]={N}>{M}",
            "cmp_ge": "r[16]=({N}^0x80000000)>=({M}^0x80000000)", "cmp_gt": "r[16]=({N}^0x80000000)>({M}^0x80000000)",
            "cmp_pz": "r[16]={N}<0x80000000", "cmp_pl": "r[16]=0<{N}<0x80000000",
            "extu_b": "{N}={M}&255", "extu_w": "{N}={M}&65535", "exts_b": "{N}=sx8({M}&255)", "exts_w": "{N}=sx16({M}&65535)",
            "shll": "r[16]={N}>>31;{N}={N}<<1&F", "shal": "r[16]={N}>>31;{N}={N}<<1&F", "shlr": "r[16]={N}&1;{N}>>=1",
            "shar": "r[16]={N}&1;{N}={N}>>1|{N}&0x80000000", "shll2": "{N}={N}<<2&F", "shll8": "{N}={N}<<8&F",
            "shll16": "{N}={N}<<16&F", "shlr2": "{N}>>=2", "shlr8": "{N}>>=8", "shlr16": "{N}>>=16",
            "rotl": "r[16]={N}>>31;{N}=({N}<<1|{N}>>31)&F", "rotr": "r[16]={N}&1;{N}={N}>>1|({N}&1)<<31",
            "rotcl": "t={N}>>31;{N}=({N}<<1|r[16])&F;r[16]=t", "rotcr": "t={N}&1;{N}={N}>>1|int(r[16])<<31;r[16]=t",
            "swap_w": "{N}=({M}>>16|{M}<<16)&F", "swap_b": "{N}={M}&0xFFFF0000|({M}&255)<<8|{M}>>8&255",
            "xtrct": "{N}=({N}>>16|{M}<<16)&F", "dt": "{N}=({N}-1)&F;r[16]={N}==0", "movt": "{N}=int(r[16])",
            "clrt": "r[16]=0", "sett": "r[16]=1", "nop": "pass", "clrmac": "r[18]=r[19]=0",
            "sts_mach": "{N}=r[18]", "sts_macl": "{N}=r[19]", "sts_pr": "{N}=r[17]", "lds_mach": "r[18]={N}",
            "lds_macl": "r[19]={N}", "lds_pr": "r[17]={N}", "stc_gbr": "{N}=r[20]",
            "stsl_pr": "{N}=({N}-4)&F;c.s4({N},r[17])", "stsl_macl": "{N}=({N}-4)&F;c.s4({N},r[19])",
            "stsl_mach": "{N}=({N}-4)&F;c.s4({N},r[18])", "ldsl_pr": "r[17]=c.l4({N});{N}=({N}+4)&F",
            "ldsl_macl": "r[19]=c.l4({N});{N}=({N}+4)&F", "ldsl_mach": "r[18]=c.l4({N});{N}=({N}+4)&F",
            "mul_l": "r[19]={N}*{M}&F", "muls_w": "r[19]=s32(sx16({N}&65535))*s32(sx16({M}&65535))&F",
            "mulu_w": "r[19]=({N}&65535)*({M}&65535)",
            "dmuls_l": "t=s32({N})*s32({M});r[19]=t&F;r[18]=t>>32&F", "dmulu_l": "t={N}*{M};r[19]=t&F;r[18]=t>>32",
            "mac_l": "t=s32(c.l4({N}));{N}=({N}+4)&F;t=t*s32(c.l4({M}))+(r[18]<<32|r[19]);{M}=({M}+4)&F;r[19]=t&F;r[18]=t>>32&F",
            "addc": "t={N}+{M}+r[16];{N}=t&F;r[16]=t>>32", "subc": "t={N}-{M}-r[16];{N}=t&F;r[16]=t<0",
            "negc": "t=-{M}-r[16];{N}=t&F;r[16]=t<0", "div0u": "r[21]=r[22]=r[16]=0",
            "div0s": "r[21]={N}>>31;r[22]={M}>>31;r[16]=r[21]!=r[22]", "div1": "div1(r,%s,%s)" % (n, m),
            "cmp_str": "t={N}^{M};r[16]=not(t&255 and t&65280 and t&0xFF0000 and t>>24)",
        }
        if k in simple:
            return simple[k].replace("{N}", N).replace("{M}", M).replace("F;", "%d;" % F).replace("&F", "&%d" % F).replace("^F", "^%d" % F)
        if k in ("tst_i", "and_i", "or_i", "xor_i"):
            return {"tst_i": "r[16]=not r[0]&%d", "and_i": "r[0]&=%d", "or_i": "r[0]|=%d", "xor_i": "r[0]^=%d"}[k] % imm
        if k[:3] == "mov" and k[4] == "_":           # loads and stores: mov<size>_<kind>
            z = {"b": 1, "w": 2, "l": 4}[k[3]]
            L, S, kind = "c.l%d" % z, "c.s%d" % z, k[5:]
            narrow = d is not None and z < 4         # the short forms of byte and word use r0
            if kind == "l": return "%s=%s(%s)" % (N, L, M)
            if kind == "s": return "%s(%s,%s)" % (S, N, M)
            if kind == "l0": return "%s=%s((r[0]+%s)&%d)" % (N, L, M, F)
            if kind == "s0": return "%s((r[0]+%s)&%d,%s)" % (S, N, F, M)
            if kind == "p": return "t=%s;%s=(%s+%d)&%d;%s=%s(t)" % (M, M, M, z, F, N, L)
            if kind == "m": return "t=%s;%s=(%s-%d)&%d;%s(%s,t)" % (M, N, N, z, F, S, N)
            if kind == "l4": return "%s=%s((%s+%d)&%d)" % ("r[0]" if narrow else N, L, M if m is not None else N, d, F)
            if kind == "s4": return "%s((%s+%d)&%d,%s)" % (S, N, d, F, "r[0]" if narrow else M)
            if kind == "lg": return "r[0]=%s(r[20]+%d)" % (L, d)
            if kind == "sg": return "%s(r[20]+%d,r[0])" % (S, d)
        raise RuntimeError("%08X: %s is not simulated" % (i.pc, k))

    def _block(self, pc):
        out, start = [], pc
        while True:
            i = decode(struct.unpack_from(">H", self.code, pc - BASE)[0], pc)
            if i is None:
                raise RuntimeError("%08X is not an instruction" % pc)
            slot = self._op(decode(struct.unpack_from(">H", self.code, pc + 2 - BASE)[0], pc + 2)) if i.slot else ""
            k = i.name
            if k in ("bra", "bsr"):
                out += (["r[17]=%d" % (pc + 4)] if k == "bsr" else []) + [slot, "return %d" % i.target]
            elif k in ("bt", "bf"):
                out += ["return %d if r[16] else %d" % ((i.target, pc + 2) if k == "bt" else (pc + 2, i.target))]
            elif k in ("bt_s", "bf_s"):
                out += ["b=r[16]", slot, "return %d if b else %d" % ((i.target, pc + 4) if k == "bt_s" else (pc + 4, i.target))]
            elif k == "rts":
                out += ["b=r[17]", slot, "return b"]
            elif k in ("jsr", "jmp", "bsrf", "braf"):
                out += ["b=r[%d]%s" % (i.n, "" if k[0] == "j" else "+%d&%d" % (pc + 4, 0xFFFFFFFF))]
                out += (["r[17]=%d" % (pc + 4)] if k in ("jsr", "bsrf") else []) + [slot, "return b"]
            else:
                out += [self._op(i)]
                pc += 2
                continue
            break
        env = {"s32": s32, "sx8": _sx8, "sx16": _sx16, "div1": _div1}
        exec("def f(c,r):\n " + "\n ".join(x for x in out if x), env)
        self.blocks[start] = env["f"]
        return env["f"]

    def call(self, address, *args, limit=5_000_000):
        """Run a function with r4-r7 = args; its r0, unsigned."""
        r, blocks, stubs = self.r, self.blocks, self.stubs
        for k, v in enumerate(args):
            r[4 + k] = v & 0xFFFFFFFF
        r[15], r[PR], pc = 0x060FF000, STOP, address
        while pc != STOP:
            if pc in stubs:
                f = stubs[pc]
                r[0], pc = f(r) if callable(f) else f, r[PR]
                continue
            pc = (blocks.get(pc) or self._block(pc))(self, r)
            limit -= 1
            if not limit:
                raise RuntimeError("%08X does not return" % address)
        return r[0]


def _div1(r, n, m):
    old, q = r[MM], r[Q]
    r[Q] = r[n] >> 31
    v = (r[n] << 1 | int(r[T])) & 0xFFFFFFFF
    if q == old:
        w = v - r[m]
        carry = w < 0
    else:
        w = v + r[m]
        carry = w > 0xFFFFFFFF
    r[n] = w & 0xFFFFFFFF
    r[Q] = r[Q] ^ old ^ int(carry)
    r[T] = r[Q] == old
