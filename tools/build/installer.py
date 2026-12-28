#!/usr/bin/env python3
"""Make the installer: a folder, and its .zip, that build the game on another PC from the image of the player's own disc.

    py -3 tools/build/installer.py [--no-zip]

Needs the three Release builds (tools/build/build.py --version us|eu|jp --config Release --target saturn). Writes
distribution/SteepSlopeSliders-Installer:
  Installer.exe, README.txt
  files/      install.py; recomp, versions, disc, game.toml: what translates the disc's program; mingw64: the parts of GCC a build uses;
              port: the port itself, compiled, without the recompiled program; game: what goes in the player's folder; python; licences
Nothing of the game may be in it: every file is searched for pieces of the three discs, and for this PC's names, before the
.zip is made (check()). The parts of GCC and Python are those of this PC.
"""
import argparse
import getpass
import importlib.util
import marshal
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "source/versions")]
import package                                                     # noqa: E402
from build import MINGW, ROOT                                      # noqa: E402
from versions import VERSIONS                                      # noqa: E402

OUT = ROOT / "distribution/SteepSlopeSliders-Installer"
FILES, MINGW = OUT / "files", pathlib.Path(MINGW)
OWN = ("sss_kernel", "eu_clock", "scene_capture")                 # compiled for one release: their addresses are its own
LEFT_OUT = {"test", "tkinter", "idlelib", "ensurepip", "turtledemo", "lib2to3", "site-packages", "pydoc_data", "__pycache__", "curses", "sqlite3",
            "venv", "dbm", "wsgiref", "unittest", "xmlrpc", "_pyrepl", "asyncio", "multiprocessing", "distutils"}
MANUAL = """Steep Slope Sliders for 64-bit Windows - installer
==================================================

This folder holds nothing of the game. It builds it on your PC, from the image of your own Sega Saturn disc.

  1. Extract the whole archive, then run Installer.exe.
  2. Choose the image of your disc: .cue with its .bin files, .mds with its .mdf, .ccd with its .img, .iso, or a .zip
     that holds one of them.
     Versions supported: US and European (MK-81128), Japanese (T-9112G). An .iso does not have the music.
     The image is only read. .chd files are not supported: convert them to .cue/.bin first.
  3. Choose the game's folder, then "Install". It needs 1 GB of free space and a few minutes.
  4. "Play", or later SteepSlopeSliders.exe in the game's folder. The installer can then be deleted.

What happens: the disc's SH-2 program is translated into C++ (static recompilation), compiled on your PC with the GCC
compiler provided, then linked to the port. Nothing is sent or downloaded.
The game's folder then holds the program and the data of your disc: it is for your own use, do not distribute it.

Windows 10 or 11, 64-bit, is needed. Windows may warn that the publisher is unknown: the program is not signed.
If it fails, installation.log, in the game's folder, says why.

Licences are in files/licences. GCC and the GNU tools are under the GPL version 3; their sources are those of the MSYS2
packages named in files/licences/sources.txt.
"""
MANUAL_INSTALLED = """Steep Slope Sliders for 64-bit Windows
======================================

For your own use. The game's program, recompiled, is in the executable: do not distribute this folder.

Run SteepSlopeSliders.exe. To change the version of the game, run the installer again with the image of another disc.
Windows 10 or 11 is needed and, for the high-definition 3D, an OpenGL 4.5 graphics card; without it, the game keeps its
original picture.

Keyboard
  Arrows: steer         Enter: START       Z X C: A B C      A S D: X Y Z      Q W: L R
  F11: full screen      Esc: menu
  F1: 3D                F2: wide screen    F3: smooth textures
  F4: 60 pictures a second                 F5: draw distance (1, 2, 3 times the game's, or all)
  F6: FPS counter       F7: rounder riders F8: snow relief
The Esc menu has the same settings.
A gamepad known to Windows works too.

Files
  saves/backup.bin         records and replays
  saves/settings.ini       settings
  saves/log/journal.txt    what the game reported the last time
"""


def run(args, **more):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, errors="replace", **more)
    if r.returncode: sys.exit(f"{pathlib.Path(args[0]).name} failed:\n{r.stdout[-1500:]}{r.stderr[-3000:]}")
    return r.stdout + r.stderr


def build_folder(version): return ROOT / ("build/Release" + ("" if version == "us" else "-" + version))


def port(env):
    """The port's objects, in one library for all and one for each release."""
    dst = FILES / "port"
    (dst / "include/saturn").mkdir(parents=True)
    shutil.copy2(ROOT / "source/runtime/include/saturn/sh2.h", dst / "include/saturn/sh2.h")
    def objects(version):
        # Those the link takes: a build folder may also hold older ones
        base = build_folder(version)
        line = re.search(r"^build saturn\.exe: \S+ (.*?) \|", (base / "build.ninja").read_text(encoding="utf-8"), re.M)[1]
        return [base / n.replace("$ ", " ") for n in re.split(r"(?<!\$) ", line)]
    def archive(name, items):
        # Debug names and the paths of this PC are of no use there
        with tempfile.TemporaryDirectory() as tmp:
            made = []
            for k, p in enumerate(items):
                made.append(f"{k:03d}-{p.name}")
                run([MINGW / "bin/objcopy.exe", "--strip-debug", p, pathlib.Path(tmp, made[-1])], env=env)
            run([MINGW / "bin/ar.exe", "rcsD", dst / name, *made], cwd=tmp, env=env)
    is_own = lambda p: p.name.split(".")[0] in OWN
    archive("libport.a", [p for p in objects("us") if not is_own(p)])
    for v in VERSIONS: archive(f"libport-{v}.a", [p for p in objects(v) if is_own(p)])
    for name in ("libsaturn_m68k.a", "libsaturn_imgui.a"): shutil.copy2(build_folder("us") / name, dst / name)
    shutil.copy2(MINGW / "lib/libSDL3.dll.a", dst / "libSDL3.dll.a")


LIBRARIES = "-lopengl32 -lgdi32 -lsaturn_m68k -lsaturn_imgui -lSDL3 -lwinspool -lshell32 -lole32 -loleaut32 -luuid -lcomdlg32 -ladvapi32"


def compiler(env):
    """The parts of GCC a build opens: found by making a build and asking for its files."""
    dst, src = FILES / "mingw64", build_folder("us")         # the name is needed: GCC looks for its headers in a folder called so
    used = set()
    with tempfile.TemporaryDirectory() as tmp:
        sample = ROOT / "build/recomp/modules.cpp"
        text = run([MINGW / "bin/g++.exe", "-std=gnu++20", "-M", "-isystem", FILES / "port/include", sample], env=env)
        used |= {pathlib.Path(p.replace("\\ ", " ")) for p in re.findall(r"(?:\\ |[^\s\\]|\\(?=\S))+", text)}
        main = src / "librecomp.a"
        said = run([MINGW / "bin/g++.exe", "-O2", "-s", "-mwindows", "-Wl,--trace", "-Wl,--whole-archive", main, FILES / "port/libport.a", FILES / "port/libport-us.a",
                    "-Wl,--no-whole-archive", "-L", FILES / "port", *LIBRARIES.split(), "-o", pathlib.Path(tmp, "a.exe")], env=env)
        used |= {pathlib.Path(re.sub(r"\([^()]*\)$", "", line.strip())) for line in said.splitlines()}
    gcc = pathlib.Path(run([MINGW / "bin/g++.exe", "-print-prog-name=cc1plus"], env=env).strip()).resolve()
    tools = [MINGW / "bin/g++.exe", MINGW / "bin/as.exe", MINGW / "bin/ld.exe", gcc, gcc.with_name("collect2.exe"),
             pathlib.Path(run([MINGW / "bin/g++.exe", "-print-file-name=liblto_plugin.dll"], env=env).strip())]
    libraries = {}
    for t in tools: libraries |= package.libraries(t)
    kept = 0
    for p in [*used, *tools]:
        try: p = pathlib.Path(os.path.normpath(p)); inside = p.relative_to(MINGW)
        except ValueError: continue
        if not p.is_file(): continue
        (dst / inside).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst / inside); kept += 1
    for name, p in libraries.items(): shutil.copy2(p, dst / "bin" / name)
    print(f"compiler: {kept} files and {len(libraries)} libraries")


def python():
    dst, base = FILES / "python", pathlib.Path(sys.base_prefix)
    dst.mkdir()
    tag = "python%d%d" % sys.version_info[:2]
    for name in ("python.exe", tag + ".dll", "vcruntime140.dll", "vcruntime140_1.dll", "DLLs/_ctypes.pyd", "DLLs/libffi-8.dll"):
        shutil.copy2(base / name, dst / pathlib.Path(name).name)
    (dst / (tag + "._pth")).write_text(f"{tag}.zip\n.\n", encoding="ascii")
    with zipfile.ZipFile(dst / (tag + ".zip"), "w", zipfile.ZIP_DEFLATED) as z:
        lib = base / "Lib"
        for p in sorted(lib.rglob("*.py")):
            inside = p.relative_to(lib)
            if LEFT_OUT & set(inside.parts): continue
            source = p.read_bytes()
            code = compile(source, str(inside), "exec", dont_inherit=True)
            # A .pyc never checked against its source (PEP 552), which is not there
            made = importlib.util.MAGIC_NUMBER + struct.pack("<I", 1) + importlib.util.source_hash(source) + marshal.dumps(code)
            info = zipfile.ZipInfo(inside.with_suffix(".pyc").as_posix())
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, made)


def translator():
    for name in ("recomp", "versions", "disc"): (FILES / name).mkdir()
    ignore = shutil.ignore_patterns("__pycache__", "playtest", "agent.py", "android.py")
    shutil.copytree(ROOT / "source/recomp/saturnrecomp", FILES / "recomp/saturnrecomp", ignore=ignore)
    for p in (ROOT / "source/versions").iterdir():
        if p.suffix in (".py", ".inc"): shutil.copy2(p, FILES / "versions" / p.name)
    shutil.copy2(ROOT / "tools/disc/prepare.py", FILES / "disc/prepare.py")
    shutil.copy2(ROOT / "game.toml", FILES / "game.toml")
    shutil.copy2(ROOT / "source/installer/install.py", FILES / "install.py")


def game_and_licences():
    (FILES / "game").mkdir()
    for name, p in package.libraries(build_folder("us") / "saturn.exe").items(): shutil.copy2(p, FILES / "game" / name)
    (FILES / "game/README.txt").write_text(MANUAL_INSTALLED, encoding="ascii", newline="\r\n")
    dst = FILES / "licences"
    dst.mkdir()
    package.licences(dst)
    for name in ("gcc", "libgcc", "binutils", "gmp", "mpfr", "mpc", "isl", "zlib", "zstd", "gettext-runtime", "libiconv", "crt", "headers"):
        for p in (MINGW / "share/licenses" / name).rglob("*"):
            if p.is_file(): shutil.copy2(p, dst / f"{name}-{p.name}")
    shutil.copy2(pathlib.Path(sys.base_prefix, "LICENSE.txt"), dst / "python.txt")
    listed = subprocess.run([str(MINGW.parent / "usr/bin/pacman.exe"), "-Q"], capture_output=True, text=True).stdout.splitlines()
    wanted = r"mingw-w64-x86_64-(gcc|gcc-libs|binutils|gmp|mpfr|mpc|isl|zlib|zstd|gettext-runtime|libiconv|crt|headers|crt-git|headers-git|winpthreads|winpthreads-git|libwinpthread|libwinpthread-git|sdl3) "
    rows = [line for line in listed if re.match(wanted, line)]
    if not rows: sys.exit("pacman did not list the packages: sources.txt cannot be made")
    (dst / "sources.txt").write_text("The MSYS2 packages that GCC, the GNU tools and the libraries provided come from, with their version.\n"
                                     "Their sources: https://repo.msys2.org/mingw/sources/\n\n" + "\n".join(rows) + "\n", encoding="utf-8", newline="\r\n")


def window(env):
    src = ROOT / "source/installer"
    with tempfile.TemporaryDirectory() as tmp:
        rc, res = pathlib.Path(tmp, "i.rc"), pathlib.Path(tmp, "i.res")
        rc.write_text('1 24 "installer.manifest"\n')
        run([MINGW / "bin/windres.exe", "--include-dir", ".", rc, "-O", "coff", "-o", res], cwd=src, env=env)
        run([MINGW / "bin/g++.exe", "-std=c++20", "-O2", "-s", "-municode", "-mwindows", "-static", "-Wall", "-Wextra", "installer.cpp", res, "-o", OUT / "Installer.exe",
             "-lcomctl32", "-lole32", "-luuid", "-lshell32"], cwd=src, env=env)
    (OUT / "README.txt").write_text(MANUAL, encoding="ascii", newline="\r\n")


def discs():
    """Every 8 bytes, at multiples of 8, of the three discs' files; not those any program has: a few repeated bytes, or a count
    (alphabets, digits, byte tables)."""
    words = []
    for v in VERSIONS.values():
        for p in (ROOT / "input" / v.folder / "files").rglob("*"):
            if p.is_file():
                b = np.frombuffer(p.read_bytes()[:p.stat().st_size // 8 * 8], np.uint8).reshape(-1, 8)
                s = np.sort(b, 1)
                step = np.diff(b.astype(np.int16), axis=1)
                count = ((step == 1).sum(1) >= 6) | ((step == -1).sum(1) >= 6)
                words.append(b[((np.diff(s, axis=1) != 0).sum(1) >= 5) & ~count].copy().view("<u8").ravel())
    return np.unique(np.concatenate(words))


def check(folder):
    """Stops if a file holds 24 bytes in a row of a disc, or a name of this PC."""
    known, wrong, seen = discs(), [], 0
    top = known >> np.uint64(40)                            # a quick first sieve: the high 24 bits
    sieve = np.zeros(1 << 24, bool); sieve[top.astype(np.int64)] = True
    users = {getpass.getuser(), pathlib.Path.home().name}       # in a path: "fred" alone is also an instruction set
    names = {f"{a}users{b}{u}" for u in users for a, b in (("\\", "\\"), ("/", "/"), ("\\\\", "\\\\"))} | {"steep-slope-sliders-pc", os.environ["COMPUTERNAME"]}
    names = [n.lower().encode() for n in names] + [n.lower().encode("utf-16-le") for n in names]
    def look(name, data):
        nonlocal seen
        seen += len(data)
        low = data.lower()
        wrong.extend(f"{name}: {n!r}" for n in names if n in low)
        for shift in range(8):
            a = np.frombuffer(data, "<u8", (len(data) - shift) // 8, shift) if len(data) >= shift + 8 else np.empty(0, "<u8")
            k = np.flatnonzero(sieve[(a >> np.uint64(40)).astype(np.int64)])
            k = k[known[np.minimum(np.searchsorted(known, a[k]), len(known) - 1)] == a[k]]
            if len(k) > 2 and (hit := np.flatnonzero((np.diff(k)[:-1] == 1) & (np.diff(k)[1:] == 1))).size:
                wrong.append(f"{name}: {len(hit)} pieces of a disc, the first at {int(k[hit[0]]) * 8 + shift:#x}")
    for p in sorted(folder.rglob("*")):
        if not p.is_file(): continue
        if p.suffix == ".zip":
            with zipfile.ZipFile(p) as z:
                for i in z.infolist(): look(f"{p.name}/{i.filename}", z.read(i))
        else: look(str(p.relative_to(folder)), p.read_bytes())
    if wrong: sys.exit("NOT to be distributed:\n  " + "\n  ".join(wrong[:20]))
    print(f"checked: {seen / 1e6:.0f} MB, no piece of the three discs ({len(known)} words looked for), no name of this PC")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--check", action="store_true", help="only check the folder already made")
    a = ap.parse_args()
    if a.check: return check(OUT)
    for v in VERSIONS:
        if not (build_folder(v) / "saturn.exe").exists(): sys.exit(f"build it first: py -3 tools/build/build.py --version {v} --config Release --target saturn")
    if OUT.exists(): shutil.rmtree(OUT)
    FILES.mkdir(parents=True)
    env = dict(os.environ, PATH=str(MINGW / "bin") + os.pathsep + os.environ["PATH"])
    for step in (lambda: port(env), lambda: compiler(env), python, translator, game_and_licences, lambda: window(env)):
        began = time.time()
        step()
        print(f"{step.__code__.co_names[0] if step.__name__ == '<lambda>' else step.__name__}: {time.time() - began:.0f} s", flush=True)
    (FILES / "port/link.txt").write_text(LIBRARIES + "\n", encoding="ascii")
    files = [p for p in OUT.rglob("*") if p.is_file()]
    print(f"{OUT}: {len(files)} files, {sum(p.stat().st_size for p in files) / 1e6:.0f} MB")
    check(OUT)
    if not a.no_zip:
        made = shutil.make_archive(str(OUT), "zip", OUT.parent, OUT.name)
        print(f"{made}: {os.path.getsize(made) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
