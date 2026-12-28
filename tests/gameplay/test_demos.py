"""The disc's replays played by the whole game, as the title's demos, against the times and points of their files.

    py -3 tests/gameplay/test_demos.py [--exe PATH] [N ...]        # N of PLAYn.DAT, default 7

test_replays.py runs the game's rider code in the test simulator; here the recompiled program itself plays them, with its
cameras, slow motions and repeats, from the title (06009FA8). The index of the demo to come and the rider it needs are
written in memory. A race must end with the time and the points its author got. PLAY6 and PLAY18 give other
values, the same as in the simulator (KNOWN there); on course 4 the game starts its clock at -90 when it plays a replay,
not at -94 as when it records one (GAMEPLAY.md), so 4 steps more are right; PLAY0 is the opening's, PLAY10 and PLAY17 are never shown by the game.
One to three minutes each. Exit code 0 when every value is equal.
"""
import argparse
import pathlib
import struct
import sys
import tempfile

from common import EXE, FILES, RIDER, STEP, TITLE, TRICK, i32, play
from test_replays import KNOWN

ORDER = [1, 2, 3, 4, 5, 6, 7, 10, 14, 19, 11, 12, 17, 8, 15, 16, 9, 13, 18]     # 0606C1F8, as numbers of files
COURSE, MODE = 0x06080094, 0x0608008C


def demo(exe, n, out):
    head = struct.unpack(">12i", (FILES / f"PLAY{n}.DAT").read_bytes()[4:52])
    course, rider, _, _, time, points = head[:6]
    want = KNOWN.get(n, ((time + 4 * (course == 4), points), ""))[0]
    length = 3800 + time * 3                                # slow motions and repeats make it longer
    writes = f"1500:0607FA60={(ORDER.index(n) - 1) % 19:08X},1500:{0x0607FA73 + rider:08X}=02"
    keep = f"{STEP:08X}:4,{COURSE:08X}:4,{MODE:08X}:4,{RIDER:08X}:8,{TRICK + 0x14:08X}:4"
    code, _, progress = play(exe, out, length, TITLE, writes, keep=keep, timeout=600)
    got = who = None
    for line in progress.read_text().splitlines() if progress.exists() else []:
        vblank, *rest = line.split()
        step, where, mode, man, score = (bytes.fromhex(x) for x in rest)
        if int(vblank) < 1500 or i32(mode) != 4 or i32(where) != course: continue
        got, who = (i32(step), i32(score)), (i32(man, 4), int(vblank))      # the clock stops at the goal: the last ones are its
    running = who and who[1] > length - 60                  # the run was too short: not the goal's clock
    good = code == 0 and got == want and who[0] == rider and not running
    print(f"{'PASS' if good else 'FAIL'} PLAY{n} course {course} rider {rider}: got {got}, wanted {want}, rider {who and who[0]}, "
          f"last step at VBlank {who and who[1]}" + (" (still running)" if running else "") + ("" if code == 0 else f" (exit {code})"), flush=True)
    return good


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=pathlib.Path, default=EXE)
    ap.add_argument("replay", type=int, nargs="*", default=[7])
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        return not all([demo(a.exe, n, pathlib.Path(tmp) / str(n)) for n in a.replay])


if __name__ == "__main__":
    sys.exit(main())
