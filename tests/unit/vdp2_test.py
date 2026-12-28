"""Compare the VDP2 compositor with a reference, picture by picture, on memory dumps of the game.

    py -3 tests/unit/vdp2_test.py REFERENCE_vdp2.cpp [--dumps]     # --dumps: make the dumps again (about 1 min)

The reference is an older vdp2.cpp, tests/unit/reference/vdp2.cpp. Dumps go to build/vdp2-dumps (the game's data: never distributed).
"""
import concurrent.futures
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
MINGW = pathlib.Path(os.environ.get("SSS_MINGW", r"C:\msys64\mingw64"), "bin")
ENV = dict(os.environ, PATH=f"{MINGW};" + os.environ["PATH"])
OUT = ROOT / "build/vdp2-dumps"
RUNS = {"race": ("800:START,806:,1150:START,1156:,1300:A,1306:,1450:A,1456:,1600:A,1606:,1750:A,1756:,1900:A,1906:",
                 "450,700,1000,1250,1550,1700,2150,2300,2600,2900"),
        "attract": ("800:START,806:", "840,910,2600,3000,3600,3790,3800,3810")}


def dumps(name):
    inp, at = RUNS[name]
    (OUT / name).mkdir(parents=True, exist_ok=True)
    exe = next(e for c in ("Release", "Dev") if (e := ROOT / "build" / c / "saturn.exe").exists())
    subprocess.run([str(exe), "--cue", str(ROOT / "input/work/disc.cue"), "--headless", "--save", "-", "--input", inp,
                    "--dump", at, "--vblanks", str(max(map(int, at.split(","))) + 2), "--out", str(OUT / name)],
                   env=ENV, check=True, stdout=subprocess.DEVNULL, timeout=110)


def build(tag, source, *flags):
    exe = OUT / f"bench-{tag}.exe"
    src = ROOT / "source/runtime"
    inc = [f"-I{src / d}" for d in ("include", "src", "src/core", "src/machine", "src/video")]
    subprocess.run([str(MINGW / "g++.exe"), "-std=c++20", "-O2", *flags, *inc, f'-DVDP2_SOURCE="{source.as_posix()}"',
                    str(ROOT / "tests/unit/vdp2_bench.cpp"), "-o", str(exe)], env=ENV, check=True)
    return exe


if __name__ == "__main__":
    ref = pathlib.Path(sys.argv[1]).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        if "--dumps" in sys.argv or not list(OUT.glob("*/dump-*.bin")):
            list(pool.map(dumps, RUNS))
        a = pool.submit(build, "ref", ref)
        b = pool.submit(build, "new", ROOT / "source/runtime/src/video/vdp2.cpp", "-DHAS_ROW")
        exes = a.result(), b.result()
    files = sorted(str(p) for p in OUT.glob("*/dump-*.bin"))
    old, new = (subprocess.run([str(e), *files], env=ENV, check=True, capture_output=True, text=True).stdout.splitlines() for e in exes)
    bad = 0
    for o, n in zip(old, new, strict=True):
        (p, _, ho, to), (_, size, hn, tn) = o.rsplit(" ", 3), n.rsplit(" ", 3)
        bad += ho != hn
        print(f"{'same' if ho == hn else 'DIFFERENT'} {pathlib.Path(p).parent.name}/{pathlib.Path(p).name} {size}  {to} -> {tn} ms")
    print(f"{len(files)} pictures, {bad} different")
    sys.exit(bool(bad or not files))
