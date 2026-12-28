#!/usr/bin/env python3
"""Line up another version's 0.BIN with the American one: where each address went, and what really changed.

    py -3 tools/analysis/align_versions.py input/europe/files/0.BIN [--find 0604AB24 ...] [--changes OUT.txt] [--write eu]

--write makes source/versions/moves_eu.inc, which the build and the tests read.

What depends on where the linker put things is masked (addresses in the work RAM, branch and pc-relative displacements),
runs of words that exist once in each file are paired, and the gaps between two pairs are compared word by word.
An address inside the file goes where its words went. A variable after the file's end has no words: it goes where the
pairs of literals that hold it say, and every pair must agree (the votes are printed).
"""
import argparse
import bisect
import collections
import difflib
import pathlib
import struct

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE, RUN = 0x06004000, 12


def words(path):
    b = pathlib.Path(path).read_bytes()
    b += bytes(-len(b) % 4)
    return list(struct.unpack(f">{len(b) // 2}H", b))


def ram(v): return 0x06004000 <= v < 0x06100000


def masked(w):
    out = list(w)
    for i, v in enumerate(w):
        top = v >> 12
        if top in (0xA, 0xB): out[i] = top << 12
        elif top in (0x9, 0xD) or v >> 8 in (0x89, 0x8B, 0x8D, 0x8F, 0xC7): out[i] = v & 0xFF00
    for i in range(0, len(w) - 1, 2):
        if ram((w[i] << 16 | w[i + 1]) & 0xDFFFFFFF): out[i], out[i + 1] = -1, -2
    return out


def anchors(a, b):
    """Pairs (i, j) of positions whose next RUN words are the same and unique on each side, in increasing order."""
    def once(x):
        seen = collections.defaultdict(list)
        for i in range(len(x) - RUN + 1):
            k = tuple(x[i:i + RUN])
            if len(set(k)) > 4: seen[k].append(i)
        return {k: v[0] for k, v in seen.items() if len(v) == 1}
    oa, ob = once(a), once(b)
    pairs = sorted((i, ob[k]) for k, i in oa.items() if k in ob)
    tails, at, back = [], [], [None] * len(pairs)           # the longest increasing run of pairs
    for n, (_, j) in enumerate(pairs):
        k = bisect.bisect_left(tails, j)
        if k == len(tails): tails.append(j); at.append(n)
        else: tails[k] = j; at[k] = n
        back[n] = at[k - 1] if k else None
    out, n = [], at[-1] if at else None
    while n is not None: out.append(pairs[n]); n = back[n]
    return out[::-1]


def align(wa, wb):
    """[(i, j, length)] of the words that go together."""
    a, b = masked(wa), masked(wb)
    blocks, i0, j0 = [], 0, 0
    def add(i, j, n):
        if n and blocks and blocks[-1][0] + blocks[-1][2] == i and blocks[-1][1] + blocks[-1][2] == j: blocks[-1][2] += n
        elif n: blocks.append([i, j, n])
    for i, j in anchors(a, b) + [(len(a), len(b))]:
        if i < i0 or j < j0: continue
        n = 0                                               # back from the anchor, forward from the last pair
        while i - n > i0 and j - n > j0 and a[i - n - 1] == b[j - n - 1]: n += 1
        s = difflib.SequenceMatcher(None, a[i0:i - n], b[j0:j - n], False) if (i - n - i0) * (j - n - j0) < 4e6 else None
        for x, y, k in s.get_matching_blocks() if s else (): add(i0 + x, j0 + y, k)
        add(i - n, j - n, n)
        k = 0
        while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]: k += 1
        add(i, j, k)
        i0, j0 = i + k, j + k
    return blocks


class Map:
    def __init__(self, other, us=ROOT / "input/work/files/0.BIN"):
        self.a, self.b = words(us), words(other)
        self.blocks = align(self.a, self.b)
        self.starts = [b[0] for b in self.blocks]
        self.votes = collections.defaultdict(collections.Counter)       # a literal's value: those in its place
        for i, j, n in self.blocks:
            for k in range(n - 1):
                if (i + k) % 2 or (j + k) % 2: continue
                x, y = self.a[i + k] << 16 | self.a[i + k + 1], self.b[j + k] << 16 | self.b[j + k + 1]
                if ram(x & 0xDFFFFFFF) and ram(y & 0xDFFFFFFF): self.votes[x & 0xDFFFFFFF][y & 0xDFFFFFFF] += 1

    def code(self, address):
        """Where the word at `address` went, and how many words around it moved with it; None if it has no pair."""
        i = (address - BASE) // 2
        k = bisect.bisect_right(self.starts, i) - 1
        if k < 0 or i >= self.blocks[k][0] + self.blocks[k][2]: return None
        return BASE + 2 * (i - self.blocks[k][0] + self.blocks[k][1]), self.blocks[k][2]

    def find(self, address):
        """(address there or None, the proof in words)."""
        votes = self.votes.get(address)
        if address < BASE + 2 * len(self.a):
            c = self.code(address)
            ok = c and (not votes or votes.most_common(1)[0][0] == c[0])
            return (c[0] if ok else None), f"{c[1]} words around" if c else "no pair" + (f", literals {fmt(votes)}" if votes else "")
        if votes: return (next(iter(votes)) if len(votes) == 1 else None), f"literals {fmt(votes)}"
        near = sorted(self.votes)                           # no literal: between two variables that moved alike
        k = bisect.bisect(near, address)
        lo, hi = near[k - 1], near[k] if k < len(near) else None
        if hi and len(self.votes[lo]) == len(self.votes[hi]) == 1:
            dl, dh = next(iter(self.votes[lo])) - lo, next(iter(self.votes[hi])) - hi
            if dl == dh: return address + dl, f"between {lo:08X} and {hi:08X}, both moved by {dl:+X}"
            return None, f"between {lo:08X} ({dl:+X}) and {hi:08X} ({dh:+X})"
        return None, "no literal"


    def moves(self):
        """[(first, last, by)] in the American program's order: its words' runs, then its variables', each range moved as one."""
        out = []
        for i, j, n in self.blocks:                         # words changed in place are in the range of those around them
            by = 2 * (j - i)
            if out and out[-1][2] == by and i - self_end(out[-1]) <= 16: out[-1][1] = BASE + 2 * (i + n) - 1
            elif n >= 16: out.append([BASE + 2 * i, BASE + 2 * (i + n) - 1, by])
        code = [r for r in out if r[1] - r[0] >= 31]
        end = BASE + 2 * len(self.a)
        votes = {v: c for v, c in self.votes.items() if v >= end}
        total = collections.Counter()                       # how far most variables moved
        for v, c in votes.items():
            for to, n in c.items(): total[to - v] += n
        usual = total.most_common(1)[0][0]
        merged = []                                         # [first, last, by, votes]
        for v in sorted(votes):                             # misplaced pairs say something else altogether
            near = [(n, to - v) for to, n in votes[v].items() if abs(to - v - usual) < 0x400]
            if not near: continue
            n, by = max(near)
            if merged and merged[-1][2] == by: merged[-1][1] = v + 3; merged[-1][3] += n
            else: merged.append([v, v + 3, by, n])
        merged = [r[:3] for r in merged]
        return code + merged


def self_end(row): return (row[1] + 1 - BASE) // 2


def fmt(votes): return ", ".join(f"{v:08X} x{n}" for v, n in votes.most_common(4))


def changes(m, out):
    """What is only on one side, between two pairs."""
    ends = [(0, 0, 0)] + [tuple(b) for b in m.blocks] + [(len(m.a), len(m.b), 0)]
    with open(out, "w", encoding="ascii") as f:
        for (i, j, n), (x, y, _) in zip(ends, ends[1:]):
            wa, wb = m.a[i + n:x], m.b[j + n:y]
            if wa or wb:
                show = lambda w: " ".join("%04X" % v for v in w[:24]) + (f" ... ({len(w)} words)" if len(w) > 24 else "")
                f.write(f"{BASE + 2 * (i + n):08X} [{show(wa)}]\n{BASE + 2 * (j + n):08X} [{show(wb)}]\n\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("other")
    ap.add_argument("--find", nargs="*", default=[])
    ap.add_argument("--changes")
    ap.add_argument("--write", choices=("eu", "jp"))
    a = ap.parse_args()
    m = Map(a.other)
    print(f"{sum(b[2] for b in m.blocks)} of {len(m.a)} words paired with {len(m.b)}, in {len(m.blocks)} runs")
    for s in a.find:
        to, why = m.find(int(s, 16))
        print(s, f"{to:08X}" if to else "--------", why)
    if a.changes: changes(m, a.changes)
    if a.write:
        rows = m.moves()
        for r, s in zip(rows, rows[1:]):
            if s[0] <= r[1] or s[0] + s[2] <= r[1] + r[2]: raise SystemExit(f"ranges out of order: {r[0]:08X}, {s[0]:08X}")
        out = ROOT / f"source/versions/moves_{a.write}.inc"
        out.write_text("// Made by tools/analysis/align_versions.py\n" + "".join(
            "{0x%08X, 0x%08X, %s0x%X},\n" % (x, y, "-" if by < 0 else "", abs(by)) for x, y, by in rows), encoding="ascii")
        print(f"{out.name}: {len(rows)} ranges")


if __name__ == "__main__":
    main()
