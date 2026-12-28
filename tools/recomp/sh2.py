"""SH-2 (SH7604) instruction decoder. Single source of truth for analysis and recompilation.

decode(op, pc) -> Insn or None when the opcode is not a SH-2 instruction (never guessed).
"""
from collections import namedtuple

# n, m: register fields. imm: immediate, already sign/zero-extended. disp: scaled byte displacement.
# target: absolute address for PC-relative branches, loads and MOVA. slot: has a delay slot.
Insn = namedtuple("Insn", "pc op name n m imm disp target slot")

_T = {}
def _d(name, pat, slot=False):
    """pat: 4 hex digits; n/m = register nibble, d = disp, i = imm."""
    mask = val = 0
    for c in pat:
        mask <<= 4; val <<= 4
        if c not in "nmdi":
            mask |= 15; val |= int(c, 16)
    _T.setdefault(int(pat[0], 16), []).append((mask, val, name, pat, slot))

for _l in """
stc_sr 0n02|stc_gbr 0n12|stc_vbr 0n22|bsrf 0n03 S|braf 0n23 S|movb_s0 0nm4|movw_s0 0nm5|movl_s0 0nm6|mul_l 0nm7
clrt 0008|sett 0018|clrmac 0028|nop 0009|div0u 0019|movt 0n29|rts 000B S|sleep 001B|rte 002B S
sts_mach 0n0A|sts_macl 0n1A|sts_pr 0n2A|movb_l0 0nmC|movw_l0 0nmD|movl_l0 0nmE|mac_l 0nmF|movl_s4 1nmd
movb_s 2nm0|movw_s 2nm1|movl_s 2nm2|movb_m 2nm4|movw_m 2nm5|movl_m 2nm6|div0s 2nm7|tst 2nm8|and 2nm9|xor 2nmA|or 2nmB
cmp_str 2nmC|xtrct 2nmD|mulu_w 2nmE|muls_w 2nmF
cmp_eq 3nm0|cmp_hs 3nm2|cmp_ge 3nm3|div1 3nm4|dmulu_l 3nm5|cmp_hi 3nm6|cmp_gt 3nm7|sub 3nm8|subc 3nmA|subv 3nmB
add 3nmC|dmuls_l 3nmD|addc 3nmE|addv 3nmF
shll 4n00|dt 4n10|shal 4n20|shlr 4n01|cmp_pz 4n11|shar 4n21|stsl_mach 4n02|stsl_macl 4n12|stsl_pr 4n22
stcl_sr 4n03|stcl_gbr 4n13|stcl_vbr 4n23|rotl 4n04|rotcl 4n24|rotr 4n05|cmp_pl 4n15|rotcr 4n25
ldsl_mach 4n06|ldsl_macl 4n16|ldsl_pr 4n26|ldcl_sr 4n07|ldcl_gbr 4n17|ldcl_vbr 4n27
shll2 4n08|shll8 4n18|shll16 4n28|shlr2 4n09|shlr8 4n19|shlr16 4n29|lds_mach 4n0A|lds_macl 4n1A|lds_pr 4n2A
jsr 4n0B S|tas 4n1B|jmp 4n2B S|ldc_sr 4n0E|ldc_gbr 4n1E|ldc_vbr 4n2E|mac_w 4nmF|movl_l4 5nmd
movb_l 6nm0|movw_l 6nm1|movl_l 6nm2|mov 6nm3|movb_p 6nm4|movw_p 6nm5|movl_p 6nm6|not 6nm7|swap_b 6nm8|swap_w 6nm9
negc 6nmA|neg 6nmB|extu_b 6nmC|extu_w 6nmD|exts_b 6nmE|exts_w 6nmF|add_i 7nii
movb_s4 80nd|movw_s4 81nd|movb_l4 84nd|movw_l4 85nd|cmp_eq_i 88ii|bt 89dd|bf 8Bdd|bt_s 8Ddd S|bf_s 8Fdd S
movw_pc 9ndd|bra Addd S|bsr Bddd S
movb_sg C0dd|movw_sg C1dd|movl_sg C2dd|trapa C3ii|movb_lg C4dd|movw_lg C5dd|movl_lg C6dd|mova C7dd
tst_i C8ii|and_i C9ii|xor_i CAii|or_i CBii|tst_b CCii|and_b CDii|xor_b CEii|or_b CFii|movl_pc Dndd|mov_i Enii
""".replace("\n", "|").split("|"):
    if _l.strip():
        _p = _l.split(); _d(_p[0], _p[1], len(_p) > 2)

NAMES = sorted(t[2] for v in _T.values() for t in v)
_SIGNED = {"add_i", "mov_i", "cmp_eq_i"}
_SCALE = {"movl_s4": 4, "movl_l4": 4, "movb_s4": 1, "movw_s4": 2, "movb_l4": 1, "movw_l4": 2,
          "movb_sg": 1, "movw_sg": 2, "movl_sg": 4, "movb_lg": 1, "movw_lg": 2, "movl_lg": 4}

def decode(op, pc=0):
    for mask, val, name, pat, slot in _T.get(op >> 12, ()):
        if op & mask != val:
            continue
        n = m = imm = disp = target = None
        w = 0
        for i, c in enumerate(pat):
            nib = (op >> (12 - 4 * i)) & 15
            if c == "n": n = nib
            elif c == "m": m = nib
            elif c in "id": w = (w << 4) | nib
        if "i" in pat:
            imm = w - 256 if name in _SIGNED and w & 128 else w
        elif name in _SCALE:
            disp = w * _SCALE[name]
        elif name in ("bt", "bf", "bt_s", "bf_s"):
            target = (pc + 4 + (w - 256 if w & 128 else w) * 2) & 0xFFFFFFFF
        elif name in ("bra", "bsr"):
            target = (pc + 4 + (w - 4096 if w & 2048 else w) * 2) & 0xFFFFFFFF
        elif name == "movw_pc":
            target = pc + 4 + w * 2
        elif name in ("movl_pc", "mova"):
            target = (pc & ~3) + 4 + w * 4
        return Insn(pc, op, name, n, m, imm, disp, target, slot)
    return None
