"""Check the decoder against GNU objdump (-m sh2) for all 65536 opcodes: validity, mnemonic, operands."""
import pathlib, re, subprocess, sys, struct, tempfile, os, shutil
R = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(R / "tools/recomp"))
from sh2 import decode
OBJ = os.environ.get("SH_OBJDUMP", r"C:\DreamSDK\opt\toolchains\dc\sh-elf\bin\sh-elf-objdump.exe")
BASE = 0x06000000
def fmt(i):
    """Render an Insn the way objdump does."""
    r = lambda x: "r%d" % x
    n, m, t = i.n, i.m, i.target
    s = i.name; L = {"b": "mov.b", "w": "mov.w", "l": "mov.l"}
    if re.match(r"mov[bwl]_", s):
        o, k = L[s[3]], s[5:]
        a = {"s0": "%s,@(r0,%s)", "s": "%s,@%s", "m": "%s,@-%s"}
        b = {"l0": "@(r0,%s),%s", "l": "@%s,%s", "p": "@%s+,%s"}
        if k in a: return o + " " + a[k] % (r(m), r(n))
        if k in b: return o + " " + b[k] % (r(m), r(n))
        if k == "s4": return o + (" %s,@(%d,%s)" % (r(m), i.disp, r(n)) if o == "mov.l" else " r0,@(%d,%s)" % (i.disp, r(n)))
        if k == "l4": return o + (" @(%d,%s),%s" % (i.disp, r(m), r(n)) if o == "mov.l" else " @(%d,%s),r0" % (i.disp, r(n)))
        if k == "sg": return o + " r0,@(%d,gbr)" % i.disp
        if k == "lg": return o + " @(%d,gbr),r0" % i.disp
        if k == "pc": return "%s %x,%s" % (o, t, r(n))
    if s == "mova": return "mova %x,r0" % t
    if s in ("bra", "bsr", "bt", "bf", "bt_s", "bf_s"): return s.replace("_", ".") + " %x" % t
    if s in ("bsrf", "braf"): return "%s %s" % (s, r(n))
    if s in ("jsr", "jmp"): return "%s @%s" % (s, r(n))
    if s == "tas": return "tas.b @" + r(n)
    if s in ("mac_l", "mac_w"): return "%s @%s+,@%s+" % (s.replace("_", "."), r(m), r(n))
    if s in ("mul_l", "dmulu_l", "dmuls_l", "mulu_w", "muls_w", "swap_b", "swap_w", "extu_b", "extu_w", "exts_b", "exts_w"):
        return "%s %s,%s" % (s.replace("_", "."), r(m), r(n))
    x = re.match(r"(st[sc]|ld[sc])(l?)_(\w+)$", s)
    if x:
        k, l, c = x.groups()
        if k[0] == "s": return "%s%s %s,%s" % (k, ".l" if l else "", c, ("@-" if l else "") + r(n))
        return "%s%s %s,%s" % (k, ".l" if l else "", ("@%s+" if l else "%s") % r(n), c)
    if s == "add_i" or s == "mov_i": return "%s #%d,%s" % (s[:-2], i.imm, r(n))
    if s == "cmp_eq_i": return "cmp/eq #%d,r0" % i.imm
    if s == "trapa": return "trapa #%d" % i.imm
    if s in ("tst_i", "and_i", "xor_i", "or_i"): return "%s #%d,r0" % (s[:-2], i.imm)
    if s in ("tst_b", "and_b", "xor_b", "or_b"): return "%s.b #%d,@(r0,gbr)" % (s[:-2], i.imm)
    s = s.replace("cmp_", "cmp/")
    if m is not None: return "%s %s,%s" % (s, r(m), r(n))
    return s + (" " + r(n) if n is not None else "")
def test_all_opcodes():
    d = tempfile.mkdtemp()
    f = os.path.join(d, "all.bin")
    open(f, "wb").write(b"".join(struct.pack(">H", o) for o in range(65536)))
    txt = subprocess.run([OBJ, "-D", "-z", "-b", "binary", "-m", "sh2", "-EB", "--adjust-vma=0x%x" % BASE, f],
                         capture_output=True, text=True, check=True).stdout
    shutil.rmtree(d)
    seen, bad, valid = 0, [], 0
    for ln in txt.splitlines():
        x = re.match(r"\s*([0-9a-f]+):\t([0-9a-f]{2}) ([0-9a-f]{2}) *\t?(.*)", ln)
        if not x: continue
        pc, op, asm = int(x[1], 16), int(x[2] + x[3], 16), x[4]
        assert op == (pc - BASE) // 2; seen += 1
        asm = re.sub(r"\s*!.*", "", asm); asm = re.sub(r"\s+<.*?>", "", asm); asm = re.sub(r"\s+", " ", asm.replace("\t", " ")).strip()
        asm = asm.replace("0x", "")
        i = decode(op, pc)
        ok = i is None if asm.startswith(".word") else i is not None and fmt(i) == asm
        valid += i is not None
        if not ok: bad.append("%04x objdump=%r ours=%r" % (op, asm, fmt(i) if i else None))
    print("checked", seen, "valid", valid, "mismatches", len(bad)); print("\n".join(bad[:25]))
    assert seen == 65536 and not bad
if __name__ == "__main__": test_all_opcodes()
