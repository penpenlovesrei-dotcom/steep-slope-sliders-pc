# Steep Slope Sliders PC

A native Windows x64 port of *Steep Slope Sliders* (Sega Saturn, 1997) by static recompilation of its SH-2 program into C++,
with a new OpenGL 4.5 renderer: native 3D at high resolution, 16:9, 60 pictures a second.

This repository holds the port's own code, tools and tests only. It contains no part of the game: no disc image, no program,
no C++ translated from it, no decompilation and no picture. You need your own disc (American, European or Japanese release);
the game is translated and compiled on your PC from it.

## Download
The installer is in the [releases](https://github.com/penpenlovesrei-dotcom/steep-slope-sliders-pc/releases/latest)
([1.0.0](https://github.com/penpenlovesrei-dotcom/steep-slope-sliders-pc/releases/tag/v1.0.0)): extract
`SteepSlopeSliders-Installer.zip`, run `Installer.exe` and give it your disc's image. It holds nothing of the game.

## Layout
- `source/recomp`: the SH-2 to C++ recompiler (from saturn-recomp, MIT licence, `source/recomp/LICENSE`).
- `source/runtime`: the Saturn's hardware around the translated program (from saturn-recomp, MIT; third parties in `source/runtime/THIRD_PARTY.md`).
- `source/renderer`: the OpenGL 4.5 renderer and the native 3D scene.
- `source/game`, `source/versions`, `game.toml`: what is particular to this game and to each release (addresses, hooks).
- `source/installer`, `tools/build`: the installer and the build.
- `tools/disc`, `tools/analysis`, `tools/asset_extraction`: disc preparation and study tools.
- `tests`: recompiler, renderer, gameplay, installer and scenario tests (they need a prepared disc in `input/`).

## Build
Windows 10 or 11, 64 bits, MSYS2 (`mingw-w64-x86_64-gcc`, `-sdl3`, `-cmake`, `-ninja`) and Python 3.14 with numpy, pillow and capstone.
```
py -3 tools/disc/prepare.py <your disc image> --out input/work      # input/europe, input/japan for the other releases
py -3 tools/build/build.py --config Release --target saturn         # --version eu or jp for the other releases
build/Release/saturn.exe --cue input/work/disc.cue
```

## Licence
MIT (`LICENSE`), for the port's own code. `source/recomp` and `source/runtime` keep their own MIT licence (saturn-recomp),
and the libraries in `source/runtime/third_party` theirs (`source/runtime/THIRD_PARTY.md`). *Steep Slope Sliders* itself
belongs to its owners and is not covered: bring your own disc.

