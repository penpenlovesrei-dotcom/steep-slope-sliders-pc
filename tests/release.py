"""Which release of the game the tests play: SSS_VERSION=us (default), eu or jp in the environment.

The tests name the American release's addresses; at() and moved() give the same places in the one played."""
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "source/versions"))
import versions                                                    # noqa: E402

VERSION = os.environ.get("SSS_VERSION", "us")
SUFFIX = "" if VERSION == "us" else "-" + VERSION
WORK = ROOT / "input" / versions.VERSIONS[VERSION].folder
CUE, FILES = WORK / "disc.cue", WORK / "files"
at = versions.Moves(VERSION).at
# START, for the title and its demos: the Japanese opening takes it later
TITLE = "800:START,806:" if VERSION == "jp" else "600:START,606:"


def exe(config="Release"): return ROOT / f"build/{config}{SUFFIX}/saturn.exe"


def moved(flag):
    """A --write, --peek or --progress-keep value, with its addresses moved."""
    return re.sub(r"06[0-9A-F]{6}(?=[:=])", lambda m: "%08X" % at(int(m[0], 16)), flag)


def program():
    """0.BIN as the executable was made from it."""
    return versions.patched((FILES / "0.BIN").read_bytes(), VERSION)
