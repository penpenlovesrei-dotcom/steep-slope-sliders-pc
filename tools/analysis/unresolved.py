"""List the computed jumps the recompiler's discovery leaves without a switch table (they would stop at run time)."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "source/recomp"))
from saturnrecomp import sh2  # noqa: E402
from saturnrecomp.recomp import discover  # noqa: E402

toml = (ROOT / "game.toml").read_text(encoding="utf-8")
seeds = [int(x, 16) for x in re.findall(r"0x[0-9A-Fa-f]{8}", re.search(r"^seeds = \[(.*?)\]", toml, re.S | re.M)[1])]
img = sh2.Image((ROOT / "input/work/files/0.BIN").read_bytes(), 0x06004000)
prog = discover.Program(img, [0x06004000] + seeds)
owner = {a: e for e, f in prog.funcs.items() for a in f.code}
rows = []
for a in sorted(owner):
    ins = img.insn(a)
    if ins.op not in ("jmp", "braf") or a in prog.switches:
        continue
    lit = prog._literal_for(a, ins.n) if ins.op == "jmp" else None
    rows.append((a, owner[a], ins.op, ins.n, lit))
bad = [r for r in rows if not (r[4] and r[4][0] == "lit")]
print(f"{len(prog.funcs)} functions, {len(prog.switches)} switches, {len(rows) - len(bad)} jumps to a literal, {len(bad)} unresolved")
for a, e, op, n, lit in bad:
    print(f"{a:08X} in {e:08X}  {op} @r{n}  {lit or ''}")
