"""Build the game on the player's PC, from the image of their disc. Run by the installer's window (installer.cpp).

    python -I install.py --image IMAGE --out FOLDER [--keep]
    python -I install.py --clean --out FOLDER                   # what an installation stopped midway left

Nothing of the game comes with the installer: its program is read from the disc, translated into C++ (saturnrecomp),
compiled with the compiler provided and linked to the port, which is compiled beforehand. Prints one line per event:
  @P PART TEXT    progress, from 0 to 1, and what is being done
  @O FOLDER       where the game goes: a folder of its own in FOLDER if that one holds other things
  @C              the game's files are being replaced: not to be interrupted, it takes a moment
  @E TEXT         why it stopped
Everything else is for FOLDER/installation.log.
"""
import argparse
import concurrent.futures
import ctypes
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zlib

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / p) for p in ("recomp", "versions", "disc")]
import prepare                                                     # noqa: E402
import versions                                                    # noqa: E402

MARK = "Steep Slope Sliders PC, installation"                       # the first line of installation.log: the folder is ours
EXE, WORK = "SteepSlopeSliders.exe", ".sss-construction"
FLAGS = ["-std=gnu++20", "-O2", "-DNDEBUG", "-w", "-c", "-pipe"]
NEEDED = 1_000_000_000                                             # bytes: the disc twice while a .zip is read, the rest is small
LOG = []


class Stop(Exception):
    """Why the installation cannot go on, in words for the player."""


def say(part, text): print(f"@P {part:.3f} {text}", flush=True)


def note(text): LOG.append(text)


def plain(path):
    """Whether GNU's tools can open it: they only know the characters of Windows' own code page."""
    try: str(path).encode("mbcs", "strict"); return True
    except UnicodeEncodeError: return False


class Tools:
    """The compiler and the folder it works in: those of the installer and of the game, or copies in a folder whose name it can read."""

    def __init__(self, work):
        self.away, here, self.code = None, HERE, work / "code"
        if not (plain(work) and plain(HERE)):
            self.away = pathlib.Path(tempfile.mkdtemp(prefix=away(work.parent), dir=shared()))
            self.code = self.away / "code"
            if not plain(HERE):
                here = self.away
                for name in ("mingw64", "port"): shutil.copytree(HERE / name, here / name)
        self.code.mkdir()
        self.gcc, self.port = here / "mingw64/bin/g++.exe", here / "port"          # GCC looks for its headers in a folder of this name
        # Nothing of another compiler of this PC may be found
        self.env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "NUMBER_OF_PROCESSORS")}
        self.env |= dict(PATH=os.pathsep.join([str(self.gcc.parent), os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")]), TMP=".", TEMP=".")

    def close(self):
        if self.away: shutil.rmtree(self.away, ignore_errors=True)


def away(out): return f"sss-construction-{zlib.crc32(str(out).lower().encode()):08x}-"          # another installation may be under way


def shared(): return pathlib.Path(os.environ.get("ProgramData", r"C:\ProgramData"))


def run(what, args, folder, env):
    """The compiler's programs, without a window. The folder is the current one, so that no path of the PC is in the game."""
    r = subprocess.run([str(a) for a in args], cwd=folder, env=env, capture_output=True, text=True, errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.stderr.strip(): note(f"{what}:\n{r.stderr.strip()}")
    if r.returncode: raise Stop(f"{what} failed (code {r.returncode})")


def memory():
    """Bytes of memory free now."""
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [(n, ctypes.c_uint64) for n in "total free a b c d e".split()]
    s = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.free


def translate(version, disc, work):
    from saturnrecomp import build, config
    from saturnrecomp.recomp.__main__ import generate
    game = versions.move_game(config.load(str(HERE / "game.toml")), version.id, disc / "files/0.BIN", work)
    generate(build.specs(game), str(work), comments=False, log=note, hooks=game.hooks, replaces=game.replaces,
             unwind_returns={m.name for m in game.modules if m.unwind_returns}, title=game.name)
    return sorted(p.name for p in work.glob("*.cpp"))


def compile_all(sources, tools, first, last):
    work = tools.code
    jobs = max(1, min(os.cpu_count() or 1, 16, int(memory() / 400e6)))
    note(f"{len(sources)} files, {jobs} at a time")
    done = 0
    sources = sorted(sources, key=lambda n: -(work / n).stat().st_size)
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        tasks = [pool.submit(run, f"compiling {n}", [tools.gcc, *FLAGS, "-isystem", tools.port / "include", n, "-o", n + ".o"], work, tools.env) for n in sources]
        try:
            for t in concurrent.futures.as_completed(tasks):
                t.result()
                done += 1
                say(first + (last - first) * done / len(tasks), f"Compiling the game: {done} of {len(tasks)}")
        except BaseException:
            for t in tasks: t.cancel()
            raise


def link(version, sources, tools):
    """The game's objects, the port's own, those of this release, then the libraries. Gives EXE, with the code."""
    port = tools.port
    libraries = (port / "link.txt").read_text(encoding="ascii").split()
    ours = ["-Wl,--whole-archive", port / "libport.a", port / f"libport-{version.id}.a", "-Wl,--no-whole-archive", "-L", port]     # whole: some register themselves
    run("linking the game", [tools.gcc, "-O2", "-s", "-mwindows", *[n + ".o" for n in sources], *ours, *libraries, "-o", EXE], tools.code, tools.env)


def ours(folder):
    """Whether the installer may write there: a folder that is new, empty, or that it made."""
    if not folder.exists(): return True
    inside = [p for p in folder.iterdir() if not p.name.startswith(WORK)]
    if not inside: return True
    try: return (folder / "installation.log").read_text(encoding="utf-8").startswith(MARK)
    except (OSError, UnicodeDecodeError): return False


def choose(out):
    if out.exists() and not out.is_dir(): raise Stop(f'"{out}" is not a folder')
    if ours(out): return out
    own = out / "Steep Slope Sliders"
    if ours(own): return own
    raise Stop(f'"{own}" already holds other files: choose another folder')


def clean(out):
    if out.is_dir():
        for p in [*out.glob(WORK + "*"), *shared().glob(away(out) + "*")]: shutil.rmtree(p, ignore_errors=True)


def again(action, *args):
    """An antivirus or an indexer may hold a file just made for a moment."""
    for k in range(20):
        try: return action(*args)
        except PermissionError:
            if k == 19: raise
            time.sleep(0.25)


def put(new, out, old):
    """Put the files of `new` in `out`, all or none: those they replace wait in `old`, and come back if one cannot be put."""
    done = []
    try:
        for src in sorted(p for p in new.rglob("*") if p.is_file()):
            name = src.relative_to(new)
            for folder in (out, old): (folder / name).parent.mkdir(parents=True, exist_ok=True)
            if (out / name).exists():
                again(os.replace, out / name, old / name)
                done.append((name, True))
                again(os.replace, src, out / name)
            else:
                again(os.replace, src, out / name)
                done.append((name, False))
    except BaseException:
        for name, was_there in reversed(done):
            if was_there: again(os.replace, old / name, out / name)
            else: (out / name).unlink(missing_ok=True)
        raise


def install(image, out, keep):
    began = time.time()
    if not image.exists(): raise Stop(f'"{image}" does not exist')
    if image.is_relative_to(out / "disc"): raise Stop("this image is in the game's folder, where the installation would write: choose another folder")
    out.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(out).free < NEEDED: raise Stop("1 GB of free space is needed on this drive")
    # The game's folder is only touched once all has worked: what was there still plays if this stops.
    clean(out)
    work = pathlib.Path(tempfile.mkdtemp(prefix=WORK + "-", dir=out))
    disc, new, tools = work / "disc", work / "new", None
    try:
        say(0.01, "Reading the disc image")
        try: man = prepare.prepare(image, disc, True, lambda part: say(0.01 + 0.14 * part, "Reading the disc image"))
        except prepare.ImageError as e: raise Stop(str(e)) from e
        note(f"{man['product']} {man['version']} {man['date']} {man['areas']}, {len(man['tracks'])} tracks")
        program = disc / "files/0.BIN"
        if not program.exists() or "STEEP SLOPE" not in man["title"].upper():
            raise Stop(f"this disc is not Steep Slope Sliders ({man['title'] or 'no title'})")
        version = versions.identify(program.read_bytes())
        if not version:
            raise Stop("this release of the game, or this copy, is not recognised. The original US, European and Japanese releases are; "
                       "a modified or damaged image is not")
        music = sum(t["mode"] == "AUDIO" for t in man["tracks"])
        say(0.16, f"{version.name} version recognised" + ("" if music else ", without music: this image only holds the data"))
        say(0.17, "Translating the game's program")
        tools = Tools(work)
        sources = translate(version, disc, tools.code)
        say(0.30, "Compiling the game")
        compile_all(sources, tools, 0.30, 0.95)
        say(0.95, "Linking the game")
        link(version, sources, tools)
        say(0.98, "Copying the files")
        shutil.copytree(HERE / "game", new)
        shutil.copytree(HERE / "licences", new / "licences")
        (new / "disc").mkdir()
        shutil.move(tools.code / EXE, new / EXE)
        for name in ("disc.bin", "disc.cue"): os.replace(disc / name, new / "disc" / name)
        print("@C", flush=True)
        put(new, out, work / "old")
        note(f"done in {time.time() - began:.0f} s")
        say(1, f"Installation complete: {version.name} version" + ("" if music else ", without music"))
    finally:
        if not keep: shutil.rmtree(work, ignore_errors=True)
        if tools and not keep: tools.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path, required=True)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--clean", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    out = a.out.resolve()
    if a.clean:
        clean(out)
        return 0
    if not a.image: ap.error("--image is required")
    code, log = 1, False
    try:
        out = choose(out)
        print(f"@O {out}", flush=True)
        log = True
        install(a.image.resolve(), out, a.keep)
        code = 0
    except Stop as e: why = str(e)
    except PermissionError as e: why = f'cannot write "{e.filename}": close the game if it is running, or choose another folder'
    except OSError as e: why = f'Windows refused "{e.filename}": {e.strerror}'
    except Exception as e:                      # not foreseen: the log has the rest
        why = f"unexpected error: {type(e).__name__}: {e}"
        note(traceback.format_exc())
    if code: print("@E " + why.replace("\n", " "), flush=True); note(f"stopped: {why}")
    if log and out.is_dir():
        try: (out / "installation.log").write_text("\n".join([MARK, *LOG]) + "\n", encoding="utf-8")
        except OSError: pass
    return code


if __name__ == "__main__":
    sys.exit(main())
