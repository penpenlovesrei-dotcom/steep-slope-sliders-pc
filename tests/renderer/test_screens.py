"""The screens without 3D, composed by the graphics card and compared with the runtime's own picture, dot by dot.

    py -3 tests/renderer/test_screens.py [NAME ...]        # default: all; logs/screens/NAME

Plays the menus in a window with SSS_GL_CHECK=1: the renderer reads back what the card shows and compares it with the
software composition. A case passes when no picture differs, OpenGL reports no error and most pictures come from the
card. The keys are those of tests/scenarios/run.py. 60 to 70 s a case: the window keeps the console's speed.
"""
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/scenarios"))
from run import CUE, SCENARIOS, SUFFIX, VERSION, exe, option                         # noqa: E402

# The hidden game: on EXIT, A with B+C+X+Y+Z+R held (the pad word masked by 07F0 all pressed: US 0601A780, JP 0601A772).
# They are held while EXIT's letters settle, then A is added. EXIT is the Japanese menu's 6th line (KEY CONFIG first).
HELD = "B+C+X+Y+Z+R"
LATER = 120 * (VERSION == "jp")         # one more DOWN
CASES = {name: SCENARIOS[name][:2] for name in ("opening", "start_a", "opt_ranking", "opt_replay", "opt_sound", "opt_time")}
CASES["mini"] = (3600 + LATER, option(4).rsplit(",", 2)[0] + f",{2190 + LATER}:{HELD},{2340 + LATER}:A+{HELD},{2360 + LATER}:,"
                 + ",".join(f"{t + LATER}:{b},{t + LATER + 40}:" for t, b in zip(range(2700, 3500, 60), ("LEFT", "A", "RIGHT", "A") * 4)))


def play(name):
    vblanks, keys = CASES[name]
    out = ROOT / f"logs/screens{SUFFIX}" / name
    out.mkdir(parents=True, exist_ok=True)
    for p in out.glob("shot-*.png"): p.unlink()
    (out / "settings.ini").write_text("[scene]\nnative = false\nwide = false\n")
    env = dict(os.environ, SSS_GL_CHECK="1", PATH=os.environ.get("SSS_MINGW", r"C:\msys64\mingw64") + r"\bin;" + os.environ["PATH"])
    with open(out / "log.txt", "w") as log:
        code = subprocess.run([exe(), "--cue", CUE, "--vblanks", str(vblanks), "--save", "-",
                               "--settings", out / "settings.ini", "--out", out, "--shot", ",".join(map(str, range(2000, vblanks, 200)))]
                              + (["--input", keys] if keys else []), stdout=log, stderr=log, env=env, cwd=ROOT).returncode
    text = (out / "log.txt").read_text(errors="replace")
    find = lambda pattern: int(m.group(1)) if (m := re.search(pattern, text)) else -1
    errors, card, cpu = find(r"skipped, (\d+) errors"), find(r"composed: (\d+) by the card"), find(r"by the card, (\d+) by")
    read, different = find(r"read back: (\d+) pictures"), find(r"pictures, (\d+) different")
    ok = code == 0 and errors == 0 and different == 0 and read > vblanks // 10 and card > 20 * cpu
    print(f"{'PASS' if ok else 'FAIL'} {name}: exit {code}, {read} pictures read back, {different} different; composed {card} by the card, {cpu} by the processor; {errors} OpenGL errors", flush=True)
    subprocess.run([sys.executable, ROOT / "tools/analysis/sheet.py", out], stdout=subprocess.DEVNULL)
    return ok


if __name__ == "__main__":
    sys.exit(0 if all([play(n) for n in sys.argv[1:] or CASES]) else 1)
