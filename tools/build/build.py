#!/usr/bin/env python3
"""Recompile 0.BIN to C++ (when an input changed) and build the native executable.

    py -3 tools/build/build.py [--version us|eu|jp] [--recompile] [--config Dev|Release|Debug] [--target saturn|selftest|all]

Generated C++: build/recomp. Binaries: build/<config>/. Log: logs/build_<config>.log. For the European and the Japanese
release these names end with -eu and -jp.
"""
import argparse, os, pathlib, shutil, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "source/recomp"), str(ROOT / "source/versions")]
import versions                                                    # noqa: E402
from saturnrecomp import build as sb, config                       # noqa: E402
from saturnrecomp.recomp.__main__ import generate                  # noqa: E402
MINGW = os.environ.get("SSS_MINGW", r"C:\msys64\mingw64")
CMAKE_DIR = os.environ.get("SSS_CMAKE_DIR", r"C:\DreamSDK\mingw64\bin")
FLAGS = {"Dev": "-O1 -DNDEBUG", "Release": "-O2 -DNDEBUG", "Debug": "-O0 -g1"}

def jobs():
    """Parallel compile jobs: SSS_JOBS, else one per core but at most one per 2 GB of memory (2 on the first PC, 2 cores / 7.5 GB)."""
    if os.environ.get("SSS_JOBS"): return int(os.environ["SSS_JOBS"])
    import ctypes
    class M(ctypes.Structure): _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                                          ("total", "avail", "ptotal", "pavail", "vtotal", "vavail", "ext")]
    m = M(); m.len = ctypes.sizeof(M)
    gb = m.total / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else 4
    return max(1, min(os.cpu_count() or 1, int(gb // 2)))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--recompile", action="store_true")
    ap.add_argument("--config", choices=FLAGS, default="Dev"); ap.add_argument("--target", default="all")
    ap.add_argument("--version", choices=versions.VERSIONS, default="us")
    a = ap.parse_args()
    version = versions.VERSIONS[a.version]; suffix = "" if a.version == "us" else "-" + a.version
    env = dict(os.environ, PATH=os.pathsep.join([MINGW + r"\bin", CMAKE_DIR, os.environ["PATH"]]))
    gen, out = ROOT / f"build/recomp{suffix}", ROOT / f"build/{a.config}{suffix}"
    gen.mkdir(parents=True, exist_ok=True)
    game = versions.move_game(config.load(str(ROOT / "game.toml")), a.version, ROOT / f"input/{version.folder}/files/0.BIN", gen)
    stamp, now = gen / "inputs.txt", repr(sorted(sb.inputs(game).items()))
    if a.recompile or not stamp.exists() or stamp.read_text() != now:
        generate(sb.specs(game), str(gen), hooks=game.hooks, replaces=game.replaces,
                 unwind_returns={m.name for m in game.modules if m.unwind_returns}, title=game.name)
        stamp.write_text(now)
    cache = out / "CMakeCache.txt"                  # made when the project was in another folder, or on another PC: start again
    if cache.exists() and f"CMAKE_HOME_DIRECTORY:INTERNAL={gen.as_posix()}".lower() not in cache.read_text(errors="replace").lower(): shutil.rmtree(out)
    log = ROOT / "logs" / f"build_{a.config}{suffix}.log"; log.parent.mkdir(exist_ok=True)
    rt = (ROOT / "source/runtime").as_posix()
    cmds = [["cmake", "-S", str(gen), "-B", str(out), "-G", "Ninja", f"-DCMAKE_BUILD_TYPE={a.config}",
             f"-DCMAKE_C_COMPILER={MINGW}/bin/gcc.exe", f"-DCMAKE_CXX_COMPILER={MINGW}/bin/g++.exe",
             f"-DCMAKE_CXX_FLAGS_{a.config.upper()}={FLAGS[a.config]}", f"-DCMAKE_PREFIX_PATH={MINGW}",
             "-DSATURN_NO_NET=ON", "-DSATURN_NO_EXTRAS=ON", "-DSATURN_REQUIRE_SDL=ON", f"-DSATURN_RUNTIME={rt}",
             f"-DSSS_VERSION={version.number}",
             f"-DSATURN_EXTRA={(ROOT / 'source/game/game.cmake').as_posix()}"],
            ["ninja", "-C", str(out), f"-j{jobs()}", a.target]]
    with open(log, "w") as f:
        for c in cmds:
            exe = next(p for d in (CMAKE_DIR, MINGW + r"\bin") if (p := pathlib.Path(d, c[0] + ".exe")).exists())
            if subprocess.run([str(exe), *c[1:]], env=env, stdout=f, stderr=subprocess.STDOUT).returncode:
                f.flush(); print("\n".join(log.read_text(errors="replace").splitlines()[-40:])); sys.exit(1)
    print("built", out)

if __name__ == "__main__":
    main()
