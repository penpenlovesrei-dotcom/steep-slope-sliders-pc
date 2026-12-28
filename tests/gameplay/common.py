"""What the gameplay tests share: running the game headless and reading its per-step log."""
import os
import pathlib
import struct
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from release import CUE, FILES, ROOT, TITLE, VERSION, at, exe, moved, program    # noqa: E402,F401

EXE = exe()
RIDER, STEP, PHASE, TRICK = 0x0607FEF0, 0x0607FEE4, 0x0607FED8, 0x06080800
RIDER_SIZE = 204


def play(exe, out, vblanks, script="", writes="", peek="", keep="", timeout=300, save="-", raw=False, also=""):
    """Run the game for so many VBlanks. Returns (exit code, its log, the --progress file's path).
    Addresses are the American release's, moved to the one played; raw: those of `peek` are not."""
    out.mkdir(parents=True, exist_ok=True)
    progress = out / "steps.txt"
    progress.unlink(missing_ok=True)
    cmd = [str(exe), "--cue", str(CUE), "--headless", "--save", str(save),
           "--clock", "2026-01-01T12:00:00", "--out", str(out), "--vblanks", str(vblanks)]
    if also: keep = moved(keep) + "," + also                # an address of this release's own
    for flag, value in (("--input", script), ("--write", writes), ("--peek", peek), ("--progress-keep", keep)):
        if value:
            cmd += [flag, value if raw and flag == "--peek" or also and flag == "--progress-keep" else moved(value)] + (["--progress", str(progress)] if flag == "--progress-keep" else [])
    env = dict(os.environ, PATH=os.environ.get("SSS_MINGW", r"C:\msys64\mingw64") + r"\bin;" + os.environ["PATH"])
    log = out / "stdout.log"
    with open(log, "w") as f:
        try:
            code = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    return code, log, progress


def i32(b, o=0):
    return struct.unpack_from(">i", b, o)[0]


def i16(b, o=0):
    return struct.unpack_from(">h", b, o)[0]
