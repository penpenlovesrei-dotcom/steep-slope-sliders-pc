"""The disc's replays against the times and points their own files hold.

    py -3 tests/gameplay/test_replays.py [--exe PATH] [N ...]      # N of PLAYn.DAT, default 7

PLAYn.DAT keeps the buttons of a descent, one entry per step of simulation, with the time and the points its author
got. HYPOTHESIS: they were recorded on the original machine; nothing on the disc proves it. The test lets the game
load the course, copies its memory, then runs the game's own rider code in the test simulator (sh2sim.py), which
shares nothing with the recompiled C++ but the decoder. Equal time and points therefore check the course data, the
arithmetic and the order of the steps against the machine that recorded them. PLAY6 and PLAY18 do not give the values
of their file (GAMEPLAY.md): they must give exactly those in KNOWN, so a change of the simulation still shows.
About 30 s for the memory and 20 to 80 s for each descent.
"""
import argparse
import pathlib
import re
import struct
import sys
import tempfile

from common import EXE, FILES, RIDER as US_RIDER, STEP as US_STEP, TITLE, TRICK as US_TRICK, at, play, program
from sh2sim import Cpu, s32

RIDER, STEP, TRICK = at(US_RIDER), at(US_STEP), at(US_TRICK)

# The demo that loads each course: (its index in 0606C1F8, the rider it needs unlocked).
DEMO = {0: (3, 5), 1: (2, 2), 2: (6, 1), 3: (4, 0), 4: (1, 1), 5: (5, 5), 6: (0, 0)}
# The replays that differ from their file: (time, points) they must give instead, and why.
KNOWN = {6: ((3483, 1537), "recorded on another version of the course (HYPOTHESIS, GAMEPLAY.md)"),
         18: ((1287, 1149), "PLAY7 copied under rider 16, who has no grabs: its header is out of reach (GAMEPLAY.md)")}


def capture(exe, course, opening):
    """The console's memory once a course is loaded. PLAY0 needs COURSE0.DAT, which only the opening loads."""
    with tempfile.TemporaryDirectory() as tmp:
        peek = "06050000:114688,00200000:131072"      # 32-bit words; the course's path goes past 00209138
        if opening:
            code, log, _ = play(exe, pathlib.Path(tmp), 620, peek=peek, raw=True, timeout=300)
        else:
            index, rider = DEMO[course]
            code, log, _ = play(exe, pathlib.Path(tmp), 2260, TITLE, peek=peek, raw=True, timeout=300,
                             writes=f"1500:0607FA60={(index - 1) % 19:08X},1500:{0x0607FA73 + rider:08X}=02")
        text = log.read_text(errors="replace")
    if code == "timeout":
        raise SystemExit("FAIL: the game took more than 300 s")
    code = program()
    high, low = bytearray(1 << 20), bytearray(1 << 20)
    high[0x4000:0x50000] = code[:0x4C000]
    for start, memory, first in (("06050000", high, 0x50000), ("00200000", low, 0)):
        m = re.search(rf"^  {start}:([ 0-9A-F]+)$", text, re.M)
        if not m:
            raise SystemExit("FAIL: the game did not print its memory\n" + text[-600:])
        data = bytes.fromhex(m.group(1).replace(" ", ""))
        memory[first:first + len(data)] = data
    cpu = Cpu(high, low, code)
    if cpu.l4(at(0x06080094)) != course:
        raise SystemExit(f"FAIL: course {cpu.l4(at(0x06080094))} is loaded, not {course}")
    return cpu


def descend(cpu, replay):
    head = struct.unpack(">12i", replay[:48])             # course, rider, music, minute, time, points, words...
    held = at(0x06083620) - 0x06000000
    cpu.high[held:held + len(replay)] = replay
    for sound in (0x06013B7C, 0x06013708, 0x06014014):    # sounds, voices, music: not simulated
        cpu.stubs[at(sound)] = 0
    cpu.stubs[at(0x06012140)] = 0                             # writes the model's joints only
    cpu.s4(at(0x0608008C), 4)                                 # game mode: demo
    cpu.call(at(0x06012F54), 0, 0, 0)                         # replay rewound
    cpu.call(at(0x0600E330))                                  # tricks cleared
    cpu.call(at(0x06009158), head[1], -1)                     # rider placed, no ghost
    # On course 4 the rider already moves during the 94 steps of the countdown.
    cpu.s4(STEP, (-94 if head[0] == 4 else 0) & 0xFFFFFFFF)
    steps = 0
    while cpu.l4(RIDER + 0xC8) < 0x58:
        cpu.call(at(0x06008D00), RIDER)
        cpu.call(at(0x06008A98), RIDER, cpu.call(at(0x06012C00)))
        if cpu.l4(RIDER + 0xC8) == 0:
            cpu.s4(STEP, (cpu.l4(STEP) + 1) & 0xFFFFFFFF)
        steps += 1
    return s32(cpu.l4(STEP)), cpu.l4(TRICK + 0x14), head


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=pathlib.Path, default=EXE)
    ap.add_argument("replay", type=int, nargs="*", default=[7])
    a = ap.parse_args()
    wrong, memory = 0, {}
    for n in a.replay:
        replay = (FILES / f"PLAY{n}.DAT").read_bytes()[4:]
        course = struct.unpack(">i", replay[:4])[0]
        key = (course, n == 0)
        if key not in memory:
            memory[key] = capture(a.exe, *key)
        first = memory[key]
        time, points, head = descend(Cpu(first.high, first.low, first.code), replay)
        want, why = KNOWN.get(n, ((head[4], head[5]), ""))
        good = (time, points) == want
        wrong += not good
        print(f"{'FAIL' if not good else 'KNOWN' if why else 'PASS'} PLAY{n} course {course} rider {head[1]}: "
              f"time {time} (file {head[4]}), points {points} (file {head[5]})"
              + (f"  expected {want[0]} and {want[1]}: {why}" if why else ""), flush=True)
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
