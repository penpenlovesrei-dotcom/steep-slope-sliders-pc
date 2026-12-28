"""A record and a replay must outlive the program.

    py -3 tests/gameplay/test_save.py [--exe PATH]

First run, on an empty backup memory: a descent on Russia brought to its goal by force (0607FFB8 = 1, a write of the
test's), a name, then SAVE in the sixth slot. Second run, a new process on the same file: the options' REPLAY loads it.
Checked: the two files of the backup memory, the best time and its name in the second run's memory, and the mode of a
loaded replay. About a minute.
Exit code 0 when all is there.
"""
import argparse
import pathlib
import re
import struct
import sys
import tempfile

from common import EXE, VERSION, at, play

RECORDS, MODE, COURSE = 0x0607FA50, 0x0608008C, 0x06080094
RUSSIA = 6
TIMES, NAMES = 0x34 + 20 * RUSSIA, 0x1EC + 30 * RUSSIA    # five a course, 4 and 6 bytes each (GAMEPLAY.md, 8)


def taps(*steps):
    return ",".join(f"{t}:{b},{t + 6}:" for t, b in steps)


FIRST = taps((800, "START"), (1150, "START"), *((t, "A") for t in range(1300, 1901, 150)), (2010, "START"),
             *((t, "A") for t in (3000, 3200, 3300, 3400, 3500, 3600)), (3900, "DOWN"), (4000, "A"), (4230, "UP"), (4330, "A"))
# Found in the backup memory: the files' names, or the comments the other releases give them
FILE_NAMES = (b"STEEP_SL_06", b"STEEP_SL_99") if VERSION == "jp" else (b"SSS_REPLAY", b"SSS_CONFIG")      # the replay's, the settings'
# From the options' first entry to REPLAY: the Japanese menu starts with KEY CONFIG, the others with RANKING
TO_REPLAY = ((1800, "DOWN"), (1890, "DOWN")) if VERSION == "jp" else ((1800, "DOWN"),)
SECOND = taps((800, "START"), (1150, "START"), (1250, "DOWN"), (1300, "A"), *TO_REPLAY, (1980, "A"), (2200, "UP"),
              (2320, "A"), (2420, "LEFT"), (2500, "A"))


def words(log, address):
    """The words --peek printed from an address."""
    m = re.search(rf"^  {at(address):08X}:([ 0-9A-F]+)$", log.read_text(errors="replace"), re.M)
    return bytes.fromhex(m.group(1).replace(" ", "")) if m else b""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=pathlib.Path, default=EXE)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        save = tmp / "backup.bin"
        one, _, _ = play(a.exe, tmp / "1", 4600, FIRST, writes="2450:0607FFB8=00000001", save=save)
        held = save.read_bytes() if save.exists() else b""
        two, log, _ = play(a.exe, tmp / "2", 2900, SECOND, peek=f"{RECORDS:08X}:288,{MODE:08X}:1,{COURSE:08X}:1", save=save)
        records, mode, course = words(log, RECORDS), words(log, MODE), words(log, COURSE)
        if not records: print(log.read_text(errors="replace")[-600:])
    time = struct.unpack_from(">I", records, TIMES)[0] if records else -1
    name = records[NAMES: NAMES + 6].rstrip(b"\0 ")
    checks = [("both runs end", (one, two) == (0, 0)), ("the backup memory holds the replay and the settings", all(n in held for n in FILE_NAMES)),
              (f"best time on Russia {time} steps, by {name.decode('ascii', 'replace')}", time == 108 and name == b"AAAAA"),
              (f"mode {mode.hex()} (2: a replay loaded), course {course.hex()}", mode == b"\0\0\0\2" and course == b"\0\0\0\6")]
    for what, ok in checks: print("  ok  " if ok else "  BAD ", what)
    good = all(ok for _, ok in checks)
    print("PASS" if good else "FAIL")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
