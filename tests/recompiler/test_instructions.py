"""Every SH-2 instruction form, recompiled and compared with the interpreter of the tools.

    py -3 tests/recompiler/test_instructions.py [--config Release|Dev]

The recompiler's own instruction test (source/recomp/saturnrecomp/recomp/selftest.py): a synthetic program with
every form the decoder knows, alone and in a delay slot, and the control flow, on random registers and memory.
It is emitted with the options the game's module has, compiled with the flags of the shipped build into
build/optest-<config>, and run natively. The expected values come from sh2emu.py, not from a console: this checks
the emitter and the compiler against another reading of the manual.
The first run compiles the runtime's core (some minutes); the next ones compile only what changed.
Exit code 0 when every vector is equal.
"""
import argparse
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "source/recomp"), str(ROOT / "tools/build")]
from build import CMAKE_DIR, FLAGS, MINGW                          # noqa: E402
from saturnrecomp.recomp.__main__ import generate                  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", choices=("Release", "Dev"), default="Release")
    config = ap.parse_args().config
    out = ROOT / "build" / f"optest-{config}"
    gen = out / "recomp"
    generate([], str(gen), optest=True, unwind_returns={"OPTEST"}, title="instruction test")
    env = dict(os.environ, PATH=os.pathsep.join([MINGW + r"\bin", CMAKE_DIR, os.environ["PATH"]]))
    tool = lambda name: str(next(p for d in (CMAKE_DIR, MINGW + r"\bin") if (p := pathlib.Path(d, name + ".exe")).exists()))
    log = ROOT / "logs/build_optest.log"
    with open(log, "w") as f:
        for cmd in ([tool("cmake"), "-S", str(gen), "-B", str(out), "-G", "Ninja", f"-DCMAKE_BUILD_TYPE={config}",
                     f"-DCMAKE_C_COMPILER={MINGW}/bin/gcc.exe", f"-DCMAKE_CXX_COMPILER={MINGW}/bin/g++.exe",
                     f"-DCMAKE_CXX_FLAGS_{config.upper()}={FLAGS[config]}", f"-DCMAKE_PREFIX_PATH={MINGW}",
                     "-DSATURN_NO_NET=ON", f"-DSATURN_RUNTIME={(ROOT / 'source/runtime').as_posix()}"],
                    [tool("ninja"), "-C", str(out), "-j2", "selftest"]):
            if subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.STDOUT).returncode:
                print("FAIL: the test program does not build, see", log)
                return 1
    run = subprocess.run([str(out / "selftest.exe"), str(gen / "selftest/optest.txt")], env=env, capture_output=True, text=True)
    lines = (run.stdout + run.stderr).splitlines()
    print("\n".join(lines[-12:]))
    print("PASS" if run.returncode == 0 else f"FAIL: exit {run.returncode}", config)
    return 1 if run.returncode else 0


if __name__ == "__main__":
    sys.exit(main())
