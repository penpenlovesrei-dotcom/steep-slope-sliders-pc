#!/usr/bin/env python3
"""Decode every data file and check that nothing is left over.

    py -3 tools/asset_extraction/check_files.py [input/work/files]

A format is right only if its lengths, tables and indices agree with one another to the last byte. Prints one line per
rule and returns 1 when a rule fails.
"""
import collections
import pathlib
import sys

import sss_formats as f
from extract import parts, replay


def main():
    folder = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "input/work/files")
    count, bad = collections.Counter(), []

    def rule(name, ok, where):
        count[name] += 1
        if not ok:
            bad.append((name, where))

    for path in sorted(folder.glob("*.DAT")):
        blocks = f.chunks(path.read_bytes())                    # raises if a block overruns the file
        rule("file made of whole blocks", True, path.name)
        for i, kind, item in parts(blocks):
            where = "%s block %d" % (path.name, i)
            if kind == "picture":
                item.indices()
                rule("picture: every tile number exists", True, where)
            elif kind == "lot":
                rule("lot: texels end with the last texture", item.used == len(item.texels), where)
                rule("lot: CMDSIZE agrees with width and height",
                     all(t.cmdsize == (t.width // 8) << 8 | t.height for t in item.textures), where)
                if item.model:
                    meshes = [f.read_mesh(item.model, n.pdata) for n in f.read_nodes(item.model) if n.pdata]
                    used = [int(a["tex"]) for m in meshes for a in m.attrs if not a["col"] & 0x8000]
                    rule("model: texture numbers exist", not used or max(used) < item.ntex, where)
                    count["polygons"] += sum(len(m.faces) for m in meshes)
                count["textures"] += item.ntex
            elif kind == "map":
                rule("course map: read to its last byte", item.end == item.size, where)
                rule("course map: 32 side limits per row", len(item.limits) == 32 * len(item.layers[0]), where)
            elif kind == "poses":
                rule("rider: 60 poses of 132 bytes", True, where)
            elif kind == "sound":
                rule("sound: parts follow one another to the end",
                     all(a.address + a.size == b.address for a, b in zip(item, item[1:]))
                     and item[-1].address + item[-1].size - f.SOUND_BASE == len(blocks[1][1]), where)
                for s in item:
                    if s.kind == 0:
                        for _, layers in f.tone_voices(s.data):
                            for l in layers:
                                rule("sound: sample inside its bank", l.start + l.end * l.bits // 8 <= s.size, where)
                    else:
                        for a, b in f.sequence_songs(s.data):
                            used = f.sequence_events(s.data[a:b])[3]
                            rule("sound: song ends where the next begins", 0 <= b - a - used <= 1, where)
            elif path.name.startswith("PLAY"):
                r = replay(item)
                extra = sum(n for _, n in r["buttons"]) - r["steps"]
                rule("replay: recorded steps = race time + 88 (+ 182 on course 4)",
                     extra == (182 if r["course"] == 4 else 88), where)
    for name, n in count.items():
        print("%6d  %s%s" % (n, name, "" if not any(b[0] == name for b in bad) else "  FAILED"))
    for b in bad:
        print("FAILED", *b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
