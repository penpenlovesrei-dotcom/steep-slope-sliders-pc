"""Play input scenarios headless, two at a time, and make a contact sheet of each.

    py -3 tests/scenarios/run.py [NAME ...]        # default: all; output in logs/scn-NAME; SSS_CONFIG=Dev|Release, SSS_VERSION=us|eu|jp

A scenario passes when the game reaches its last VBlank without a fatal error.
The pictures are for a person to judge: passing says nothing about them. They are compared with the previous
run's, since a run is the same every time: a picture that changes comes from a change in the program.
"""
import concurrent.futures
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from release import CUE, SUFFIX, VERSION, exe, moved                        # noqa: E402,F401

CONFIG = os.environ.get("SSS_CONFIG") or ("Release" if exe().exists() else "Dev")
EXE = exe(CONFIG)


def press(*steps, hold=6):
    """[(vblank, button)] -> the --input argument."""
    return ",".join(f"{t}:{b},{t + hold}:" for t, b in steps)


def every(first, last, step, button):
    return [(t, button) for t in range(first, last, step)]


TITLE = [(800, "START")]                       # leaves the opening demo; the title takes input from about 1100
OPTIONS = [*TITLE, (1150, "START"), (1250, "DOWN"), (1300, "A")]     # the menu takes input from about 1800


def option(rank, *steps):
    """Go down to an entry of the options, open it, and press what follows."""
    rank += VERSION == "jp"                    # the Japanese menu has KEY CONFIG first
    return press(*OPTIONS, *[(1800 + 120 * i, "DOWN") for i in range(rank)], (1860 + 120 * rank, "A"), *steps)


SCENARIOS = {                                  # name: (vblanks, input, first picture, picture step)
    "opening": (2400, "", 450, 150),
    "attract": (4200, press(*TITLE), 1000, 200),
    "start_a": (3600, press(*TITLE, (1150, "START"), *every(1300, 3500, 150, "A")), 1250, 150),
    "start_c": (3600, press(*TITLE, (1150, "START"), *every(1300, 3500, 150, "C")), 1250, 150),
    "options": (2600, press(*TITLE, (1150, "START"), (1250, "DOWN"), (1300, "A"), *every(1800, 2500, 120, "DOWN"),
                            *every(1860, 2500, 240, "RIGHT")), 1240, 90),
    "opt_ranking": (3400, option(0, *every(2200, 3000, 100, "RIGHT"), (3050, "B")), 1900, 100),
    "opt_replay": (3800, option(1, *every(2400, 3000, 200, "A")), 2000, 120),
    "opt_sound": (3600, option(2, (2400, "A"), (2550, "RIGHT"), (2650, "A"), (2800, "DOWN"), (2900, "RIGHT"), (2960, "A"),
                              (3150, "B")), 2100, 100),
    "opt_time": (3600, option(3, (2550, "RIGHT"), (2700, "DOWN"), (2850, "A"), (3150, "B")), 2200, 100),
    "race_end": (9000, press(*TITLE, (1150, "START"), *every(1300, 1900, 150, "A")), 3600, 340),
    "goal": (10100, press(*TITLE, (1150, "START"), *every(1300, 1900, 150, "A")), 9200, 100),    # the same, to the goal
}


def run(name):
    vblanks, inp, first, step = SCENARIOS[name]
    out = ROOT / "logs" / f"scn-{name}{SUFFIX}"
    out.mkdir(parents=True, exist_ok=True)
    before = {}
    for old in out.glob("shot-*.png"):
        before[old.name] = old.read_bytes()
        old.unlink()
    cmd = [str(EXE), "--cue", str(CUE), "--headless", "--vblanks", str(vblanks),
           "--shot", ",".join(map(str, range(first, vblanks, step))), "--out", str(out),
           "--coverage", str(out / "cov.txt"), "--save", "-"] + (["--input", inp] if inp else [])
    env = dict(os.environ, PATH=os.environ.get("SSS_MINGW", r"C:\msys64\mingw64") + r"\bin;" + os.environ["PATH"])
    with open(out / "stdout.log", "w") as log:
        try:
            code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, timeout=60 + vblanks // 25).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    text = (out / "stdout.log").read_text(errors="replace")
    subprocess.run([sys.executable, str(ROOT / "tools/analysis/sheet.py"), str(out)], stdout=subprocess.DEVNULL)
    notes = [l[:170] for l in text.splitlines() if re.search(r"FATAL|is not done|are not done|stopped", l)]
    same = [before[p.name] == p.read_bytes() for p in out.glob("shot-*.png") if p.name in before]
    notes.append(f"{sum(same)} of {len(same)} pictures as in the previous run")
    return name, code, notes


if __name__ == "__main__":
    names = sys.argv[1:] or list(SCENARIOS)
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        for name, code, notes in pool.map(run, names):
            failed += code != 0
            print(f"{'PASS' if code == 0 else 'FAIL'} {name} (exit {code})")
            for n in notes:
                print("    " + n)
    sys.exit(bool(failed))
