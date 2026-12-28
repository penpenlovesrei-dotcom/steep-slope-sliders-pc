#!/usr/bin/env python3
"""Put the game in a folder that runs on a Windows 64-bit PC with nothing else installed.

    py -3 tools/build/package.py [--with-disc] [--no-test]

Writes build/package/SteepSlopeSliders-win64: the Release executable, the libraries it needs, the licences, a
launcher and a manual. The disc's image is not in it: the player puts their own in disc/ (--with-disc copies the
working copy, for one's own use). The executable holds the game's program, recompiled: this folder is for the owner of
the disc, never for a public release, and never goes into distribution/.
The test runs the packaged game with only Windows's folders in the PATH.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build import MINGW                                             # noqa: E402

OUT = ROOT / "build/package/SteepSlopeSliders-win64"
RUNTIME = ROOT / "source/runtime"
LICENCES = {"saturn-recomp.txt": RUNTIME / "LICENSE", "saturn-recomp-third-party.md": RUNTIME / "THIRD_PARTY.md",
            "imgui.txt": RUNTIME / "third_party/imgui/LICENSE.txt", "inter.txt": RUNTIME / "third_party/inter/LICENSE.txt"}

LAUNCHER = r"""@echo off
setlocal
cd /d "%~dp0"
if not exist disc\disc.cue (
  echo L'image du disque manque : mets disc.cue et disc.bin dans le dossier "disc". Voir LISEZMOI.txt.
  pause
  exit /b 1
)
if not exist saves mkdir saves
if not exist saves\log mkdir saves\log
SteepSlopeSliders.exe --cue disc\disc.cue --save saves\backup.bin --out saves\log --settings saves\settings.ini %*
if errorlevel 1 (
  echo.
  echo Le jeu s'est arrete sur une erreur : voir le message ci-dessus.
  pause
)
"""

MANUAL = """Steep Slope Sliders pour Windows 64 bits
========================================

Usage personnel. Le programme du jeu, recompilé, est dans l'exécutable : ne distribue pas ce dossier.

Installer
  1. Mets l'image de ton disque (version américaine, MK-81128) dans le dossier "disc" : disc.cue et disc.bin.
     Le projet la prépare depuis un .mds/.mdf avec tools/disc/extract_mds.py.
  2. Lance jouer.cmd.
Rien d'autre à installer. Il faut Windows 10 ou 11 et, pour la 3D en haute définition, une carte OpenGL 4.5 ;
sans elle, le jeu garde son image d'origine.

Clavier
  Flèches : diriger     Entrée : START     Z X C : A B C     A S D : X Y Z     Q W : L R
  F11 : plein écran     Échap : menu
  F1 : 3D native        F2 : 16:9          F3 : textures lissées
  F4 : images intermédiaires               F5 : distance d'affichage (1, 2, 3 fois celle du jeu, ou tout)
  F6 : compteur d'images par seconde       F7 : coureurs arrondis
  F8 : relief de la neige
Une manette reconnue par Windows marche aussi.

Fichiers
  saves/backup.bin     records et replays
  saves/settings.ini   réglages
"""


def libraries(exe):
    """The DLLs of MinGW the executable needs, and those they need."""
    folder, found, todo = pathlib.Path(MINGW, "bin"), {}, [exe]
    while todo:
        text = subprocess.run([str(folder / "objdump.exe"), "-p", str(todo.pop())], capture_output=True, text=True, check=True).stdout
        for name in re.findall(r"DLL Name: (\S+)", text):
            path = folder / name
            if name not in found and path.exists(): found[name] = path; todo.append(path)
    return found


def licences(folder):
    for name, path in LICENCES.items(): shutil.copy2(path, folder / name)
    for package in ("SDL3", "gcc-libs", "winpthreads", "libwinpthread"):
        for p in pathlib.Path(MINGW, "share/licenses", package).glob("*"):
            if p.is_file(): shutil.copy2(p, folder / f"{package}-{p.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-disc", action="store_true")
    ap.add_argument("--no-test", action="store_true")
    a = ap.parse_args()
    exe = ROOT / "build/Release/saturn.exe"
    if not exe.exists(): sys.exit("build the Release executable first: py -3 tools/build/build.py --config Release --target saturn")
    for d in ("disc", "licences"): (OUT / d).mkdir(parents=True, exist_ok=True)
    shutil.copy2(exe, OUT / "SteepSlopeSliders.exe")
    needed = libraries(exe)
    for name, path in needed.items(): shutil.copy2(path, OUT / name)
    licences(OUT / "licences")
    (OUT / "jouer.cmd").write_text(LAUNCHER, encoding="ascii", newline="\r\n")
    (OUT / "LISEZMOI.txt").write_text(MANUAL, encoding="utf-8-sig", newline="\r\n")
    if a.with_disc:
        for name in ("disc.cue", "disc.bin"): shutil.copy2(ROOT / "input/work" / name, OUT / "disc" / name)
    print("libraries:", ", ".join(sorted(needed)))
    print(f"{OUT}: {sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file()) / 1e6:.1f} MB")
    if a.no_test: return 0
    windows = os.environ.get("SystemRoot", r"C:\Windows")
    env = {k: v for k, v in os.environ.items() if k.upper() != "PATH"} | {"PATH": rf"{windows}\System32;{windows}"}
    log = ROOT / "logs/package"
    log.mkdir(parents=True, exist_ok=True)
    run = subprocess.run([OUT / "SteepSlopeSliders.exe", "--cue", ROOT / "input/work/disc.cue", "--headless", "--vblanks", "600", "--shot", "590",
                          "--save", "-", "--settings", "-", "--out", log], env=env, cwd=OUT, capture_output=True, text=True, errors="replace", timeout=120)
    ok = run.returncode == 0 and (log / "shot-590.png").exists()
    print("PASS" if ok else "FAIL", f"the packaged game runs alone (exit {run.returncode})")
    if not ok: print((run.stdout + run.stderr)[-800:])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
