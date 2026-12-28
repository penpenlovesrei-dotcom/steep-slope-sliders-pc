"""Compare the VDP1 drawing code with a reference: framebuffer and cycles, on memory dumps and on random tables.

    py -3 tests/unit/vdp1_test.py tests/unit/reference        # an older vdp1.cpp and vdp1_raster.inc

The dumps are vdp2_test.py's (build/vdp2-dumps, made by its --dumps).
"""
import concurrent.futures
import pathlib
import subprocess
import sys

from vdp2_test import ENV, MINGW, OUT, ROOT


def build(tag, folder):
    exe = OUT / f"bench1-{tag}.exe"
    src = ROOT / "source/runtime"
    inc = [f"-I{d}" for d in (folder, src / "include", src / "src", src / "src/core", src / "src/machine", src / "src/video")]
    subprocess.run([str(MINGW / "g++.exe"), "-std=c++20", "-O2", *inc, f'-DVDP1_SOURCE="{(folder / "vdp1.cpp").as_posix()}"',
                    str(ROOT / "tests/unit/vdp1_bench.cpp"), "-o", str(exe)], env=ENV, check=True)
    return exe


if __name__ == "__main__":
    ref = pathlib.Path(sys.argv[1]).resolve()
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        exes = list(pool.map(build, ("ref", "new"), (ref, ROOT / "source/runtime/src/video")))
    files = sorted(str(p) for p in OUT.glob("*/dump-*.bin"))
    old, new = (subprocess.run([str(e), *files], env=ENV, check=True, capture_output=True, text=True).stdout.splitlines() for e in exes)
    bad = drawn = 0
    for o, n in zip(old, new, strict=True):
        (p, ho, co, to), (_, hn, cn, tn) = o.rsplit(" ", 3), n.rsplit(" ", 3)
        bad += (ho, co) != (hn, cn)
        drawn += int(co) > 5000
        if not p.startswith("random") or (ho, co) != (hn, cn):
            print(f"{'same' if (ho, co) == (hn, cn) else 'DIFFERENT'} {pathlib.Path(p).parent.name}/{pathlib.Path(p).name} {cn} cycles  {to} -> {tn} ms")
    print(f"{len(old)} command tables ({drawn} of more than 5000 cycles), {bad} different")
    sys.exit(bool(bad or not files))
