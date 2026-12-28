#!/usr/bin/env python3
"""Static function discovery for 0.BIN: recursive descent + register constant tracking + pointer scan.

Writes analysis/functions/discovery.json and analysis/functions/seeds.txt (for Ghidra).
Confidence: 'call' = reached by a resolved call from known code; 'pointer' = only a stored
pointer to a plausible prologue; 'entry' = program entry.
"""
import argparse, collections, json, pathlib, struct, sys
R = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(R / "tools/recomp"))
from sh2 import decode
ap = argparse.ArgumentParser()
ap.add_argument("--bin", default=str(R / "input/work/files/0.BIN")); ap.add_argument("--base", type=lambda x: int(x, 0), default=0x06004000)
ap.add_argument("--out", default=str(R / "analysis/functions"))
a = ap.parse_args()
B = pathlib.Path(a.bin).read_bytes(); BASE = a.base; END = BASE + len(B)
w = lambda p: struct.unpack_from(">H", B, p - BASE)[0]
l = lambda p: struct.unpack_from(">I", B, p - BASE)[0]
def norm(p):  # drop cache-through / purge mirror bits
    return p & 0x07FFFFFF if (p >> 29) in (0, 1) else p
inside = lambda p: BASE <= p < END - 1 and not p & 1
WR_N = {"mov","mova","movt","not","neg","negc","swap_b","swap_w","extu_b","extu_w","exts_b","exts_w","add","add_i","sub","subc","subv","addc","addv",
 "and","or","xor","xtrct","shll","shlr","shal","shar","rotl","rotr","rotcl","rotcr","shll2","shll8","shll16","shlr2","shlr8","shlr16","dt","div1",
 "stc_sr","stc_gbr","stc_vbr","sts_mach","sts_macl","sts_pr"}
code = {}          # pc -> Insn
funcs = {}         # entry -> dict
unresolved = []    # indirect transfers not resolved
lit = {}           # literal address -> size
def scan(entry, how):
    if entry in funcs or not inside(entry): return []
    f = funcs[entry] = dict(insns=set(), calls=set(), tail=set(), refs=set(), indirect=[], bad=[], how=how, tables=[])
    new, work, seen = [], [(entry, {})], set()
    while work:
        pc, st = work.pop()
        st = dict(st)
        while True:
            if pc in seen: break
            if not inside(pc): f["bad"].append(pc); break
            i = decode(w(pc), pc)
            if i is None: f["bad"].append(pc); break
            seen.add(pc); code[pc] = i; f["insns"].add(pc)
            ds = None
            if i.slot:
                ds = decode(w(pc + 2), pc + 2)
                if ds is None or ds.slot or ds.name in ("bt", "bf"): f["bad"].append(pc + 2); break
                code[pc + 2] = ds; f["insns"].add(pc + 2); seen.add(pc + 2)
            tgt_before = st.get(i.n) if i.name in ("jsr", "jmp", "bsrf", "braf") else None
            for x in (i, ds):
                if x is None: continue
                if x.name == "movl_pc" and x.target + 4 <= END:
                    lit[x.target] = 4; v = l(x.target); st[x.n] = v; f["refs"].add(v)
                elif x.name == "movw_pc" and x.target + 2 <= END:
                    lit[x.target] = 2; v = w(x.target); st[x.n] = v - 65536 if v & 32768 else v
                elif x.name == "mova": st[0] = x.target
                elif x.name == "mov": 
                    if x.m in st: st[x.n] = st[x.m]
                    else: st.pop(x.n, None)
                elif x.name == "mov_i": st[x.n] = x.imm & 0xFFFFFFFF
                elif x.name == "add_i" and x.n in st: st[x.n] = (st[x.n] + x.imm) & 0xFFFFFFFF
                elif x.name in WR_N or x.name[:3] == "mov":
                    if x.name in ("movb_p", "movw_p", "movl_p"): st.pop(x.m, None)
                    if x.name in ("movb_m", "movw_m", "movl_m"): st.pop(x.n, None)
                    elif x.name in ("movb_l4", "movw_l4", "movb_lg", "movw_lg", "movl_lg"): st.pop(0, None)
                    elif x.n is not None and x.name[4:] not in ("_s", "_s0", "_s4", "_sg"): st.pop(x.n, None)
            nm = i.name
            if nm in ("rts", "rte"): break
            if nm == "bra":
                t = i.target; work.append((t, st)); break
            if nm in ("bt", "bf", "bt_s", "bf_s"):
                work.append((i.target, st)); pc += 4 if i.slot else 2; continue
            if nm == "bsr": f["calls"].add(i.target); new.append((i.target, "call"))
            if nm in ("jsr", "bsrf"):
                t = tgt_before
                if t is not None and nm == "bsrf": t = (t + pc + 4) & 0xFFFFFFFF
                if t is None: f["indirect"].append(pc)
                else: f["calls"].add(norm(t)); new.append((norm(t), "call"))
            if nm in ("bsr", "jsr", "bsrf"):
                for r in range(8): st.pop(r, None)
                pc += 4; continue
            if nm in ("jmp", "braf"):
                t = tgt_before
                if t is not None and nm == "braf": t = (t + pc + 4) & 0xFFFFFFFF
                if t is not None: f["tail"].add(norm(t)); new.append((norm(t), "call")); break
                cases = table(pc, i)
                if cases: f["tables"].append(dict(pc=pc, n=len(cases))); work += [(c, {}) for c in cases]
                else: f["indirect"].append(pc)
                break
            pc += 2
    return new
def table(pc, i):
    """mova T,r0 ; mov.w/l @(r0,rX),rY ; braf/jmp. Bound comes from a preceding cmp/hi|hs|gt immediate."""
    base = size = bound = None
    for q in range(pc + 2, pc - 34, -2):
        x = code.get(q) or (decode(w(q), q) if inside(q) else None)
        if x is None: break
        if x.name == "mova" and base is None: base = x.target
        if x.name in ("movw_l0", "movl_l0", "movb_l0") and size is None: size = {"b": 1, "w": 2, "l": 4}[x.name[3]]
        if x.name in ("cmp_hi", "cmp_hs", "cmp_gt", "cmp_ge") and bound is None:
            for z in range(q - 2, q - 16, -2):
                y = decode(w(z), z)
                if y and y.name == "mov_i" and y.n in (x.m, x.n):
                    bound = y.imm + (x.name in ("cmp_hi", "cmp_gt")); break
    if base is None or size is None or not bound or not 0 < bound < 1024: return None
    out = []
    for k in range(bound):
        p = base + k * size
        if not inside(p): return None
        v = l(p) if size == 4 else struct.unpack_from(">h" if size == 2 else ">b", B, p - BASE)[0]
        t = v if i.name == "jmp" and size == 4 else (pc + 4 + v if i.name == "braf" else base + v)
        if not inside(t) or decode(w(t), t) is None: return None
        out.append(t)
    for k in range(bound): lit[base + k * size] = size
    return out
def drain(q):
    while q:
        e, how = q.pop(); q += scan(e, how)
drain([(BASE, "entry")])
n0 = len(funcs)
def prologue(p):
    n = 0
    for q in range(p, min(p + 24, END - 1), 2):
        i = decode(w(q), q)
        if i is None: return False
        if i.name == "stsl_pr" or (i.name == "movl_m" and i.n == 15 and i.m >= 8): return True
        if i.slot: return i.name == "rts"
        n += 1
    return False
while True:
    cand = set()
    for p in range(BASE, END - 3, 4):
        if p in code: continue
        v = norm(l(p))
        if inside(v) and v not in funcs and v not in code and v not in lit and prologue(v): cand.add(v)
    if not cand: break
    drain([(c, "pointer") for c in cand])
callers = collections.defaultdict(set)
for e, f in funcs.items():
    for c in f["calls"] | f["tail"]: callers[c].add(e)
HW = [("VDP1_VRAM",0x05C00000,0x05C7FFFF),("VDP1_FB",0x05C80000,0x05CFFFFF),("VDP1_REG",0x05D00000,0x05D0001F),("VDP2_VRAM",0x05E00000,0x05EFFFFF),
 ("VDP2_CRAM",0x05F00000,0x05F00FFF),("VDP2_REG",0x05F80000,0x05F8011F),("SCU",0x05FE0000,0x05FE00CF),("SCSP_RAM",0x05A00000,0x05AFFFFF),
 ("SCSP_REG",0x05B00000,0x05B00EE3),("CDBLOCK",0x05890000,0x0589FFFF),("SMPC",0x00100000,0x0010007F),("BACKUP",0x00180000,0x0018FFFF),
 ("LWRAM",0x00200000,0x002FFFFF),("BIOS",0x00000100,0x0007FFFF),("SLAVE_FTCSR",0x01000000,0x01FFFFFF),("BIOS_VEC",0x06000000,0x06000FFF)]
def hw(v):
    if v >= 0xFFFFFE00: return "SH2_ONCHIP"
    if 0xC0000000 <= v < 0xC0001000: return "SH2_CACHE_RAM"
    p = norm(v)
    if v >> 29 not in (0, 1): return None
    return next((n for n, lo, hi in HW if lo <= p <= hi), None)
db = []
for e in sorted(funcs):
    f = funcs[e]
    refs = collections.defaultdict(list)
    for v in f["refs"]:
        h = hw(v)
        if h: refs[h].append("0x%08X" % v)
    db.append(dict(address="0x%08X" % e, how=f["how"], n_insns=len(f["insns"]), last="0x%08X" % max(f["insns"] or {e}),
        calls=["0x%08X" % c for c in sorted(f["calls"])], tail_jumps=["0x%08X" % c for c in sorted(f["tail"])],
        callers=["0x%08X" % c for c in sorted(callers[e])], indirect=["0x%08X" % c for c in f["indirect"]], switch_tables=f["tables"],
        hardware=refs, invalid=["0x%08X" % c for c in f["bad"]]))
out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
(out / "discovery.json").write_text(json.dumps(db, indent=1))
(out / "seeds.txt").write_text("\n".join("%08X" % e for e in sorted(funcs) if not funcs[e]["bad"]) + "\n")
hwc = collections.Counter(k for f in db for k in f["hardware"])
print("functions: %d (from entry: %d)  insns: %d  code bytes: %d / %d" % (len(funcs), n0, len(code), 2 * len(code), len(B)))
print("with invalid opcodes:", sum(bool(f["invalid"]) for f in db), " unresolved indirect:", sum(len(f["indirect"]) for f in db), " tables:", sum(len(f["switch_tables"]) for f in db))
print("hardware refs (functions):", dict(hwc))
print("code range 0x%08X-0x%08X" % (min(code), max(code)))
ops = collections.Counter(i.name for i in code.values()); print("distinct ops", len(ops)); print(ops.most_common())
