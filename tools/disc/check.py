#!/usr/bin/env python3
"""Check the discs' working copies against their manifest.json, for instance after a copy to another PC.

    py -3 tools/disc/check.py            # input/work, input/europe, input/japan
"""
import hashlib
import json
import pathlib
import sys

INPUT = pathlib.Path(__file__).resolve().parents[2] / "input"


def check(folder):
    if not (folder / "manifest.json").exists(): return ["no manifest.json"]
    man, wrong = json.loads((folder / "manifest.json").read_text(encoding="utf-8")), []
    if not (folder / "disc.cue").exists(): wrong.append("no disc.cue")
    if not (folder / "disc.bin").exists(): return wrong + ["no disc.bin"]
    starts = [t["bin_sector"] * 2352 for t in man["tracks"]] + [(folder / "disc.bin").stat().st_size]
    with open(folder / "disc.bin", "rb") as f:
        for t, start, end in zip(man["tracks"], starts, starts[1:]):     # a track's sum holds the silence before it too
            f.seek(start)
            h, left = hashlib.sha256(), end - start
            while left and (b := f.read(min(left, 1 << 22))): h.update(b); left -= len(b)
            if left or h.hexdigest() != t["sha256_2352"]: wrong.append(f"track {t['number']}")
    for e in man["files"]:
        if e["dir"] or "sha256" not in e: continue         # music: in the tracks
        p = folder / "files" / e["path"]
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != e["sha256"]: wrong.append(e["path"])
    return wrong


def main():
    bad = False
    for name in ("work", "europe", "japan"):
        wrong = check(INPUT / name)
        bad |= bool(wrong)
        print("FAIL" if wrong else "PASS", name, ", ".join(wrong[:8]))
    sys.exit(bad)


if __name__ == "__main__":
    main()
