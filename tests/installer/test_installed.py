#!/usr/bin/env python3
"""An installed game gives the same pictures as the developer's build of that release, started with Windows alone in the PATH.

    py -3 tests/installer/test_installed.py us|eu|jp FOLDER                    # a folder the installer has made
    py -3 tests/installer/test_installed.py us|eu|jp FOLDER --image IMAGE      # install there first (6 to 7 min), without the window

The window itself is tried by hand, or from PowerShell with window.ps1 (Get-Tops PID, Show-Win, Save-Win).
"""
import os
import pathlib
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/scenarios"))
import run                                                         # noqa: E402

WINDOWS = r"C:\Windows\System32;C:\Windows"
MINGW = os.environ.get("SSS_MINGW", r"C:\msys64\mingw64") + "\\bin;"
FOLDERS = {"us": ("work", ""), "eu": ("europe", "-eu"), "jp": ("japan", "-jp")}
LAST = 3000


def install(image, out):
    files = ROOT / "distribution/SteepSlopeSliders-Installer/files"
    env = {"SystemRoot": r"C:\Windows", "PATH": r"C:\Windows\System32", "ProgramData": r"C:\ProgramData", "TEMP": os.environ["TEMP"]}
    r = subprocess.run([str(files / "python/python.exe"), "-I", "-B", str(files / "install.py"), "--image", str(image), "--out", str(out)],
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("installation: exit", r.returncode, r.stdout.splitlines()[-1] if r.stdout else r.stderr[-300:], flush=True)
    return r.returncode == 0


def play(exe, cue, folder, path, cwd):
    folder.mkdir()
    shots = ",".join(map(str, range(450, LAST, 150)))
    code = subprocess.run([str(exe), "--cue", str(cue), "--headless", "--vblanks", str(LAST), "--shot", shots, "--out", str(folder), "--save", "-",
                           "--clock", "2026-01-01T12:00:00", "--input", run.SCENARIOS["start_c"][1]], env=dict(os.environ, PATH=path), capture_output=True, cwd=cwd).returncode
    return code, {p.name: p.read_bytes() for p in folder.glob("shot-*")}


def main():
    release, game = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
    if "--image" in sys.argv and not install(pathlib.Path(sys.argv[sys.argv.index("--image") + 1]).resolve(), game): sys.exit(1)
    disc, suffix = FOLDERS[release]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:
        a = pool.submit(play, game / "SteepSlopeSliders.exe", "disc/disc.cue", pathlib.Path(tmp, "installed"), WINDOWS, game)
        b = pool.submit(play, ROOT / f"build/Release{suffix}/saturn.exe", ROOT / f"input/{disc}/disc.cue", pathlib.Path(tmp, "built"), MINGW + WINDOWS, ROOT)
        (code, installed), (_, built) = a.result(), b.result()
    equal = sum(p == built.get(name) for name, p in installed.items())
    good = code == 0 and installed and equal == len(installed) == len(built)
    print("PASS" if good else "FAIL", f"{release}: {equal} pictures of {len(built)} equal to the developer's build")
    sys.exit(not good)


if __name__ == "__main__":
    main()
