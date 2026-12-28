"""The replay editor, on a descent with a real trick.

    py -3 tests/gameplay/test_editor.py [--exe PATH]

First run, on an empty backup memory: a descent on Russia with a back flip off its first bump, brought to its goal by
force (0607FFB8 = 1, a write of the test's), then SAVE in the sixth slot. Second run: the options' REPLAY loads it, EDIT
turns on the slow motion, EFF1 and EFF2 of area B, which the flip opened, saves in the fifth slot and starts the
preview. Third run: the fifth slot is loaded. Checked: the points, the one area opened, the slow motion's pace and
repeat in the preview, and the settings read back by a new process. About two minutes.
Exit code 0 when all is there.
"""
import argparse
import pathlib
import sys
import tempfile

from common import EXE, STEP, play
from test_save import TO_REPLAY, taps, words

REPLAY, LENGTH = 0x06083620, 140                       # words: the header, the counters and the settings
START = ((800, "START"), (1150, "START"))
DESCENT = taps(*START, *((t, "A") for t in range(1300, 1901, 150)), (2010, "START"), (2432, "A"), (2442, "C"),
               *((t, "A") for t in (3130, 3330, 3430, 3530, 3630, 3730)), (4030, "DOWN"), (4130, "A"), (4360, "UP"), (4460, "A"))
LOAD = (*START, (1250, "DOWN"), (1300, "A"), *TO_REPLAY, (1980, "A"))
YES = ((2420, "LEFT"), (2500, "A"))
PREVIEW = 5000
EDIT = taps(*LOAD, (2200, "UP"), (2320, "A"), *YES, (2760, "DOWN"), (2840, "A"), (3000, "RIGHT"),
            *((t, "DOWN") for t in (3060, 3120, 3180, 3240)), (3310, "A"), (3380, "DOWN"), (3450, "A"),        # SLOW: ON
            (3520, "DOWN"), (3590, "A"), (3660, "DOWN"), (3730, "A"),                                          # EFF1: RPT1
            (3800, "DOWN"), (3870, "A"), (3940, "DOWN"), (4010, "A"),                                          # EFF2: COL1
            (4080, "B"), (4160, "A"), (4240, "UP"), (4320, "A"), (4420, "UP"), (4490, "UP"), (4570, "A"), (4680, "A"),      # SAVE, slot 5
            (4760, "RIGHT"), (4820, "DOWN"), (4880, "A"), (4940, "UP"), (PREVIEW, "A"))
AGAIN = taps(*LOAD, (2140, "UP"), (2220, "UP"), (2320, "A"), *YES)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=pathlib.Path, default=EXE)
    a = ap.parse_args()
    peek = f"{REPLAY:08X}:{LENGTH}"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        save = tmp / "backup.bin"
        one, first, _ = play(a.exe, tmp / "1", 4700, DESCENT, writes="2600:0607FFB8=00000001", peek=peek, save=save, timeout=300)
        two, _, progress = play(a.exe, tmp / "2", 5580, EDIT, keep=f"{STEP:08X}:4", save=save, timeout=300)
        three, third, _ = play(a.exe, tmp / "3", 2900, AGAIN, peek=peek, save=save, timeout=300)
        made, read = words(first, REPLAY), words(third, REPLAY)
        rows = [(int(v), int(s, 16)) for v, s, *_ in (r.split() for r in progress.read_text().splitlines())] if progress.exists() else []
    seen = {}
    for v, s in rows:
        if v > PREVIEW: seen.setdefault(s, v)
    pace = lambda p, q: seen[q] - seen[p] if p in seen and q in seen else 0
    late = [s for v, s in rows if v > PREVIEW + 100]
    back = any(q < p - 20 for p, q in zip(late, late[1:]))
    checks = [(f"the three runs end: {one}, {two}, {three}", (one, two, three) == (0, 0, 0)),
              (f"the flip: {int.from_bytes(made[0x14:0x18], 'big')} points", made[0x14:0x18] == b"\0\0\0\xB3"),
              (f"areas opened: {[i for i, n in enumerate(made[0x130:0x150]) if n]}", made[0x130:0x150] == b"\0\1" + bytes(30)),
              (f"ten steps in the preview: {pace(70, 80)} VBlanks before the jump, {pace(110, 120)} during it", 0 < 1.6 * pace(70, 80) <= pace(110, 120)),
              ("the jump is played again", back),
              (f"area B read back: {read[0x157:0x15E].hex()}", read[0x157:0x15E] == bytes((0, 0, 1, 1, 1, 1, 0))),
              ("the other areas and the buttons are untouched", bool(made) and made[0x130:0x157] == read[0x130:0x157] and made[0x15E:] == read[0x15E:])]
    for what, ok in checks: print("  ok  " if ok else "  BAD ", what)
    good = all(ok for _, ok in checks)
    print("PASS" if good else "FAIL")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
