"""Deterministic race: the same buttons must give the same descent, bit for bit.

    py -3 tests/gameplay/test_race.py [--exe PATH] [--record]

Course Russia, first rider offered, LEFT held from the countdown to the end: the rider turns, goes up the side, hits
the border and is stunned. The button is down before the first step of simulation and never moves again, so the
result does not depend on how many VBlanks a picture takes: only the simulation is judged, not the drawing speed.
--record writes race_expected.json again; do it only when a change of the simulation is wanted and understood.
Exit code 0 when every value is equal.
"""
import argparse
import json
import pathlib
import sys
import tempfile

from common import EXE, PHASE, RIDER, RIDER_SIZE, STEP, TRICK, i16, i32, play

HERE = pathlib.Path(__file__).resolve().parent
EXPECTED = HERE / "race_expected.json"
STEPS = [0, 1, 10, 30, 50, 70, 90, 110, 120, 125, 130, 150]
SCRIPT = ("800:START,806:,1150:START,1156:,1300:A,1306:,1450:A,1456:,1600:A,1606:,1750:A,1756:,1900:A,1906:,"
          "2010:START,2016:,2060:LEFT")                    # 2010 leaves the presentation; the countdown cannot be left
KEEP = f"{STEP:08X}:4,{PHASE:08X}:4,06080094:4,{RIDER:08X}:{RIDER_SIZE},{TRICK + 0x14:08X}:4,06057F08:2"


def fields(rider, points):
    """The rider's fields as integers (16.16 for positions and speeds)."""
    return {"character": i32(rider, 4), "position": [i32(rider, o) for o in (0x18, 0x1C, 0x20)],
            "speed": [i32(rider, o) for o in (0x24, 0x28, 0x2C)], "edge": i32(rider, 0x74),
            "flags": i16(rider, 0x7E), "stun": i32(rider, 0x84), "direction": i16(rider, 0x98), "points": points}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=pathlib.Path, default=EXE)
    ap.add_argument("--record", action="store_true")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        code, log, progress = play(a.exe, pathlib.Path(tmp), 2640, SCRIPT, keep=KEEP)
        if not progress.exists():
            print(f"FAIL: no step was logged (exit {code})\n" + log.read_text(errors="replace")[-600:])
            return 1
        got, increments = {}, set()
        last = None
        for line in progress.read_text().splitlines():
            step, phase, course, rider, points, pad = (bytes.fromhex(x) for x in line.split()[1:])
            if i32(phase) != 0 or i32(course) != 6:       # 0: racing; course 6: Russia (the opening runs on 5)
                continue
            n = i32(step)
            if last is not None:
                increments.add(n - last)
            last = n
            if n in STEPS:
                got[str(n)] = dict(fields(rider, i32(points)), pad=pad.hex())
    if a.record:
        EXPECTED.write_text(json.dumps(got, indent=1))
        print("recorded", len(got), "steps")
        return 0
    want = json.loads(EXPECTED.read_text())
    wrong = 0
    for n in want:
        if n not in got:
            print(f"step {n}: not reached"); wrong += 1
            continue
        for k in want[n]:
            if got[n][k] != want[n][k]:
                print(f"step {n}, {k}: {got[n][k]}, recorded {want[n][k]}"); wrong += 1
    if increments != {1}:
        print("the step counter must advance by 1:", increments); wrong += 1
    print("FAIL" if wrong else "PASS", f"{len(want)} steps, {wrong} differences")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
