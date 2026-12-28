"""The clock of a race: 30 steps a second in the three releases, whatever the television the disc was made for.

    SSS_VERSION=eu py -3 tests/gameplay/test_clock.py

The European program counts 25 steps a second; the port changes its constants (source/versions/versions.py). Checked: each
constant that divides gives the true quotient for every value the game can have; the time text the game writes in a race, at
each step, is M'SS"HH of the steps over 30, as in the American release. About a minute. Exit code 0 when all is equal.
"""
import pathlib
import sys
import tempfile

from common import EXE, STEP, play, program
from release import VERSION, at, versions
from test_race import SCRIPT

# The buffers: of the race's clock (the literal of 0600AB78, moved as the words round it), of the ranking's characters
LITERAL = {"us": 0x0600AC2C, "eu": 0x0600ABD4, "jp": None}[VERSION]


def text(steps):
    s = steps // 30
    return "%d'%02d\"%02d" % (s // 60, s % 60, (steps % 30) * 100 // 30)


def main():
    good = True
    def check(what, ok):
        nonlocal good
        print("  ok  " if ok else "  BAD ", what); good &= bool(ok)
    if VERSION == "eu":
        for magic, shift, by, most in ((0x44444445, 3, 30, 17970), (0x0DA740DB, 4, 300, 17970), (0x048D159F, 5, 1800, 17970)):
            check(f"{magic:08X} >> {shift} divides by {by}", all((n * magic >> 32 + shift) == n // by for n in range(most)))
        changed = sum(a != b for a, b in zip(program(), (versions.HERE.parents[1] / "input/europe/files/0.BIN").read_bytes()))
        check(f"{changed} bytes of the program changed", 0 < changed < 40)
    code = program()
    literal = LITERAL or at(0x0600AC2C)
    end = int.from_bytes(code[literal - 0x06004000:literal - 0x06004000 + 4], "big")
    with tempfile.TemporaryDirectory() as tmp:
        # raw addresses: the buffer is this release's own
        exit_code, _, progress = play(EXE, pathlib.Path(tmp), 2640, SCRIPT, keep=f"{STEP:08X}:4", also=f"{end - 5:08X}:8")
        rows = [line.split() for line in progress.read_text().splitlines()] if progress.exists() else []
    seen = {}
    for _, step, words in rows:
        n = int(step, 16)
        shown = bytes.fromhex(words).split(b"\0")[0]             # empty until the game shows the clock
        if 0 < n < 1000 and shown: seen.setdefault(n, shown.decode("latin-1"))
    wrong = [(n, t, text(n)) for n, t in sorted(seen.items()) if t not in (text(n), text(n - 1))]       # written just before or after the step
    check(f"{len(seen)} steps of a race, the clock's text wrong in {len(wrong)}: {wrong[:4]}", exit_code == 0 and len(seen) > 100 and not wrong)
    print("PASS" if good else "FAIL")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
