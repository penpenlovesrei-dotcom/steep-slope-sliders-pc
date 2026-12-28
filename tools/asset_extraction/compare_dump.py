#!/usr/bin/env python3
"""Look for the content of the disc files, byte for byte, in a memory dump of the running game.

    py -3 tools/asset_extraction/compare_dump.py DUMP.bin [PEEK.txt] [--files input/work/files] [FILE.DAT ...]

DUMP.bin comes from "saturn.exe --dump N": VDP1 VRAM 512K, VDP1 framebuffer 256K, VDP1 registers, VDP2 VRAM 512K,
colour RAM 4K, VDP2 registers 512 bytes. PEEK.txt is the text output of the same run with --peek ADDR:WORDS; it gives
the work RAM. Prints one line per block of data found or missing. Without file names, every .DAT file is tried and only
those with something found are listed.
"""
import argparse
import pathlib
import re
import sys

from sss_formats import FormatError, Lot, Picture, chunks, read_nodes, relocate, u16, u32


def split_dump(d):
    end = len(d)
    return {"vdp1": d[:0x80000], "vdp2": d[end - 0x200 - 0x1000 - 0x80000:end - 0x200 - 0x1000],
            "cram": d[end - 0x200 - 0x1000:end - 0x200]}


def read_peek(path):
    """Memory printed by --peek as {start: bytes}, consecutive lines merged."""
    out, start, data = {}, None, bytearray()
    for line in open(path, encoding="utf-8", errors="replace"):
        m = re.match(r"\s+([0-9A-F]{8}):((?: [0-9A-F]{8})+)\s*$", line)
        if not m:
            continue
        a, b = int(m[1], 16), bytes.fromhex(m[2].replace(" ", ""))
        if start is None or a != start + len(data):
            if start is not None:
                out[start] = bytes(data)
            start, data = a, bytearray()
        data += b
    if start is not None:
        out[start] = bytes(data)
    return out


def pieces(name, blocks):
    """(label, memory, bytes) for everything the game copies unchanged."""
    i = 0
    while i < len(blocks):
        n = len(blocks[i][1])
        try:
            if n == 0x14:
                p = Picture(blocks, i)
                yield "picture %d names" % i, "vdp2", p.names
                yield "picture %d characters" % i, "vdp2", p.chars
                yield "picture %d palette" % i, "cram", p.palette
                i = p.next
                continue
            if n in (12, 16) and i + 4 < len(blocks):
                t = Lot(blocks, i)
                yield "lot %d texels" % i, "vdp1", t.texels
                if t.npal:
                    yield "lot %d palettes" % i, "cram", t.palette_raw
                if t.model:
                    yield "lot %d model" % i, "ram", t
                i = t.next
                continue
        except FormatError:
            pass
        yield "block %d (%d bytes)" % (i, n), "ram", blocks[i][1]
        i += 1


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("dump")
    a.add_argument("peek", nargs="?")
    a.add_argument("names", nargs="*")
    a.add_argument("--files", default="input/work/files")
    o = a.parse_args()
    names = list(o.names)
    peek = o.peek
    if peek and peek.upper().endswith(".DAT"):
        names.insert(0, peek)
        peek = None
    mem = split_dump(open(o.dump, "rb").read())
    ram = read_peek(peek) if peek else {}
    folder = pathlib.Path(o.files)
    for f in ([folder / n for n in names] if names else sorted(folder.glob("*.DAT"))):
        lines, hits = [], 0
        for label, where, data in pieces(f.name, chunks(f.read_bytes())):
            lot = data if isinstance(data, Lot) else None
            if lot:
                data = lot.model
            if len(data) < 32 or not any(data):
                continue
            at = -1
            if where == "ram":
                for start, block in ram.items():
                    k = block.find(data)
                    if k >= 0:
                        at = start + k
            else:
                at = mem[where].find(data)
            same = ""
            if at < 0 and lot and ram:
                same = check_model(ram, lot, mem["cram"])
            hits += at >= 0
            lines.append("  %-28s %7d bytes  %s" % (label, len(data), "%s %X identical" % (where, at) if at >= 0 else
                                                    "no identical copy in %s%s" % (where, same)))
        if names or hits:
            print(f.name)
            print("\n".join(lines))


def check_model(ram, lot, cram):
    """The game patches a model after loading it. Find it by its first table of points, redo the patches (relocate) and
    count what still differs: node transforms are animated, and the colour word of course sections holds a fog number."""
    nodes = read_nodes(lot.model)
    mesh = next((n.pdata for n in nodes if n.pdata), None)
    if mesh is None:
        return ""
    points, count = u32(lot.model, mesh), u32(lot.model, mesh + 4)
    probe = lot.model[points:points + 12 * count]
    found = []                                          # two riders may share a part: keep the best of all the matches
    for start, block in ram.items():
        k = block.find(probe)
        while k >= 0:
            if points <= k <= len(block) - len(lot.model) + points:
                found.append((start, block, k - points))
            k = block.find(probe, k + 4)
    best = None
    for start, block, k in found:
        now = block[k:k + len(lot.model)]
        ranges = []
        for n in nodes:
            if n.pdata:
                t = u32(lot.model, n.pdata + 16)
                ranges.append((t, t + 12 * u32(lot.model, n.pdata + 12)))
        base = next((u16(now, a + 2) - u16(lot.model, a + 2) for lo, hi in ranges for a in range(lo, hi, 12)
                     if not u16(lot.model, a + 6) & 0x8000), 0)
        at = cram.find(lot.palette_raw) if lot.npal else 0x400
        expected = relocate(lot, start + k, base, (at - 0x400) // 32)
        nodes_part = colour = other = 0
        for q, (x, y) in enumerate(zip(expected, now)):
            if x != y:
                if any(n.offset + 4 <= q < n.offset + 0x24 for n in nodes):
                    nodes_part += 1
                elif any(lo <= q < hi and (q - lo) % 12 in (6, 7) for lo, hi in ranges):
                    colour += 1
                else:
                    other += 1
        if best is None or other < best[4]:
            best = start + k, base, nodes_part, colour, other
    return "; patched copy at %X (first texture %d): %d bytes differ in node transforms, %d in colours, %d elsewhere" % best \
        if best else ""


if __name__ == "__main__":
    sys.exit(main())
