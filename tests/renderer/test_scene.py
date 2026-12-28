#!/usr/bin/env python3
"""The 3D scene (source/renderer/scene_*.cpp) against the game's own picture, at its size and with its texture dots.

    py -3 tests/renderer/test_scene.py [NAME ...] [--out DIR] [--perspective]

Plays each course below in a window, in real time (about 60 s each: name a few), and keeps pictures of both. The scene is
drawn with SSS_SCENE_FLAT: textures stretched over the screen and read dot for dot as VDP1 does, and magenta where the game
cuts or squeezes a face in its own way (behind the camera, or beyond 512 dots of the centre): not compared. A picture passes
when at least 88% of the other dots are within 40 of 255 of the game's. --perspective: the scene as the player sees it, whose
textures do not slide; there large faces near the camera differ. The models taken are compared with the game's own
queue, exactly, and in-between positions with the real ones. Look at the sheet too: DIR/NAME.png (scene, game, difference).
"""
import os, pathlib, re, subprocess, sys
import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from release import CUE, SUFFIX, TITLE, exe, moved                        # noqa: E402

START = "800:START,806:,1150:START,1156:"
TAPS = lambda *at: "".join(",%d:A,%d:" % (t, t + 6) for t in at)
DEMO = {0: (3, 5), 1: (2, 2), 2: (6, 1), 3: (4, 0), 4: (1, 1), 5: (5, 5), 6: (0, 0)}      # as in tests/gameplay/test_replays.py


def demo(course, last=3200):                                       # the title's demo of a course, chosen in memory
    index, rider = DEMO[course]
    return TITLE, last, 2291, 80, f"1500:0607FA60={(index - 1) % 19:08X},1500:{0x0607FA73 + rider:08X}=02"


def race(course, rider=5):                              # a race: the menu's first course and first rider are changed in its tables
    return (START + TAPS(1300, 1450, 1600, 1750, 1900) + ",2010:START,2016:,2400:RIGHT,2430:,2560:LEFT,2590:,2700:A,2730:", 3200, 2151, 80,
            f"1000:06065E60={course:08X},1000:06066068={rider:08X}")


# A race made to end at once, its name entered, "SET A GHOST RIDER?" answered yes, then the race again with the ghost
GHOST = (START + TAPS(1300, 1450, 1600, 1750, 1900) + ",2010:START,2016:" + TAPS(3000, 3200, 3300, 3400, 3500, 3600) +
         ",3900:DOWN,3906:" + TAPS(4000, 4230) + ",4350:LEFT,4356:" + TAPS(4420, 4560) + ",4750:START,4756:,5020:RIGHT,5050:,5180:LEFT,5200:")
END = "2450:0607FFB8=00000001"


CASES = {                                               # input, last VBlank, first VBlank compared, the step between two, memory
    "russia": (START + TAPS(1300, 1450, 1600, 1750, 1900, 2050) + ",2400:LEFT,2440:,2500:RIGHT,2560:,2600:LEFT,2690:", 2706, 2331, 40, ""),
    "attract": ("800:", 2706, 700, 120, ""),
    **{"course%d" % c: demo(c) for c in DEMO},
    "effects0": demo(0, 7400),                          # whole replays, whose areas have slow motion, repeats, rolls, zooms and colours
    "effects5": demo(5, 9600),
    **{"race%d" % c: race(c) for c in range(11)},
    **{"rider%d" % r: race(6, r) for r in (3, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16)},     # the ones to be won
    "goofy": race(6, 0x80000005),                       # the other stance: the rider in the mirror
    "results": (GHOST, 4306, 2471, 120, END),           # the goal, the replay, the name, the menus
    "ghost": (GHOST, 5426, 4891, 40, END),              # two riders
    # The choice of course, then of rider: no ground, the titles and the cursor are sprites; RIGHT moves the cursor and the camera
    "choose": (START + TAPS(1300, 1450, 1600) + ",1660:RIGHT,1666:", 1744, 1471, 20, ""),
}


# The game keeps the first and last texels of a line however far it is: thin bright lines on dark ones never blend there
LOWEST = {"race4": 80, "race7": 80, "race10": 70}


def picture(p): return np.asarray(Image.open(p).convert("RGB"), int)


def play(name, out, perspective):
    keys, last, first, step, writes = CASES[name]
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    for p in list(folder.glob("scene-*.png")) + list(folder.glob("shot-*.png")): p.unlink()
    (folder / "settings.ini").write_text("[scene]\nwide = false\nsmooth = false\ninterpolate = false\ndistance = 1\n")
    at = [n | 1 for n in range(first, last - 6, step)]
    shots = sorted({n + d for n in at for d in range(-7, 8, 2)})
    env = dict(os.environ, SSS_SCENE_SHOT=",".join(map(str, at)), SSS_SCENE_SIZE="352x224", SSS_GL_CHECK="1")
    if not perspective: env["SSS_SCENE_FLAT"] = "1"
    env["PATH"] = os.environ.get("SSS_MINGW", r"C:\msys64\mingw64") + r"\bin;" + env["PATH"]
    with open(folder / "log.txt", "w") as log:
        code = subprocess.run([exe(), "--cue", CUE, "--vblanks", str(last), "--input", keys, "--save", "-",
                               "--settings", folder / "settings.ini", "--out", folder, "--shot", ",".join(map(str, shots))] + (["--write", moved(writes)] if writes else []), stdout=log, stderr=log, env=env, cwd=ROOT).returncode
    text = (folder / "log.txt").read_text(errors="replace")
    games = {int(p.stem[5:]): picture(p) for p in folder.glob("shot-*.png")}
    rows, scores, parts = [], [], []
    for p in sorted(folder.glob("scene-*.png"), key=lambda p: int(p.stem[6:])):
        n, scene = int(p.stem[6:]), picture(p)
        seen = ~((scene[..., 0] > 200) & (scene[..., 1] < 60) & (scene[..., 2] > 200)) if not perspective else np.ones(scene.shape[:2], bool)
        if seen.mean() < 0.1: continue
        near = [(float((np.abs(scene - g).max(2) > 40)[seen].mean()), k) for k, g in games.items() if abs(k - n) <= 8]
        if not near: continue
        off, k = min(near)
        note = ""
        if 100 - 100 * off < LOWEST.get(name, 88):
            # The game scrolls its sky one image before the ground it goes with; here they come together (DESIGN.md 7.5).
            # When the camera turns fast no picture of the game has both: the sky's dots may be those of up to 4 VBlanks before.
            good = {q: np.abs(scene - g).max(2) <= 40 for q, g in games.items() if abs(q - n) <= 8}
            off, k, sky = min((float((~(good[q] | good[e]))[seen].mean()), q, e) for q in good for e in good if q - 4 <= e < q)
            note = ", with the sky of %d" % sky
        scores.append(100 - 100 * off)
        parts.append(100 * seen.mean())
        print("  VBlank %d, the game's at %d: %.1f%% of the dots within 40, %.0f%% of the picture compared%s" % (n, k, scores[-1], parts[-1], note))
        rows.append(np.hstack([scene, games[k], np.repeat(np.minimum(np.abs(scene - games[k]).max(2) * 3, 255)[..., None], 3, 2)]))
    if rows: Image.fromarray(np.vstack(rows).astype(np.uint8)).save(out / (name + ".png"))
    queue = re.findall(r"scene: (\d+) images, (\d+) models compared with the queue, (\d+) wrong", text)
    errors = re.search(r"OpenGL: .*?(\d+) errors", text)
    between = re.findall(r"in between: .*", text)
    good = code == 0 and scores and min(scores) >= LOWEST.get(name, 88) and queue and queue[-1][2] == "0" and errors and errors[1] == "0"
    print("%s %s: exit %d, %d pictures (%.0f%% of them compared), worst %.1f%%, mean %.1f%%; %s models, %s wrong; %s OpenGL errors" % (
        "PASS" if good else "FAIL", name, code, len(scores), np.mean(parts) if parts else 0, min(scores, default=0), np.mean(scores) if scores else 0,
        queue[-1][1] if queue else "no", queue[-1][2] if queue else "-", errors[1] if errors else "?"))
    for b in between: print("    " + b)
    return bool(good)


def main():
    args = sys.argv[1:]
    out = ROOT / f"logs/scene{SUFFIX}"
    if "--out" in args: i = args.index("--out"); out = pathlib.Path(args[i + 1]); del args[i:i + 2]
    perspective = "--perspective" in args
    if perspective: args.remove("--perspective")
    sys.exit(0 if all([play(n, out, perspective) for n in args or CASES]) else 1)


if __name__ == "__main__":
    main()
